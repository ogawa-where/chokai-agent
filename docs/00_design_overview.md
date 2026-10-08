# 鳥海国定公園 体験提案AIエージェント — 設計確定版サマリー

- 作成日: 2026-08-03
- ステータス: **Stage 1 コア設計確定**（残: API詳細=04、LLM具体選定=05、フロント流用範囲=06）
- 詳細の正本: `01_requirements.md`（要件）／`02_retrieval_spike.md`・`02R_retrieval_results.md`（検索実測）／`03_tools_and_eval.md`（ツール仕様・評価）

---

## 1. システム全体構成

```mermaid
flowchart LR
    subgraph CLIENT["クライアント"]
        UI["チャットUI<br/>(oc2026から流用)"]
    end

    subgraph APP["アプリケーションサーバー"]
        API["POST /chat<br/>SSE: token / tool_start / tool_end / done"]
        LOOP["エージェントループ (方式2)<br/>適応的停止・最大6回/ターン<br/>累積12,000字予算・既出チャンク重複排除"]
        T1["search_knowledge<br/>(Agentic RAG)"]
        T2["grep_knowledge<br/>(Agentic Search)"]
    end

    subgraph LLMSRV["推論サーバー 3090Ti (24GB)"]
        VLLM["vLLM<br/>30B級 4bit量子化 (フェーズ5で選定)<br/>tool calling必須"]
    end

    subgraph RETR["検索スタック (単機=CPU / 2台構成=検索サーバーGPU)"]
        IDX[("C4チャンク 1,419件<br/>密行列+疎重み インメモリ")]
        DENSE["ruri-v3-310m (密)"]
        SPARSE["bge-m3 (疎)"]
        RERANK["ruri-v3-reranker-310m<br/>単機:off / 2台:on"]
    end

    KB[("chokai_knowledge/<br/>Markdown 01〜12編")]

    UI -->|"ユーザー入力"| API
    API --> LOOP
    LOOP <-->|"chat completion + tool定義"| VLLM
    LOOP --> T1
    LOOP --> T2
    T1 --> DENSE
    T1 --> SPARSE
    DENSE --> IDX
    SPARSE --> IDX
    T1 -.->|"プロファイルon時"| RERANK
    T2 -->|"完全一致+エイリアス辞書"| KB
    KB -->|"起動時: chunker→埋め込み"| IDX
    API -->|"SSEストリーム"| UI
```

- 検索スタックの接続先は環境変数（`RETRIEVER_BASE_URL`）で切替。**開発=単機、本番=2台可、コード変更なし**
- 2台構成時の検索サーバー使用VRAMは約3.2GB（実測根拠: 02R §6.6）

## 2. 1ターンの処理シーケンス

```mermaid
sequenceDiagram
    participant U as ユーザー
    participant A as chat API
    participant L as ループ制御
    participant M as vLLM 30B
    participant S as search_knowledge
    participant G as grep_knowledge

    U->>A: あそこの湿原って子どもでも歩ける?
    A->>L: 会話履歴+システムプロンプト
    L->>M: 推論要求 tool定義つき
    Note over M: 意図判定=ツール選択<br/>対象外ならtoolを呼ばず応答
    M-->>L: tool_call search_knowledge<br/>queries=[獅子ヶ鼻湿原は夏に子ども連れで散策できるか]
    A-->>U: SSE tool_start 何を調べているか表示
    L->>S: 実行
    S-->>L: hits 出典+親セクション+score / no_hit+suggestion
    A-->>U: SSE tool_end
    L->>M: ツール結果を渡して継続
    alt 結果が十分とLLMが判定
        M-->>A: 回答生成 出典つき・成立可否は断定しない
        A-->>U: SSE token ... done
    else 不足・外れ
        M-->>L: 再試行 言い換え2〜3本 or grep切替
        Note over L: 上限6回 or 累積12,000字で強制回答
        L->>G: 例 grep_knowledge pattern=祓川ヒュッテ
        G-->>L: matches エイリアス自動展開つき
    end
```

## 3. エージェントループの状態遷移（R9: 適応的停止＋戦略ラダー）

```mermaid
flowchart TD
    IN["ユーザー入力"] --> JUDGE{"LLM: 意図判定<br/>(ツール選択そのもの)"}
    JUDGE -->|"対象外・雑談"| SCOPE["ツールなしで応答範囲を説明"]
    JUDGE -->|"概念・説明系"| SK["search_knowledge<br/>1回目: 自然文1本 (規約2)"]
    JUDGE -->|"固有名詞・番号"| GK["grep_knowledge"]
    JUDGE -->|"固有名詞+概念の複合"| BOTH["両ツール併用 (R8)"]

    SK --> EVAL{"LLM: 十分性判定<br/>(毎回=適応的停止)"}
    GK --> EVAL
    BOTH --> EVAL

    EVAL -->|"十分"| ANS["回答生成<br/>出典必須・成立可否の断定禁止(原則4)<br/>annual/realtimeに再確認注記"]
    EVAL -->|"不足①"| RETRY1["言い換え2〜3本で再検索<br/>(a)同義語 (b)上位概念 (c)具体化<br/>キーワード列は3本中1本まで"]
    EVAL -->|"不足②"| RETRY2["もう一方のツールへ切替"]
    RETRY1 --> BUDGET{"予算チェック"}
    RETRY2 --> BUDGET
    BUDGET -->|"6回未満 かつ 12,000字未満"| EVAL
    BUDGET -->|"予算枯渇"| FORCE["ここまでの情報で回答を強制"]
    EVAL -->|"全て閾値未満・打つ手なし"| NOHIT["「ナレッジでは確認できない」と回答<br/>推測しない (FR-4.4)"]
```

## 4. search_knowledge の内部パイプライン（決定論・LLM関与なし）

```mermaid
flowchart TD
    Q["queries: 1〜3本 (LLMが生成)"] --> DE["密: ruri-v3-310m<br/>検索クエリ: プレフィックス"]
    Q --> SP["疎: bge-m3 lexical weights"]
    DE --> DS["密スコア (変種間max融合)"]
    SP --> SS["疎スコア (同)"]
    DS --> RRF["RRF融合 (k=60)"]
    SS --> RRF
    RRF --> RR{"再ランク<br/>プロファイル"}
    RR -->|"on 2台構成"| CE["ruri-v3-reranker-310m<br/>top-20のみ並べ直し"]
    RR -->|"off 単機"| TH
    CE --> TH{"閾値判定<br/>密スコア(融合前)が0.85未満か"}
    TH -->|"全件閾値未満"| NH["no_hit: true<br/>suggestion: grepへの切替提案"]
    TH -->|"ヒットあり"| OUT["上位k件を返却 (既定5、再試行時3)<br/>chunk_text + 親セクション(上限3,000字)<br/>+ heading_path(出典) + score<br/>既出チャンクは参照に置換"]
```

- 実測性能: 単機プロファイル recall@4k字=0.90 / 2台プロファイル 0.95（44問評価、02R）
- 残存弱点2問（表の行が兄弟チャンクに割れるケース）は親セクション返却で緩和

## 5. ナレッジ前処理パイプライン（起動時/更新時に1回）

```mermaid
flowchart LR
    MD[("Markdown 01〜12編<br/>約91万字")] --> CH["chunker (C4)<br/>###単位 → 800字再分割<br/>行境界のみ・表ブロック保護"]
    CH --> BC["見出しパンくず前置<br/>【doc > h2 > h3】"]
    BC --> ED["密埋め込み (ruri)<br/>+ 疎重み (bge-m3)"]
    ED --> CACHE[("キャッシュ<br/>密行列 約6MB + 疎重み")]
    AL[("aliases.json<br/>30キー43別称")] -.-> GK2["grep_knowledge<br/>別称を常に正式表記へ展開"]
```

## 6. 決定事項レジスタ（要点）

| ID | 決定 | 根拠の所在 |
|---|---|---|
| R2 | 再ランク=2プロファイル制（単機off/2台on） | 02R §6.6 |
| R5 | 言い換え=独立ステップなし。クエリ生成規約（照応解決/1本自然文/再試行時MQ） | 03 §2.1.1 |
| R6 | 方式2（LLM主導ループ）＋方式1への退避条件 | 03 §1.1 |
| R7 | LLM=30B級量子化、GPU専有 | 03 §1.2 |
| R8 | ツール併用=フォールバック＋LLM判断の併用可。常時両方は不採用 | 03 §3 |
| R9 | 適応的停止＋二重予算（6回/12,000字）＋戦略ラダー＋重複排除 | 03 §3 |
| R1/R3/R4 | top_k=5 / 閾値0.85 / 上限6回 = **初期値**（E2Eで調整する調整弁） | 03 §6 |
| R12 | 技術選定の見直し=構成据え置き。再ランカーを ruri-v3-reranker-310m へ、grep 別称展開を常時化 | 03 §6、docs/10・11 |

## 7. 残作業（自律実行可能）

| フェーズ | 内容 | 完了判定 |
|---|---|---|
| 4 API設計 | SSEイベント詳細・検索サービス境界・履歴受け渡し | `04_api.md` |
| 5 LLM選定 | 30B級候補のvLLM起動・tool calling・VRAM実測 | `05_llm.md`＋実測ログ |
| 6 フロント設計 | oc2026チャット画面の流用範囲特定 | `06_frontend.md` |
| 7 実装 | backend（knowledge/agent/api）＋フロント接続 | E2Eで1シナリオ疎通 |
| 8 評価 | 44問＋型H2問で E1〜E5、合格基準判定 | `08_eval_report.md` |

人間の関与ポイント: E2E評価結果の最終承認、git push 等の不可逆操作。
