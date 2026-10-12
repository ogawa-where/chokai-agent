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

event: answer_replace   ← Stage 2（21編 §17）。流し終えた本文が照合に落ちたときだけ。done の直前に1回
data: {"text": "…差し替え後の本文の全体…", "reasons": ["assertion"]}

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
| `token` | `on_chat_model_stream`（最終応答のみ。ツール引数生成中のトークンは流さない）。`plan_day` のターンはコードが書いた説明文（`tool_end` の直後に1回） | 本文の逐次描画 |
| `answer_replace` | 本文を流し終えたあとの照合（通常のターン。プランのターンは下の例外だけ。21編 §17） | そのターンの吹き出しの本文を `text` で**置き換える**（下の契約） |
| `done` | グラフ END 到達 | 出典リスト描画 |
| `error` | 例外ハンドラ | エラー表示。`recoverable: true` なら再送ボタン |

`finish_reason`: `stop`（通常）/ `budget`（二重予算による強制回答）/ `error`。

`plan_day` が走ったターンでは、本文（プランの説明）を**コードが `PlanPayload` から組み立て**（日付・地域、枠ごとの体験と
理由の文、発話が名指しした入れなかった体験とその理由の文をそのまま、注記、「注意はカードをご確認ください。」）、`plan` と
`tool_end` の直後に `token` 1回で流す。LLM はプランの説明を書かない（入れなかった理由を言い換えて誤ったため。17編 §3.5）。
プランだけのターンは `plan_day` のあとに LLM を呼ばずに `done` まで進む
（`tool_start(plan_day)` → `plan` → `tool_end` → `token` → `done`）。`need_date`・`day_over` は定型文。
それ以外のターンは従来どおり逐次で流し、流し終えてから照合して、違反があれば `answer_replace`（下記）で差し替える。
発話がプランの相談と一緒に個別の事実（駐車場・トイレ・料金など）を聞いているときは、`plan_day` のあとに検索を1回だけ行い、
LLM にはその事実の答えだけを書かせる。その段落は通常のターンと同じ照合を通してから、説明文のあとに `token`（先頭に空行）で流す
（`tool_start(plan_day)` → `plan` → `tool_end` → `token`（説明文）→ `tool_start(search_knowledge)` → `tool_end` → `token`（事実の段落）→ `done`）。
`PlanPayload.status` は `ok` / `need_date`（日付を聞く。`date_chips` あり）/ `day_over`（今日の行程の時間が過ぎた）。

#### `answer_replace` の契約（Stage 2・21編 §17）

通常のターン（`plan` を送らないターン）は、本文を従来どおり `token` で逐次流し、流し終えてから照合する
（成立可否の言い切り＝E4c、ナレッジ対象外の場所の所在地・特徴の推測、そのターンのツール結果に無い電話番号・
「◯名／◯人」・施設名）。違反があれば直した本文を `answer_replace` で送る。

```jsonc
event: answer_replace
data: {
  "text": "…",          // 差し替え後の本文の全体（空にはならない）。Markdown は token と同じ扱い
  "reasons": ["assertion", "out_of_scope", "phone", "count", "name"]  // 見つかった違反の種類（重複なし・昇順）。1つ以上
}
```

- 送るのは**1ターンに最大1回**、最後の `token` のあと・`done` の直前。`plan` を送ったターンでは原則送らない
  （説明文はコードが書き、事実の段落は照合してから流す）。例外は `reasons: ["plan_updated"]`：同じターンで
  `plan_day` が2回走った（最新のプランの説明文に差し替える）、または `plan_day` を呼んだ生成の前置きが流れてしまった
- クライアントは、**そのターンのアシスタントの吹き出しの本文（それまでに受けた token の連結）を `text` で置き換える**。
  追記ではない。会話の履歴として次のリクエストで送る `assistant` の `content` も、置き換えた `text` にする
- `done.citations` は置き換えた本文から作る（置き換えで消えた編は出典に出ない）
- `reasons` は表示の補助（例:「表現を確認して一部を直しました」の小さな注記）。値: `assertion`（言い切りを
  「〜と記載されています」「〜とは限りません」に直した）、`out_of_scope`（対象外の場所の説明を削った）、`phone`・`count`・`name`・
  `period`（根拠の無い電話番号・人数・施設名・時期の言い方を削った）、`relation`（ツール結果に無い位置の関係
  「◯◯付近の」「◯◯の隣に」の語句だけを削った）、`duplicate`（同じ本文の繰り返しを1回に）、
  `plan_updated`（上記）。未知の値は無視する
- 置き換えは決まった直し方を優先する。言い切りは必ず言い換え、文は落とさない（ツール結果にある「通年営業」は
  「「通年営業」と記載されています」）。文を落とすのは根拠の無い記述（電話番号・人数・施設名・時期・対象外の推測）だけ。
  それで本文が空になったときだけ LLM の短い書き直し（1回・温度0）を挟み、照合を通り、かつ元の本文の根拠のある
  数字・名前を残しているときだけ採る。待ち時間は決まった直し方で数ミリ秒、書き直しを挟むと数秒。
  その間に `done` は来ないので、クライアントは `done` までを1ターンとして扱う
- `answer_replace` を知らないクライアントは無視してよい（流した本文がそのまま残るだけ）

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
| `ANSWER_CHECK_ENABLED` | `true` | 通常のターンの照合と `answer_replace`（21編 §17） |
| `ANSWER_REWRITE_MAX_TOKENS` / `ANSWER_REWRITE_TIMEOUT_S` | `700` / `30` | 照合に落ちた本文の LLM 書き直し（1回・温度0） |
| `ALLOW_SEARCH_AFTER_PLAN` | `true` | プランと一緒に聞かれた事実のため、`plan_day` のあとに検索を1回許す |
| `SEARCH_PROMOTE_POOL` | `10` | 上位 k 件にクエリの語のそろう行が無いとき、この件数までから1件繰り上げる（0で無効） |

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
