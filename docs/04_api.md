# フェーズ4: API設計

- ステータス: 確定（2026-08-03）
- 前提: `03_tools_and_eval.md`（R10 LangGraph / R11 レイヤード構成）

---

## 1. エンドポイント

| メソッド/パス | 役割 | 層 |
|---|---|---|
| `POST /chat` | チャット1ターン。SSE ストリームを返す | routers/chat.py |
| `GET /health` | 死活＋インデックス/LLM接続状態 | routers/health.py |
| `POST /plan` | 1日プランの組み直し（チップ・外す・固定・元に戻す）。LLM なし・JSON（Stage 2。21編 §7.2） | routers/plan.py |

Stage 1 は `/chat`・`/health` の2つのみ。認証なし（非スコープ）、セッション管理なし。

## 2. POST /chat

### 2.1 リクエスト

```jsonc
{
  "messages": [                       // クライアントが全履歴を毎回送る（ステートレス）
    {"role": "user", "content": "..."},
    {"role": "assistant", "content": "..."},
    {"role": "user", "content": "そこって冬でも行ける？"}
  ]
}
```

- サーバーは会話状態を持たない（NFR-8: 個人情報を収集しない、と整合）
- `messages` は user/assistant のみ。system はサーバー側で付与（クライアントから注入不可）
- 上限: メッセージ40件 or 合計30,000字。超過は 413
- （Stage 2）任意の `"plan_state": {...} | null`（21編 §6.1 の `PlanState`）。クライアントが持つプランの状態を毎回送る。
  あるとき、サーバーは今のプランを組み直して要約（日付・地域・前提・枠の体験名・外した体験。600字以内）を
  システムプロンプトの末尾に足す（「午後のやつ」を LLM が理解するため）。不正な値は 422

### 2.2 レスポンス: `text/event-stream`

```
event: tool_start
data: {"id": "tc_1", "tool": "search_knowledge", "label": "ナレッジを検索中: 獅子ヶ鼻湿原 冬期の入域", "queries": ["..."]}

event: tool_end
data: {"id": "tc_1", "tool": "search_knowledge", "hit_count": 5, "no_hit": false, "elapsed_ms": 240}

event: plan            ← Stage 2。ツール plan_day が走ったときだけ。tool_start の直後・tool_end の前
data: {"status": "ok", "date": "2026-10-18", "slots": [...], "plan_state": {...}, ...}   // PlanPayload（/plan の "plan" と同じ形）

event: token
data: {"text": "獅子ヶ鼻湿原は"}

event: done
data: {"finish_reason": "stop", "citations": [{"doc": "04_主要景勝地.md", "heading_path": ["…"]}], "tool_calls": 2, "context_chars_used": 8400}

event: error
data: {"message": "vLLM に接続できません", "recoverable": false}
```

| イベント | 発生元（LangGraph astream_events との対応） | UI表示（FR-1.4） |
|---|---|---|
| `tool_start` | `on_tool_start` | 「🔍 ナレッジを検索中: …」バッジ |
| `plan` | `on_tool_end`（`plan_day` のみ。`tool_end` の直前） | プランのカード・地図。`plan_state` をクライアントの状態として保存 |
| `tool_end` | `on_tool_end` | バッジを完了状態に（`plan_day` は `hit_count`＝体験を置いた枠の数） |
| `token` | `on_chat_model_stream`（最終応答のみ。ツール引数生成中のトークンは流さない） | 本文の逐次描画 |
| `done` | グラフ END 到達 | 出典リスト描画 |
| `error` | 例外ハンドラ | エラー表示。`recoverable: true` なら再送ボタン |

`finish_reason`: `stop`（通常）/ `budget`（二重予算による強制回答）/ `error`。

`plan_day` が走ったターンでは、LLM の説明文を**ためて照合**（21編 §7.4: 体験名・単位つきの数字・曜日・URL・禁止表現）
してから `token` で流す（1〜数チャンク）。違反があればコードの定型文に差し替える。それ以外のターンは従来どおり逐次。
`PlanPayload.status` は `ok` / `need_date`（日付を聞く。`date_chips` あり）/ `day_over`（今日の行程の時間が過ぎた）。

### 2.4 POST /plan（Stage 2・21編 §7.2）

```
リクエスト: { "plan_state": {...}, "action": {"kind": "chip", "chip_id": "easier"} | null }
応答（JSON）: { "plan": { ...PlanPayload... } }   不正な操作は 422
```

`action.kind`: `chip` / `remove`（`activity_id`, `reason`）/ `pin`・`unpin`（`slot`）/ `set_condition`（`key`, `value`）/ `recompute`。
LLM を使わない（目標 1秒以内）。フロントの nginx は `/chat`・`/plan`・`/health` を backend へ中継する。

### 2.3 途中切断

クライアント切断を検知したら LangGraph の実行をキャンセル（asyncio cancellation）。vLLM への生成要求も中断する。

## 3. 内部境界（単機↔2台構成）

```
usecases（LangGraphループ・ツール）
   │  KnowledgeStorePort（Pythonプロトコル）
   ▼
crud/knowledge_store.py          ← Stage 1 実装: 同一プロセス（in-process）
   （将来: RETRIEVER_BASE_URL 設定時は HTTP クライアント実装に差し替え。
     search/grep と同シグネチャの薄い FastAPI を検索サーバー側に立てる）
```

- Stage 1 は **in-process のみ実装**。ポート（抽象）だけ切っておき、HTTP 実装は2台構成移行時に追加
- LLM 接続は `VLLM_BASE_URL`（OpenAI互換）。モデル名は `VLLM_MODEL`

## 4. 設定（core/settings.py、環境変数）

| 変数 | 既定 | 意味 |
|---|---|---|
| `VLLM_BASE_URL` | `http://localhost:8000/v1` | vLLM OpenAI互換API |
| `VLLM_MODEL` | （フェーズ5で確定） | |
| `EMBED_DEVICE` | `cpu` | ruri/bge の実行デバイス |
| `RERANK_ENABLED` | `false` | 2プロファイル制（R2） |
| `NO_HIT_THRESHOLD` | `0.85` | R3 |
| `TOP_K_DEFAULT` / `TOP_K_RETRY` | `5` / `3` | R1・R9 |
| `LOOP_MAX_TOOL_CALLS` | `6` | R4 |
| `CONTEXT_CHAR_BUDGET` | `12000`（実装の既定は `TURN_CONTEXT_BUDGET_CHARS=9500`。21編 §14） | R9 |
| `KNOWLEDGE_DIR` / `CACHE_DIR` | リポジトリ相対 | |
| `KNOWLEDGE_DATA_DIR` | `chokai_knowledge/data` | 計画エンジンのデータ（コンテナでは `/knowledge/data`） |

## 4.5 06編（フロント調査）からの確認事項への回答（2026-08-03 確定）

1. **履歴上限**: §2.1 のとおり40件/30,000字で413。クライアント側でも直近20往復に切ってから送る（06編 Step 6 に反映済みの前提でよい）
2. **`tool_start`/`tool_end` の `id`**: LangGraph `astream_events` の `run_id` をそのまま使う（一意性・start/end の対応付けに十分）
3. **`tool_end` のフィールド確定**: `{id, tool, hit_count, no_hit, top_score, docs（ヒットdocの重複排除リスト）, total_matches（grepのみ）, expanded_from（grepのみ）, elapsed_ms}`
4. **`done.citations` は「LLM が引用した分」ではなく全ヒットに近い側へ倒さない**——**そのターンでツールが返し、かつ応答本文が出典表記（編名）で言及した doc** を送出する。実装は「ツール結果の doc 集合 ∩ 本文中の編名マッチ」の機械抽出（Stage 1 の簡易実装として十分。E4で出典100%は本文側で担保）
5. **SSEヘッダ**: `Cache-Control: no-cache` / `X-Accel-Buffering: no` / `Connection: keep-alive` を必須とする

## 5. エラー方針

- vLLM 不達: SSE を開いてから `error`（recoverable: false）。ヘルスは 503
- ツール内部例外: そのツール呼び出しを失敗としてLLMに返し（「検索が一時的に失敗した」）、ループは継続。同一ツールが2連続で例外なら `error` で打ち切り
- 入力バリデーション: SSE 開始前に 422
