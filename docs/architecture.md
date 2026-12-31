# 全体の構成

鳥海国定公園の日帰りプラン相談チャットの、全体の構成と 1 ターンの流れ、検索の内部をまとめます。API は [api.md](api.md)、LLM まわりは [llm.md](llm.md)、画面は [frontend.md](frontend.md) にあります。

---

## 1. システム全体構成

```mermaid
flowchart LR
    subgraph CLIENT["クライアント"]
        UI["React の画面<br/>チャット・プラン・地図"]
    end

    subgraph APP["backend (FastAPI)"]
        API["POST /chat・POST /plan<br/>SSE"]
        ROUTE["規則の表 ROUTE<br/>コードだけで返せるターン"]
        GRAPH["LangGraph のループ<br/>最大 6 回/ターン・累積 9,500 字"]
        T1["search_knowledge"]
        T2["grep_knowledge"]
        T3["plan_day / edit_plan"]
        T4["get_forecast / scope_note"]
        ENG["計画エンジン + 検査器<br/>(LLM を使わない)"]
        CHK["本文の照合と直し<br/>finish_turn"]
    end

    subgraph LLMSRV["推論サーバー"]
        VLLM["vLLM<br/>OpenAI 互換・tool calling"]
    end

    subgraph RETR["検索 (同一プロセス)"]
        IDX[("チャンクの密行列 + 疎重み<br/>インメモリ")]
        DENSE["ruri-v3-310m (密)"]
        SPARSE["bge-m3 (疎)"]
        RERANK["ruri-v3-reranker-310m<br/>設定で on/off (既定 off)"]
    end

    KB[("chokai_knowledge/<br/>Markdown の資料")]
    DATA[("chokai_knowledge/data/<br/>体験・場所・規則の JSON")]
    DB[("PostgreSQL<br/>会話・プラン・記録")]

    UI -->|"発話"| API
    API --> ROUTE
    ROUTE -->|"返せない"| GRAPH
    GRAPH <-->|"chat completion + ツール定義"| VLLM
    GRAPH --> T1
    GRAPH --> T2
    GRAPH --> T3
    GRAPH --> T4
    T1 --> DENSE
    T1 --> SPARSE
    DENSE --> IDX
    SPARSE --> IDX
    T1 -.->|"on のとき"| RERANK
    T2 -->|"完全一致 + 別称辞書"| KB
    KB -->|"起動時: chunker → 埋め込み"| IDX
    T3 --> ENG
    ROUTE --> ENG
    DATA --> ENG
    GRAPH --> CHK
    API --> DB
    API -->|"SSE"| UI
```

- LLM は vLLM の OpenAI 互換 API で呼びます。接続先は `VLLM_BASE_URL`、追加の接続先は `VLLM_EXTRA_BASE_URLS` で、複数あるときは疎通の健全な方へ振り分けます（[llm.md](llm.md)）。
- 検索（密・疎・再ランク）は backend と同じプロセスで動かします。埋め込みは既定で CPU（`EMBED_DEVICE=cpu`）です。
- 計画エンジンのデータ（`chokai_knowledge/data/`）は起動時に読み込んで検査し、不整合があれば起動させません（`catalog/activity_store.py`）。
- 層の依存は一方向です。`routers` → `usecases` → `crud`・`catalog`・`clients` → `schemas`・`core`。`crud`・`catalog`・`clients` は LLM も上位層も知らず、`routers` は LLM と下位層に直接触れません。向きは `backend/tests/architecture/test_layering.py` が検査します。
- `usecases` は役割ごとのサブパッケージに分かれています（`chat_turn`＝1 ターンの制御、`planning`＝計画エンジン、`dialogue`＝発話の判定と振り分け、`answers`＝答えの部品、`answer_check`＝答えの照合、`records`＝会話・プランの保存と記録、`geo`＝場所と移動、`backends`＝LLM・音声への接続と同時実行の制御、`accounts`＝アカウントと管理）。直下に残るのは横断のモジュール（`i18n`・`text`・`lang`・`tools`・`plan_edit_tool`・`proposals`・`knowledge_section`）だけです。案内は `backend/app/usecases/__init__.py` にあります。

## 2. 1 ターンの処理

`stream_chat_turn`（`usecases/chat_turn/entry.py`）が 1 ターンを実行し、SSE イベントを順に返します。

1. **文脈を作る**: 履歴の長さに合わせて、そのターンのツール結果の予算を絞ります（設定値を上限に、最低 2,000 字は残します）。表示中のプランと発話を `PlanTurn` に載せます。
2. **コードだけで返す経路**（`ROUTE`）: 上から順に試し、最初にイベントを返した段でターンが終わります。LLM は呼びません。段は次の 3 つのファイルに分かれています。
   - 確認・取り消し・日付の受け入れ・お昼の場所の指定など、プランを変えない返事や直しの頼み（`edit_confirm_stages.py`）
   - 意図の判定（`intent_stage.py`）と、好みの採用・表示中のプランからの答え・地域の指定・雨の組み直し・移動時間などの規則の答え（`rule_answers.py`）
   - 履歴を読んだあとの、直前のやり取りへの返事・聞き取りの答え・雑談（`dialogue_replies.py`）
3. **LangGraph のエージェントループ**: 上で返せなかったターンだけが入ります（§3）。
4. **本文の整形**（`finish_turn`）: 流し終えた本文を照合し、違反を直し、注意書きと出典を付けて `done` を返します（§6）。
5. 最後に、プランを組む・直すターンで読み取れなかった頼みがあれば、その節を引用した一言を足します（`unread_note.py`）。

意図の判定（好みの発話か、質問か）は、規則と短い LLM 呼び出しの併用です。LLM は 3 秒で時間切れにし、間に合わなければ規則の結果を使います。規則と LLM が食い違ったときは `intent_disagreement` として操作の記録（`events` 表）に残し、ターンは続けます。画面には流しません。

## 3. LangGraph のエージェントループ

```mermaid
flowchart TD
    START(["START"]) -->|"場所の書かれていない質問<br/>単一施設の諸元と描写の質問"| PRE["presearch<br/>コードが先に検索"]
    START -->|"それ以外"| AGENT
    PRE --> AGENT["agent<br/>モデルを 1 回呼ぶ"]
    AGENT -->|"tool_calls なし"| END(["END"])
    AGENT -->|"tool_calls あり"| BUDGET{"budget_check"}
    BUDGET -->|"予算内"| TOOLS["tools<br/>ツールを実行"]
    BUDGET -->|"枯渇"| FORCE["force_answer<br/>ここまでの情報で回答を指示"]
    TOOLS -->|"プランだけのターン"| END
    TOOLS --> AGENT
    FORCE --> AGENT
```

- **二重予算**: 同一ターンのツール呼び出し 6 回（`LOOP_MAX_TOOL_CALLS`）、またはツール結果の累積 9,500 字（`TURN_CONTEXT_BUDGET_CHARS`）。どちらかが尽きたら `force_answer` で「ここまでの情報で回答」を指示し、ツール無しで書かせます。このとき `done.finish_reason` は `budget` です。残量は各ツール結果に `budget_remaining` として添えます。
- **ターン最初のツール呼び出しの強制**: 検索せずに事前知識で答える失敗を、プロンプトではなく構造で塞ぎます。ターン最初の 1 回は `tool_choice="required"` にします（`FORCE_FIRST_TOOL_CALL`）。挨拶や範囲外の話題は、何も検索しない `scope_note` を選べます。
- **ツールの束ね方**（`model_choice.py`）: 毎回の呼び出しで、グラフの状態と発話の種類から、渡すツールと強制の有無を決めます。
  - 予算枯渇後・先行検索のあと: ツール無し
  - プランを求める発話: `plan_day` を強制。表示中のプランの直しの頼み: `edit_plan` を強制
  - 表示中のプランへの質問・安全の問い・`ask_only` の質問: 検索だけを渡し、最初の 1 回は検索を強制
  - 天気の問い: `get_forecast` を強制
  - ほかの相談: 全ツールを渡し、最初の 1 回だけ強制
- **場所の書かれていない質問**（`facility_questions.py`）: 「トイレはどこ？」のように場所が無い設備・きまりの問いは、候補の場所ごとの検索をコードが 1 回の `search_knowledge` として先に実行し（`presearch`）、LLM はツール無しで書くだけにします。場所ごとに LLM が検索を呼ぶと遅いためです。結果が空なら、通常どおり LLM に検索させます。単一の施設の諸元（予約・料金・電話など）と雰囲気を一緒に聞く質問でも、その施設名の `grep_knowledge` をコードが先に 1 回実行します。
- **プランのターン**: `plan_day`・`edit_plan` が走ったターンは、SSE `plan` を `tool_end` より先に送り、続けてコードが組んだ説明文を `token` で流します。LLM にはプランの説明を書かせません。プランだけのターンは、`plan_day` のあとに LLM を呼ばずに終えます。発話がプランと一緒に個別の事実（駐車場・トイレ・料金など）を聞いているときだけ、`plan_day` のあとに検索を 2 回まで許し、LLM にはその事実の答えだけを書かせます（`ALLOW_SEARCH_AFTER_PLAN`）。その段落も通常のターンと同じ照合を通してから、説明文のあとに流します。
- **失敗の扱い**: ツールの例外は失敗として LLM に返しループを続けます。同一ツールが 2 回続けて例外を出したら `error` で打ち切ります（`ToolFailure`）。クライアントが切断したら、asyncio のキャンセルが LangGraph と vLLM への生成要求に伝わって止まります。

## 4. ツール

LLM に渡すツールは `usecases/tools.py` にあります。ツール関数の docstring が LLM へのツール説明そのもので、ツール選択と引数の生成はここだけを読んで行われます。文面を変えると挙動が変わるので、変えるときは評価を見ながら行います（[evaluation.md](evaluation.md)）。

| ツール | 役割 |
|---|---|
| `search_knowledge` | 資料の意味検索（密 + 疎のハイブリッド）。概念・理由・説明の問い向け |
| `grep_knowledge` | 資料の文字列の完全一致。固有名詞・電話番号・法令名・表の行向け |
| `scope_note` | 検索しないことの申告。挨拶・範囲外の話題向けで、ナレッジは参照しない |
| `plan_day` | 1 日プランを組む（§7）。引数の照合とエンジン呼び出しは `planning/run/run_plan_day.py` |
| `edit_plan` | 表示中のプランへの操作（外す・入れ替える・お昼を決める、など）を計画エンジンへ渡す（`usecases/plan_edit_tool.py`） |
| `get_forecast` | 気象庁の予報・警報を確認する |

ターンの状態（既出チャンク・呼び出し回数・残り予算）は `ToolContext` を contextvar で渡します。検索の実体（`catalog/`）はターンを知りません。

ツール結果の共通の扱いです。

- 1 回の戻り値は最大 6,000 字（`TOOL_RESULT_MAX_CHARS`。そのターンの残りの予算が少ないときは、それに合わせて縮めます）に収めます。削る順序は、末尾の項目の補助テキストの短縮、末尾の項目の削除で、上位ヒットの本文は最後まで残します。
- 同一ターンで既に返したチャンクは本文を再送せず、「(既出: 編 > 見出し)」の参照に置き換えます。
- 日本語でない発話のターンは、ヒットにある場所・体験の名前の英訳を添えます。

## 5. 検索

### 5.1 ナレッジの前処理（起動時に 1 回）

```mermaid
flowchart LR
    MD[("資料 01〜12 編と 15 編<br/>Markdown")] --> CH["chunker<br/>### 単位 → 800 字に再分割<br/>行境界のみ・表ブロック保護"]
    CH --> BC["見出しパンくずを前置<br/>【編 > h2 > h3】"]
    BC --> ED["密埋め込み (ruri)<br/>+ 疎重み (bge-m3)"]
    ED --> CACHE[("キャッシュ<br/>密行列 + 疎重み")]
    AL[("aliases.json<br/>別称辞書")] -.-> GK["grep_knowledge<br/>別称を正式表記へ展開"]
```

- 検索の対象は資料の 01〜12 編と 15 編です（`corpus_file_pattern`）。13・14 編と README は対象外です。
- チャンクは `###` 単位のセクションを 800 字ほどに再分割します（目安 800 字、上限 1,600 字、重なり 2 行）。切るのは行境界だけで、表のブロックは割りません。各チャンクの埋め込み対象には、先頭に見出しのパンくずを付けます。
- キャッシュ（`backend/.cache/`）は、資料の内容・チャンクの設定・モデル名から作った指紋をファイル名に含みます。資料かモデルを変えると、次の起動で作り直します。
- チャンク数は `GET /health` の `index` に出ます。

### 5.2 search_knowledge の内部（LLM を使わない）

```mermaid
flowchart TD
    Q["queries: 1〜3 本"] --> DE["密: ruri-v3-310m<br/>「検索クエリ: 」を前置"]
    Q --> SP["疎: bge-m3 の語彙重み"]
    DE --> DS["密スコア (クエリ間は max)"]
    SP --> SS["疎スコア (同)"]
    DS --> RRF["RRF 融合 (k=60)"]
    SS --> RRF
    RRF --> RR{"再ランク<br/>RERANK_ENABLED"}
    RR -->|"on"| CE["ruri-v3-reranker-310m<br/>上位 20 件だけ並べ直し"]
    RR -->|"off (既定)"| TH
    CE --> TH{"閾値判定<br/>融合前の密スコアが<br/>全件 0.85 未満か"}
    TH -->|"全件未満"| NH["no_hit<br/>閾値未満の上位を low_confidence で返す<br/>+ grep への切替の提案"]
    TH -->|"ヒットあり"| OUT["上位 k 件を返す (既定 5・再試行時 3・最大 10)<br/>チャンク + 親セクション (上限 3,000 字)<br/>+ 見出しパス (出典) + score"]
```

- 密スコアは ruri-v3-310m のコサイン、疎スコアは bge-m3 の語彙重みです。複数クエリはそれぞれのスコアを max で融合してから、2 つの順位を RRF（k=60）で融合します。
- 閾値判定には、再ランクや RRF の値ではなく、融合前の密スコアを使います。返す上位 k 件の全部が 0.85 未満なら `no_hit` です。ただし何も返さないと LLM がすぐに「確認できない」へ進むため、閾値未満の上位 3 件を `low_confidence` つきで返し、質問に答えている記述だけを使うよう促します。
- 再ランクは設定で着脱できます。既定は off（単機・CPU）で、検索専用の GPU があるときに on にします。
- 親セクションは、ヒットしたチャンクの所属セクションの本文です。表の行が兄弟のチャンクに割れても、前提条件や見出し行がここに入ります。長いときは、ヒットの位置を中心に切ります。
- **補正（`usecases/tools.py` が `answers/knowledge_terms.py`・`answers/rare_terms.py` を呼ぶ）**: 上位 k 件にクエリの語（場所の名前と、問われている語）が同じ行にそろうものが無いとき、上位 10 件までからそろう 1 件を k 番目に繰り上げます（`SEARCH_PROMOTE_POOL`）。また、問いの語のうちナレッジの 3 編以下にしか出ない語（例: 「喫煙」「ニホンカモシカ」）は、その語を含む節を結果に 1 件入れます（`SEARCH_RARE_TERM_MAX_DOCS`）。
- `top_k` は、モデルが小さい値を入れても既定より小さくしません。必要なヒットを落として「記載がありません」と答える失敗があったためです。

### 5.3 grep_knowledge の内部

- 引数はリテラル文字列 1 つで、正規表現は使えません。資料の全行を走査し、一致した行とその前後（表なら見出し行を含む同一ブロック）を返します。
- 別称（例: 「滝の小屋」）を含む語は、常に正式表記へ展開し、正式表記と入力どおりの表記の両方で探します。別称がコーパスに実在していても取りこぼさないためです。展開したときは `expanded_from` に出し、回答には正式表記を使わせます。別称辞書は `catalog/aliases.json` です。
- 問いの文があるときは、問いに沿う行を先に並べ替えてから件数で切ります（既定 8 件、最大 20 件）。

## 6. 流し終えた本文の整形

通常のターンの本文は、逐次 `token` で流します。流し終えたあとの整形は `usecases/chat_turn/finalize.py` の 2 つの表（`STREAMING_STAGES`、`FINAL_STAGES`）が唯一の順序の定義です。

- **本文を流しながら足す段**（`STREAMING_STAGES`）
  - プランのターンの整理: LLM の本文は捨て、説明文（と、事実の段落）だけを採ります。
  - 空の本文の救済: ツール結果があるのに本文が空のとき、ここまでのツール結果だけで 1 回書かせます。
  - 「資料では確認できなかった」の裏取り: 該当の答えがあれば、コードが検索を 1 回だけやり直して確かめます（`recheck.py`）。
- **最終本文を決める段**（`FINAL_STAGES`）: 照合（`check_answer`）→ 安全上の注意の追加 → 表示中の体験の補足 → 問いの補足 → 言い回しの掃除 → 行き止まりの救済 → 保留中の問いの追記。最後に、差し替えがあれば `answer_replace` を 1 回、続けて `done`（出典・強調・カード）を送ります。

照合（`usecases/answer_check/`）は、LLM の文章を次の点でプラン・ツール結果・発話に照らします。

- 数字（時・分・円・m・km・日・℃・%）、曜日、URL、電話番号、「◯名／◯人」、施設名、地域（秋田・山形）
- 「安全です」「大丈夫です」のような言い切り・断定、車椅子・ペットで行けるという断定
- ナレッジ対象外の場所についての推測
- このターンのツール結果に無い編・見出しの出典
- 内部のツール名・「呼び直します」のような後の動作の約束

違反は、決まった直し方を優先します。言い切りは必ず言い換えて文を残し、文を落とすのは根拠の無い記述の文だけです。それで本文が空になったときだけ、LLM の短い書き直し（1 回・温度 0）を挟み、照合を通り、元の本文の根拠のある数字・名前を残しているときだけ採ります。表現の規則違反はプロンプトだけでは頭打ちになるため、出力のあとに機械で確実にします。

## 7. 計画エンジンと検査

プランは LLM ではなく、決定的な計画エンジンが組みます（`usecases/planning/`）。同じ入力には同じプランを返します。LLM の役割は、`plan_day` の引数として発話の読み取り（日付・人数・同行者・関心など）を渡すことと、事実の質問に答えることです。

`planning/` は下から上へ、5 つのサブパッケージが一方向に積み重なります（上は下を import してよく、下は上を import しません。`backend/tests/architecture/test_layering.py` が検査します）。

| サブパッケージ | 役割 |
|---|---|
| `core/` | データの型・暦・候補の判定（`gates.py`）・採点（`scoring.py`）・組み立て（`assemble.py`）・検証（`verify.py`）。発話も状態の書き換えも知らない |
| `read/` | 発話を読む純粋な関数（地名・関心・日付・直しの依頼など）。状態を書き換えない |
| `apply/` | 読んだ結果を状態へ当てる（条件・好み・出発地・聞き取りの答え） |
| `write/` | 状態から文章・カード・問いを作る（説明文・理由・聞き取りの問い） |
| `run/` | プランを組んで返す段と入口（`engine.py`、直しの実行、`plan_day` の本体 `run_plan_day.py`） |

- **候補の判定**: 営業期間・日の入り・冬期閉鎖・気象庁の警報・体力・同行者などの規則で、体験を置けるかを段の順に判定します。上の段で除外した体験は下の段で評価しません。判定の規則は `chokai_knowledge/data/gate_rules.json` が持ちます。
- **組み立て**: 成立するかを先に確かめ、好みは順位で比べて、1 日の行程を時刻順に探します（`assemble.py`）。時刻の見積もりは、事前に計算した移動時間の表（`chokai_knowledge/data/travel_times.json`）と、表にない組の直線距離からの見積もりです。実行時に OSRM を待ってプランを組むことはありません。
- **検査器**: 組んだプランを、判定のコードを使わない別の検査器（`core/verify.py`）が、データと条件から直接もう一度確かめます。時刻の重なり・移動の間隔・昼、件数と重複、今日の計画の窓、入れてはいけない体験、必ず付く注意が対象です。違反があればその組を捨てて次点を採ります（`assemble.py`）。安全の不変条件は、1 年分のプランを総当たりするテスト（`backend/tests/planning/engine/test_planning_invariants.py`。既定は 3 日おき、`-m slow` で 365 日すべて）でも確かめます。
- **説明文**: プランの説明文・理由・注意はコードが `PlanPayload` から組み立てます。LLM に書かせると、入れなかった理由を言い換えて誤ったためです。
- **データ**: 体験・場所・規則・交通などの JSON（`chokai_knowledge/data/`）を起動時に読み、規則 ID や場所の参照の整合・必須項目・英訳の数字の一致を検査します。違反があれば起動しません。データの鮮度（期限切れ・60 日以内の期限切れ）は起動時に警告し、`GET /health` の `data` に載せます。

プランの操作（`POST /plan`、チャットでの直しの頼み）は、保存してある最新の snapshot と嗜好から状態を合成し、操作を適用してこのエンジンで組み直します（[api.md](api.md) の 2.4）。

## 8. 永続化と運用の境界

- 会話・発話・プランの snapshot・登録したプラン・利用者・操作の記録は PostgreSQL に保存します。`/chat` は、受けた発話をストリームを開く前に保存し、`plan` イベントを流すときに snapshot を、`done` の直前に assistant の最終の文（`answer_replace` 後）を保存します。保存先のデータの定義は [data-dictionary.md](data-dictionary.md)、移行の規則は [migrations.md](migrations.md) です。
- 同時に生成できる数には上限（`CHAT_MAX_CONCURRENT`。未設定なら健全な vLLM 1 台につき 4）があり、超えた分は順番待ちにして、待ち位置を SSE `queue` で流します。同じ利用者の `/chat` と `/plan` は、同時には 1 つしか進めません。API は 1 プロセスで動かす前提です。
- 道順は OSRM（車・徒歩）で、気象庁の予報・警報は外部から取得します。これらが使えなくても、プランは天気「不明」・道順なしで組めます。
- 構成の概要と数字は [engineering.md](engineering.md)、起動と開発の手順は [development.md](development.md)、運用は [operations.md](operations.md) を見てください。
