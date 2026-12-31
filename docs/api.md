# API

HTTP API と SSE イベント、エラーの形、設定の一覧です。§1 の表が全エンドポイントです。全体の構成は [architecture.md](architecture.md) を見てください。

---

## 1. エンドポイント

| メソッド/パス | 役割 | 層 |
|---|---|---|
| `POST /chat` | チャット1ターン。SSE ストリームを返す | routers/chat.py |
| `GET /health` | 死活＋インデックス/LLM接続状態 | routers/health.py |
| `POST /plan` | 1日プランの組み直し（チップ・外す・固定・戻す・元に戻す）。組み直しに LLM は使わず、JSON で返す（問いの文を書くときだけ LLM を使います）（§2.4） | routers/plan.py |
| `POST /auth/register` | 登録。`{display_name, password?}`（1〜40字。`password` は管理者の呼び名のときだけ要る合言葉で、無ければ 401 `password_required`、違えば 401 `password_wrong`、失敗が多いと 429。ログインと同じ失敗回数。呼び名が使用済みなら 409 `name_taken`）→ 201 `{role, is_admin, login_id, display_name}`。セッション Cookie を発行（管理者の呼び名を合言葉つきで登録した場合は、最初のセッションから管理者＝`is_admin: true`。次のログインを待たない）。言語は `Accept-Language` の先頭が ja なら `ja`、ほかの言語なら `en`、ヘッダが無い・空なら `ja` | routers/accounts.py |
| `POST /auth/login` | ログイン。`{name, password?}`（`name` は旧名 `login_id` でも可。パスワードは管理者の呼び名のときだけ）→ `{role, is_admin, login_id, display_name, lang}`。セッション Cookie を発行。知らない呼び名は 404（`name_not_found`）、パスワードの不足・誤りは 401、失敗が多いと 429 | routers/accounts.py |
| `POST /auth/logout` | ログアウト。セッションを失効させ Cookie を消す → 204（本文なし。未ログインでも 204） | routers/accounts.py |
| `GET /auth/me` | ログイン中の利用者 → `{role, is_admin, login_id, display_name, lang}`。未ログインは 401 | routers/accounts.py |
| `PUT /auth/interests` | オンボーディングで選んだ関心を嗜好に保存。`{tags: [InterestTag, ...]}` → 204。知らないタグは 422 | routers/accounts.py |
| `PUT /auth/lang` | 利用者の言語。`{lang: "ja" \| "en"}` → 204。それ以外は 422。以後に組むプラン・コードが作る文がこの言語になる（§1.2） | routers/accounts.py |
| `GET /conversations` | これまでの相談の一覧（§1.3）。最新から最大200件 | routers/conversations.py |
| `POST /conversations` | 新しい会話（title は利用者の言語で「新しい相談」／「New conversation」）を作る → 201 会話の詳細（下記） | routers/conversations.py |
| `GET /conversations/latest` | 最新の会話の詳細。会話が無ければ 404 | routers/conversations.py |
| `GET /conversations/{id}` | 会話の詳細。無い・他人の会話は 404 | routers/conversations.py |
| `POST /conversations/{id}/cancel` | JSON body `{ "message_id": 123 }`（必須の整数）。指定の message がこの会話に属する最後の user 発話で、`meta.kind` が `plan_note` でなく、後続の assistant が無い場合だけ削除し `{ "deleted": true, "pending": false }`。対象が無い・条件を満たさない・削除済みなら `{ "deleted": false, "pending": false }`（冪等）。ログイン必須、無い・他人の会話は404 | routers/conversations.py |
| `POST /conversations/cancel` | JSON body `{ "client_turn_id": "…" }`。ログイン必須。呼び出した利用者の全会話から `meta.client_turn_id` が一致する message を探し、その会話の最後の message で user、`meta.kind` が `plan_note` でなく、後続の assistant が無い場合だけ削除し `{ "deleted": true, "pending": false }`。一致する保存済み message が無ければ利用者単位で取消を 10 分間記録し `{ "deleted": false, "pending": true }`。条件不成立・削除済みは `{ "deleted": false, "pending": false }`（404 にしない）。他人の id には作用しない。停止時は応答ヘッダや `turn` の到着前も含めこの経路を使う | routers/conversations.py |
| `POST /plans/saved` | プランの登録。`{conversation_id, snapshot_id}` → 201 `{id}`。同じ内容が登録済みなら 200 `{id, duplicate: true}`（§2.5） | routers/saved_plans.py |
| `GET /plans/saved` | 本人の登録したプランの一覧（新しい順） | routers/saved_plans.py |
| `GET /plans/saved/{id}` | 登録したプラン1件（登録時の payload のまま）。他人・無い id は 404 | routers/saved_plans.py |
| `DELETE /plans/saved/{id}` | 削除 → 204。他人・無い id は 404 | routers/saved_plans.py |
| `POST /route` | プランの道順（OSRM）。`{conversation_id, snapshot_id, origin?, origin_mode?, origin_ref?, destination?, destination_mode?, destination_ref?, profile?, trigger?}` → `RoutePayload`（§2.6） | routers/route.py |
| `GET /route/origins` | 出発点の候補（道の駅・主な施設）`[{id, label, lat, lon, kind, aliases, name_en}]`。先頭が既定（道の駅おおうち「ぽぽろっこ」） | routers/route.py |
| `GET /route/places` | 出発点の地名検索。クエリ `q`（200字まで）・`limit`（1〜50、既定10）→ 候補の配列。範囲外の既知の地名は `{out_of_area: "…"}` | routers/route.py |
| `GET /conversations/{id}/proposals` | 会話の過去の案の一覧（`ProposalItem`）。無い・他人の会話は 404 | routers/conversations.py |
| `PATCH /conversations/{id}` | 相談の題・ピン・復元。`{title?, pinned?, restore?}` → 204（§2.8） | routers/conversations.py |
| `DELETE /conversations/{id}` | 相談の論理削除 → 204（§2.8） | routers/conversations.py |
| `PATCH /plans/saved/{id}` | 登録プランの題・復元。`{title?, restore?}` → 204。同じ内容を `/saved-plans/{id}` でも受ける別名が backend にある（nginx は中継しない）。復元で同じ内容が登録済みなら 409 | routers/saved_plans.py |
| `POST /events` | 画面の操作（タイムラインのタップ）の記録。`{conversation_id?, kind: "timeline_tap", data}` → 204 | routers/events.py |
| `POST /stt` | 音声入力。本文は音声（Content-Type が音声）、クエリ `lang`（`ja`・`en`・`auto`）→ `{text, language, duration_ms}`。400・413・415・422・429・503（§5.1） | routers/stt.py |
| `GET /model` | 画面用のモデル情報 `{active, switching, models}` | routers/model.py |
| `GET /areas/boundaries` | 地域の境界の GeoJSON（ETag。`If-None-Match` が合えば 304）。ログイン不要 | routers/areas.py |
| `GET /knowledge/section` | 出典の本文。クエリ `path`・`heading` → `{path, heading, text}`。無ければ 404（`source_not_found`）。nginx では中継しない | routers/knowledge.py |
| `GET /admin/users` | 管理者のみ。利用者の一覧 `{users, me}` | routers/admin.py |
| `PUT /admin/users/{id}/role` | 管理者のみ。`{role: "admin" \| "member"}` → 変更後の利用者。最後の管理者は外せない（409） | routers/admin.py |
| `GET /admin/model` | 管理者のみ。モデルの切り替えの状態 | routers/admin.py |
| `POST /admin/model` | 管理者のみ。`{target: "detailed" \| "fast"}` → 切り替えを始めたら 202、もう同じなら 200（本文は `{active, switching, target}`） | routers/admin.py |

`/health`・`/auth/register`・`/auth/login`・`/auth/logout`・`/areas/boundaries` を除くすべてがログイン必須で、未ログインは 401。

会話の詳細（`POST /conversations`・`GET /conversations/latest`・`GET /conversations/{id}` の応答）:

```jsonc
{
  "conversation": {"id": 12, "title": "...", "started_at": "...", "last_at": "..."},
  "messages": [{"id": 1, "role": "user", "content": "...", "created_at": "...", "meta": {...}}, ...],
  "plan": { ...PlanPayload... } | null,   // 最新 snapshot の payload（無ければ null）
  "snapshot_id": 34 | null,
  "generating": false         // その利用者の生成（/chat・/plan）がこの会話で進行中か（別の会話を生成中なら false。会話が分からない準備中・/plan の間は true。POST /conversations は常に false）
}
```

`messages` は保存した順。assistant の `content` は `answer_replace` 後の最終の文。`/plan` の成功ごとに
role=user・`meta.kind == "plan_note"` の1行（「（プランを更新しました：…）」）が入る。

リクエスト本文のモデルは未知の項目を受け付けない（`extra="forbid"`。余計な項目は 422 `validation_error`）。
ただし `POST /auth/login`（`name` と旧名 `login_id` の両方を許す）、`PUT /auth/interests` の本文（`{tags}` の埋め込み）、`POST /plan` の `action` の中身は対象外。
成功のステータスは、資源を作る `POST /auth/register`・`POST /conversations`・`POST /plans/saved` が 201、
本文の無い PUT・PATCH・DELETE・`POST /auth/logout`・`POST /events` が 204、ほかは 200
（`POST /admin/model` は切り替えを始めたときだけ 202）。CORS の許可メソッドは GET・POST・PUT・PATCH・DELETE・OPTIONS
（`backend/tests/api/test_cors.py` が実際のルートのメソッドとの食い違いを見張る）。

### 1.1 セッション（Cookie）

- 登録・ログインの応答で Cookie `session`（不透明なトークン）を発行する。`HttpOnly`・`SameSite=Lax`・`Path=/`・有効7日
- `Secure` 属性は設定 `cookie_secure`（HTTPS で公開するときに `true`）
- 一般の利用者にパスワードは無い。登録した呼び名（`login_id`）だけでログインする。管理者の呼び名だけ、設定 `ADMIN_PASSPHRASE` の合言葉（`password`）が要る。個人情報は集めない
- ログインが必要なエンドポイントは Cookie から利用者を引く。無い・無効・期限切れは 401

### 1.2 言語

- 利用者の言語 `users.lang`（`ja`／`en`）。`/auth/login`・`/auth/me` が返す。`PUT /auth/lang` で変える
- `users.lang` に従うもの：プランの payload の文（前提の語・チップ・注記・理由・判定の注意・日付と時刻のチップ・変化の1行）、
  プランのターンの説明文、新しい会話の題（「新しい相談」／「New conversation」）、登録したプランの題と一覧の枠の見出し、
  `POST /route` の `error`
- 発話の言語に従うもの：LLM の答えと、通常のターンでコードが答えに足す文（安全の注意の見出しなど）
- 言語を変えても、保存済みの payload（表示中のプラン・登録したプラン）は組んだときの言語のまま
- 体験名・施設名などのデータの文は英語でも日本語のまま（英語の文の中では引用符で囲む）

### 1.3 GET /conversations（これまでの相談）

ログイン中の利用者の会話を最大200件返す（固定・新しい順。ページ送りは無い）。未ログインは401。
ピン留め（`pinned`）した会話が先、そのなかで `last_at` 降順、同じ時刻なら `id` 降順。発話（messages）が1つも無い会話と他人の会話は除く。
該当する会話が無ければ `[]`。

```json
[
  {
    "id": 12,
    "title": "鳥海山の近くで遊びたい",
    "started_at": "2026-10-22T01:00:00Z",
    "last_at": "2026-10-22T02:00:00Z",
    "has_plan": true
  }
]
```

応答の各行は `id`（会話ID）、`title`（会話の題）、`started_at`（開始日時）、
`last_at`（最終更新日時）、`has_plan`（プランの有無）、`pinned`（ピン留め）の6項目。
`has_plan` は payload の `status` が `"ok"` の snapshot が1つ以上あるときだけ真。
`"need_date"` の snapshot だけなら偽。最新の snapshot に限らず判定する。

## 2. POST /chat

### 2.1 リクエスト

```jsonc
{
  "conversation_id": 12,              // 省略・null なら会話を新しく作る（title は message の先頭30字）
  "message": "そこって冬でも行ける？"   // この発話だけ（1字以上）
}
```

- `client_turn_id`: 任意（UUID、64字まで）。同じ値の発話はもう送ってあれば 409 `turn_already_sent`（取消の突き合わせにも使う）。`here`: 任意の `{lat, lon}`（現在地。許可されたときだけ送る）。
- `ask_only`: 任意の真偽値（省略時 false）。表示中の `ok` のプランがあるとき、そのターンは状態もプランも変えず質問として答える。
  学習した嗜好・条件・時刻・日付も更新しない。表示中のプランが無いか `ok` でなければ通常のターンとして扱う。
- ログイン必須（Cookie `session`）。未ログインは SSE を開く前に 401（JSON）
- 履歴と状態はサーバが会話から読む。クライアントは履歴も `plan_state` も送らない
  - 履歴: 保存した messages を、同じ role の連続を改行で結合したうえで直近20往復・合計6,000字に切る。連続した user 発話は最新2,000字を残す。最後の1件だけでも上限を超える場合は末尾を残して短縮する。先頭の assistant は落とす
  - 状態: 会話の最新 snapshot の state を土台に、利用者の嗜好（会話をまたぐ）を上書きして作る。どちらも無ければ状態なし。
    会話に snapshot（表示中のプラン）があるとき、その要約（600字以内）をシステムプロンプトの末尾に足す。
    要約は最新 snapshot の payload から作る（天気の再取得で変わらない）。嗜好だけで snapshot が無い会話には足さない
- 応答ヘッダ `X-Conversation-Id`: 作った（または続けた）会話の id。最初の SSE `turn` イベントで、このターンの `user_message_id` も返す
- 他人の会話・存在しない `conversation_id` は SSE を開く前に 404（応答ヘッダ `X-Error-Code: conversation_not_found`）
- 上限: `message` は1〜2,000字。超過は 413。LLM の出力に混じった NUL は、保存・配信の前に取り除く。空文字・空白だけ・NUL・UTF-8 にできない文字（サロゲート単体）は 422（スキーマ検証。呼び名・合言葉・題・`answer` も同じ）。履歴はサーバ側で切る。
- 同じ利用者の `/chat`・`/plan` が進行中（順番待ちを含む）なら、SSE を開く前に 409（`detail: "chat_busy"`、`X-Error-Code: chat_busy`）。
  全体の生成枠が埋まっているときは、待たずに断らず順番待ちにして、SSE の `queue` で待ち位置を流す。
  待ちの期限（180 秒）を超えたら、SSE の `error`（`code: "chat_capacity"`、`recoverable: true`）を流して閉じる（`/plan` の JSON は 503）。
  枠は準備失敗・終了・切断時に解放する。
  `CHAT_MAX_CONCURRENT`（1以上）は、未設定なら健全な vLLM 1 台につき 4。単一 backend プロセス内で共有する。
- 同じ利用者の `/plan` どうしと、`/chat` の前提を読む準備は、プロセス内の利用者ごとの鍵で順番に通す（`/chat` は生成の間は持たない）。複数プロセス（worker）では守れないので、API は1プロセスで動かす前提。
- `conversation_id`・`snapshot_id`・保存プランの path ID は1〜2^63−1。範囲外は 422。
  登録名は前後空白を除いて1〜40字、ログインの呼び名は空でないこと。両方とも NUL は 422。
- `/plan` で `visit_date` に ISO の日付（`set_condition`・`set_conditions`）を送るときは、今日（JST）から前後366日の範囲だけ受ける（外れたら不正な操作。`set_condition` は 422、`set_conditions` は 400）。保存済みの日付が日の出・日没を計算できないほど端（0001-01-01・9999-12-31 など）なら、読むときに「日付は未定」へ戻す（1 年以上前の日付でも計算できれば、そのまま）。元に戻すも同じ。
- `/plan` の action の文字列（`chip_id`・`activity_id`・`key`・文字列 `value`）は各200字まで。
  非有限数の `value` は 422。snapshot には操作 kind に必要な欄だけを保存する。
- 履歴の role は user/assistant のみ。system はサーバー側で付与する（保存する role も user/assistant のみ）
- 保存: 受けた発話はストリームを開く前に保存する。`plan` イベントを流すときに snapshot（trigger `chat`）と嗜好を、
  `done` の直前に assistant の最終の文（`answer_replace` 後）を保存する。途中で保存に失敗したら `error`
  （recoverable: true）を流して打ち切る

### 2.2 レスポンス: `text/event-stream`

`POST /chat` の本文に任意の `client_turn_id`（最大 64 字、UUID 形式）を入れられる。送信前にクライアントが発話ごとに作り、
保存する user message の `meta.client_turn_id` に記録する（省略・null は従来どおり。形式不正・長さ超過は 422）。
応答ヘッダや最初の `turn` を受け取る前に止めた場合も、この id で `POST /conversations/cancel` に取り消しを頼める。
`pending: true` は保存前の取消を受け付けたことを表す。`prepare_turn` は user message の保存直後に取消の記録（予約と取消済みの両方）を確かめ、該当すれば同じ条件つきの
削除をしてターンを中止する（モデル呼び出し・assistant の保存はしない）。この確認は StreamingResponse を作る前なので、`POST /chat` は
SSE ではなく HTTP 409（`{"detail": {"code": "cancelled"}}`、`X-Error-Code: cancelled`）を返す。取消の記録は利用者単位のプロセス内の
レジストリで 10 分で失効する（単一プロセスの構成でのみ有効。複数 worker にするなら共有ストアが要る）。client_turn_id は発話ごとに新しく作る。
同じ `client_turn_id` の発話が（利用者単位で）すでに保存されているときの `POST /chat` は、SSE を開く前に HTTP 409
（`code: "turn_already_sent"`）を返し、発話を保存せずモデルも呼ばない。保存するとき `meta.turn_scope`（利用者の id）も書き、
同時に 2 本届いた場合は一意索引で 1 本だけが通る。`client_turn_id` を送らない呼び出しは対象外（従来どおり）。
どちらの cancel も `{deleted: false, pending: false}` は削除の成功ではないので、クライアントは会話を読み直して履歴と照合する。

ストリームの最初のイベントは必ず `turn`。`user_message_id` は、このターンの開始前に保存した user message の整数 ID。
`POST /conversations/{id}/cancel` にこの ID を JSON body `message_id` として指定する経路は、ID が分かっている場合の代替手段です。中断（クライアント切断）のとき、そのターンでプランを保存済みなら
assistant のメッセージ（受け取った本文か、コードの説明文。`meta.plan=true`・`cancelled=true`）を保存して閉じる。

```
event: turn
data: {"user_message_id": 123}            // 保留中の問いを会話に残したときだけ "question_message": "…" も付く

event: tool_start
data: {"id": "tc_1", "tool": "search_knowledge", "label": "ナレッジを検索中: 獅子ヶ鼻湿原 冬期の入域", "queries": ["..."], "presearch": false}
                       ← presearch: 場所の書かれていない質問で、LLM より先にコードが候補の場所ごとに検索したとき true（architecture.md の 3）

                       ← プランの操作の足場の行は tool="_plan_action"・planKey（段の名前）つき（label は空。`ToolStartEvent.planKey`）

event: tool_end
data: {"id": "tc_1", "tool": "search_knowledge", "hit_count": 5, "no_hit": false, "elapsed_ms": 240}

event: plan            ← ツール plan_day・edit_plan が走ったときだけ。tool_start の直後・tool_end の前
data: {"status": "ok", "date": "2026-10-18", "slots": [...], "plan_state": {...}, ...}   // PlanPayload（/plan の "plan" と同じ形）

event: token
data: {"text": "獅子ヶ鼻湿原は"}

event: answer_replace   ← 流し終えた本文が照合に落ちたときだけ。done の直前に1回
data: {"text": "…差し替え後の本文の全体…", "reasons": ["assertion"]}

event: done
data: {"finish_reason": "stop", "citations": [{"doc": "04_主要景勝地.md", "heading_path": ["…"]}], "tool_calls": 2, "context_chars_used": 8400,
       "highlights": [{"start": 0, "end": 12, "kind": "answer", "text": "…"}], "thought": "…" | null, "elapsed_ms": 5300,
       "cards": [{"kind": "weather", ...}, {"kind": "activity", ...}]}   // cards は作れたときだけ（`DoneEvent.cards`。routers/chat.py が足す）

event: error
data: {"message": "AIサーバーに接続できませんでした。しばらくしてからお試しください。", "recoverable": false, "code": "llm_unreachable"}
```

`error` の `code`：`llm_unreachable`（vLLM 不達）・`llm_timeout`（vLLM の時間切れ）・`generic`（そのほか）。
順番待ちで枠が取れなかったときは `chat_capacity`（`/chat` の SSE。`/plan` の SSE は利用者の重複なら `chat_busy`）。
`error` の形は `/chat`・`/plan` とも `{message, recoverable, code}` の 1 つです（`schemas/chat.py` の `ErrorEvent`）。
`/plan` の SSE の業務エラー（会話が無い・操作が不正・モデル切り替え中など）は、HTTP と同じ `code`・文面で流す（§5.1）。
`message` は日本語の文です。画面は `code` から利用者の言語の文を選び、知らない `code` なら `message` を出す

| イベント | 発生元（LangGraph astream_events との対応） | UI 表示 |
|---|---|---|
| `turn` | router（`prepare_turn` で user message を保存した後、他の全イベントより先に1回） | `user_message_id` を保持し、既存の代替手段である message_id 指定の cancel に使える。停止時は通常 client_turn_id の経路を使う |
| `queue` | 生成枠が埋まっているときの順番待ち（`/chat` と、`Accept: text/event-stream` の `/plan`）。`turn` より前に流れる | `data: {"position": 2}` で待ち順を出し、`{"position": null}` で待ち終わり（このあと本編が始まる） |
| `tool_start` | `on_tool_start` | 「ナレッジを探しています：…」の行（文言は frontend。`presearch` なら「場所が書かれていないので…」） |
| `plan` | `on_tool_end`（`plan_day`・`edit_plan` のみ。`tool_end` の直前） | プランのカード・地図をクライアントが描く。状態（`plan_state`）はサーバが会話ごとに保存する（§2.1。クライアントは保存しない） |
| `tool_end` | `on_tool_end` | バッジを完了状態に（`plan_day` は `hit_count`＝体験を置いた枠の数） |
| `token` | `on_chat_model_stream`（最終応答のみ。ツール引数生成中のトークンは流さない）。`plan_day` のターンはコードが書いた説明文（`tool_end` の直後に1回） | 本文の逐次描画 |
| `answer_replace` | 本文を流し終えたあとの照合（通常のターン。プランのターンは下の例外だけ） | そのターンの吹き出しの本文を `text` で**置き換える**（下の契約） |
| `done` | グラフ END 到達 | 出典リスト描画 |
| `error` | 例外ハンドラ | エラー表示。`recoverable: true` なら再送ボタン |
| `result` | `/plan` の SSE だけ。`done` の代わりに結果を1回流す | `data` は JSON 応答と同じ（`plan`・`snapshot_id`・`conversation_id`） |

`finish_reason`: `stop`（通常）/ `budget`（二重予算による強制回答）/ `error`。

`plan_day` が走ったターンでは、本文（プランの説明）を**コードが `PlanPayload` から組み立て**る。
組めたときは日付・地域・体験の件数の1文と、雨の予報／予報未提供の場合の1文を基本とし、枠ごとの体験名・理由の列挙と「注意はカードをご確認ください」は出さない。
変化の1文、発話が名指しした入れなかった体験とその理由、未解決の日付・時刻の案内は残す。組めなかったときの文は従来どおり。
`plan` と `tool_end` の直後に `token` 1回で流す。LLM はプランの説明を書かない（入れなかった理由を言い換えて誤ったため）。
プランだけのターンは `plan_day` のあとに LLM を呼ばずに `done` まで進む
（`tool_start(plan_day)` → `plan` → `tool_end` → `token` → `done`）。`need_date`・`day_over` は定型文。
それ以外のターンは従来どおり逐次で流し、流し終えてから照合して、違反があれば `answer_replace`（下記）で差し替える。
発話がプランの相談と一緒に個別の事実（駐車場・トイレ・料金など）を聞いているときは、`plan_day` のあとに検索（search・grep 合わせて `POST_PLAN_SEARCH_MAX = 2` 回まで）を行い、
LLM にはその事実の答えだけを書かせる。その段落は通常のターンと同じ照合を通してから、説明文のあとに `token`（先頭に空行）で流す
（`tool_start(plan_day)` → `plan` → `tool_end` → `token`（説明文）→ `tool_start(search_knowledge)` → `tool_end` → `token`（事実の段落）→ `done`）。
`PlanPayload.status` は `ok` / `need_date`（日付を聞く。`date_chips` あり）/ `need_time`（今日・明日で出発が未定。
`time_chips` あり：id は `time:<分>`（例 `time:540`＝朝から（9時）、`time:780`＝午後から）と今日だけの `time:now`
（`/plan` が今の時刻の `time:<分>` に直す））/ `day_over`（今日の行程の時間が過ぎた）/ `need_question`（プランの前に条件を1つ聞く）/ `need_experience`（体験の候補を選んでもらう）/ `no_plan`（条件に合う体験が組めなかった）。
`PlanPayload.decisions` はプランの判断理由の配列（既定 `[]`）。各要素は `{ "key": "weather", "text": "…" }`。
`status` が `ok`・`no_plan` のとき、`weather`・`safety`・`conditions`・`area` に続けて、当てはまるときだけ `lunch_area`（お昼の場所への移動）・`peak`・`excluded` を並べ、`placed`、組み合わせられなかった好みがあれば `uncombined` が続く。条件の地域指定で午後が空いたときの `areas`、組めなかったときの `no_plan_recovery` が末尾に付くことがある。
`excluded` は除外0件なら省略し、既存 `excluded[].reason.text` の出現順で異なる理由を最大2つ使う。
`excluded` の文は件数を出さない（候補の総数は他の地域も含み、行程の「入れなかった体験 N 件」と食い違って見えるため）。
文はプランを組んだ時点の利用者の言語（日本語・英語）で backend が作る。
`need_date`・`need_time`・`day_over`・`need_question`・`need_experience` は空配列。既存 snapshot にこのフィールドが無い場合も空配列として扱う。
SSE `plan` と `POST /plan` の応答は同じ形。frontend は key でアイコンを選び、text をそのまま表示する。

`PlanPayload.question` は任意の確認の問い（既定 `null`）。`status` が `ok`・`no_plan` の応答には最大1件載せる。組む前に聞く `need_question`・`need_experience` の応答では、聞く問いがここに入る。
SSE `plan` と `POST /plan` の応答の両方で同じ形を使い、文とラベルは利用者の言語（日本語・英語）で返す。

```json
{
  "key": "has_car",
  "text": "車で行きますか？",
  "options": [
    { "label": "車あり", "action": { "kind": "set_condition", "key": "has_car", "value": true } },
    { "label": "車なし", "action": { "kind": "set_condition", "key": "has_car", "value": false } }
  ],
  "free_text": true
}
```

`options[].action` は既存の `PlanAction`。選択すると `/plan` で組み直し、次の未確認項目があれば次の問いを返す。
文章で答えたり、問いを無視して相談を続けたりしてもよい。
優先順は、同行者（`party`）、いちばん年下の年代（`youngest`）、人数（`party_size`）、車の有無（`has_car`）、体力（`effort`）、関心（`interest`）。
条件が既定のままのときだけ聞く（`youngest` は推定のときも聞く）。`effort` は聞き取りの段階か山に関心があるときだけ、`interest` は関心がまだ無いときだけ聞く。
どれも聞かず、お昼の場所の候補が2か所以上あるときは、お昼の問い（`lunch`）を1回聞く。
`interest` は選ばれた地域に多いタグを最大4つ使う。
`PlanState.asked: string[]`（既定 `[]`）に出した問いのキーを記録し、各項目は会話で1回だけ聞く。

#### 体験カードの理由

`plan.slots[].reason` は、従来の `code`・`text` に次を足す（旧応答に無い場合は `text` を表示する）。

| フィールド | 型 | 意味 |
| --- | --- | --- |
| `code` | string | 主句のコード。既存の値に `none`（主句なし）を追加 |
| `text` | string | 理由の全文。`clauses` を日本語は「。」、英語は ". " でつないだもの |
| `clauses` | string[] | 主句（好みに合う理由）＋副句（この日・この枠に置いた理由。最大 2 つ）。それぞれ 1 文。カードは `clauses[0]`、詳細は全文 |
| `codes` | string[] | 使った材料（優先順）：`interest` / `interest_inferred` / `season` / `variety` / `pinned` / `rain` / `child` / `effort` / `transit` / `lunch` / `afternoon` / `morning` / `accessibility` / `duration` |
| `fits` | {key, label}[] | 合っている条件の印（関心タグ・条件のコードと表示言語のラベル）。詳細で表示 |

同行者・体力・交通・段差の副句は、プランの中で最初に当てはまるカードにだけ出す（全カードで繰り返さない）。
`plan_state.interests[tag].evidence: string | null`（既定 null、40 字まで）に、関心を聞き取った発話の語句を残す（チップは残さない）。
理由に引くのは `status="confirmed"` の関心だけ。推定の関心・同行者は「〜のようなので」。理由は判定の材料から決定的に作り、LLM には書かせない。

`plan_day` の引数に `date_text`（日付の語句。例「今度の土曜」、英語 "tomorrow"）・`start_text`・`end_text`（出発・終了の語句。例「午後から」、英語 "from 2 pm"）がある。どれも発話のままの語句で、コードが解く（英語の語句も読む）。
表示中のプランがあり発話が別の日のプランを求める（「別の日のプランも作って」）と、プランは変えずに
`suggest_new_conversation: true` の `plan` を出す（snapshot は増やさない）。ただの日付の変更（「やっぱり明日にする」）は組み直す。
表示中のプランへの質問のターン（何も変わらない `plan_day`）は `plan` を出さない。

#### `answer_replace` の契約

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
  `plan_updated`（上記）、`place_name`（出典に無いローマ字の地名を削った）、`internal_id`（内部 ID を置き換えた）、
  `number`（根拠の無い数字と単位の文を削った。既定では出ない）、`citation`（このターンの検索結果に無い編・見出しの出典を削った）、`region`（問いの場所と別の県の連絡先・組織を削った）、`volcano`（噴火警戒レベルの誤りを直した）、
  `absence_recheck`（「確認できませんでした」の裏取りで直した）、`phone_owner`（電話番号に付けた組織名の取り違えを直した）、`name_form`（市町村名・部署名の字の誤りを直した）、
  `caveat`（安全上の注意を末尾に足した）、`language_cleanup`（言い回しの掃除をした）。未知の値は無視する
- 置き換えは決まった直し方を優先する。言い切りは必ず言い換え、文は落とさない（ツール結果にある「通年営業」は
  「「通年営業」と記載されています」）。文を落とすのは根拠の無い記述（電話番号・人数・施設名・時期・対象外の推測）だけ。
  それで本文が空になったときだけ LLM の短い書き直し（1回・温度0）を挟み、照合を通り、かつ元の本文の根拠のある
  数字・名前を残しているときだけ採る。待ち時間は決まった直し方で数ミリ秒、書き直しを挟むと数秒。
  その間に `done` は来ないので、クライアントは `done` までを1ターンとして扱う
- `answer_replace` を知らないクライアントは無視してよい（流した本文がそのまま残るだけ）

### 2.3 途中切断

クライアント切断を検知したら LangGraph の実行をキャンセル（asyncio cancellation）。vLLM への生成要求も中断する。

### 2.4 POST /plan

```
リクエスト: { "conversation_id": 12, "action": {"kind": "chip", "chip_id": "easier"} | null, "answer"?: "…"（160字まで）, "here"?: {"lat": …, "lon": …} }
応答（JSON）: { "plan": { ...PlanPayload... }, "snapshot_id": 35, "conversation_id": 12,
              "request_message": "…" | null, "question_message": "…" | null, "reply_message": "…" | null,
              "reply_highlights": [ {"start": 0, "end": 4, "kind": "plan", "text": "…"} ],
              "trace": [ {"key": "…", …} ], "thought": "…" | null, "elapsed_ms": 820 | null }
応答（SSE）: リクエストの `Accept` が `text/event-stream` のとき。`queue`（生成枠の順番待ち。待ち終わりは `position: null`）、
            続いて `result`（上の JSON と同じ中身）か `error`
```

`action.kind`: `edit`（`value`。自由記述の直し）/ `skip_question`（`key`。問いを飛ばす）/ `chip` / `remove`（`activity_id`, `reason`）/ `pin`・`unpin`（`slot`）/ `set_condition`（`key`, `value`。`start_time`・`end_time` は `"HH:MM"`・分・`"sunset"`）/ `set_conditions`（複数条件。§2.7）/ `recompute` / `restore`（`activity_id`。外した体験を候補に戻す）/ `undo`（会話の1つ前の snapshot から組み直す。最初の snapshot では 422）。
ログイン必須（未ログインは 401）。状態はクライアントから受けず、サーバが会話の最新 snapshot と嗜好から合成し（§2.1 と同じ）、
操作を適用して組み直す。成功すると新しい snapshot（trigger `plan`）・嗜好・会話の1行
（role=user、`meta.kind == "plan_note"`、「（プランを更新しました：…）」）を保存する。
他人の会話・存在しない `conversation_id` は 404。不正な操作は 422（何も保存しない）。
組み直しに LLM は使わない（問いの文を書くときだけ LLM の枠を取る）。フロントの nginx は `/auth/`・`/chat`・`/stt`・`/plan`・`/admin/`・`/conversations`・`/plans/saved`・`/areas/boundaries`・`/route`・`/route/`・`/events`・`/model`・`/health` を backend へ中継する（`/knowledge/section` は中継しない）。

### 2.5 プランの登録・マイプラン

```
POST   /plans/saved       { "conversation_id": 12, "snapshot_id": 35 } → 201 { "id": 7 } ／ 登録済みなら 200 { "id": 7, "duplicate": true }
GET    /plans/saved       → [ { "id": 7, "title": "10月18日（日） 象潟・中島台", "saved_at": "...", "date": "2026-10-18",
                               "area": {"id": "...", "name": "..."} | null, "slots_summary": ["午後 元滝伏流水 散策、…"] } ]
GET    /plans/saved/{id}  → { "id", "title", "saved_at", "conversation_id", "snapshot_id", "payload": { ...PlanPayload... } }
DELETE /plans/saved/{id}  → 204
```

- ログイン必須。本人のものだけ（他人・無い id は 404）。snapshot が本人の会話のものでなければ 404、登録できない payload
  （`status` が `ok` でない等）は 422
- 二重登録は内容のハッシュ（日付・枠の体験 ID の並び・開始〜終了）で判定する。削除したものは再登録できる
- `title` と `slots_summary` の枠の見出しは利用者の言語（`title` は登録時に決まる）
- 詳細の `payload` は登録時の snapshot のまま（再計算しない）。`conversation_id`・`snapshot_id` は詳細から `POST /route` を呼ぶため

### 2.6 ルート検索

```
POST /route  { "conversation_id": 12, "snapshot_id": 35,
               "profile": "driving" | "foot",                       // 省略時 driving
               "trigger": "auto" | "user",                          // 省略時 user
               "origin": {"lat": 39.21, "lon": 139.90} | null,     // 省略時は道順を体験どうしだけ
               "origin_mode": "here" | "tap" | "station" | "search" | "chat" | "question" | null,   // events に残すだけ
               "origin_ref": "ORG-0001" | null,                     // station のときの候補の id（64字まで）
               "destination": {"lat": ..., "lon": ...} | null,      // 到着地（origin と同じ扱い。省略可）
               "destination_mode": （origin_mode と同じ値）| null, "destination_ref": "…" | null }  // 64字まで
→ { "legs": [ { "from_no": 0, "to_no": 1, "geometry": {GeoJSON LineString}, "distance_m": 9800, "duration_s": 1020, "profile": "driving" }, ... ],
    "origin": {"lat": ..., "lon": ...} | null,
    "warnings": ["walk_long"] | [],
    "error": "…" | null,
    "error_code": "origin_far" | "stop_far" | "partial" | "failed" | "disabled" | "unroutable" | null }
GET  /route/origins → [ { "id": "ORG-0001", "label": "道の駅象潟「ねむの丘」", "lat": ..., "lon": ..., "kind": "michinoeki", "aliases": [...], "name_en": "..." }, ... ]
```

- ログイン必須。点は本人の会話の snapshot のプランからだけ取る（任意の点は受けない）。会話が他人のもの・snapshot がその
  会話のものでなければ 404。座標の範囲外・NaN は 422
- OSRM が取れなくても 200。取れなかった区間は `legs` に入れず、`error`（利用者の言語の1行）と `error_code` に書く。
  `origin_far`：出発点が道路から 1,000 m より遠い（区間をすべて出さない）、`stop_far`：体験の地点が道路から 300 m より遠い
  （その区間だけ出さない）、`partial`：一部の区間が取れなかった、`failed`：1区間も取れなかった、`disabled`：`OSRM_ENABLED=false`、
  `unroutable`：道でつながらない・このプランは道順を出せない。画面は `error_code` を辞書で引き、知らない code はサーバの文を出す
- `profile` は車 `driving`／徒歩 `foot`（既定 `driving`）。`RouteLeg.profile` にも同じ手段を返す。
  徒歩は `OSRM_FOOT_BASE_URL`（既定 `http://localhost:5001`）、車は `OSRM_BASE_URL` に問い合わせる。
- `trigger` は自動表示 `auto`／利用者の操作 `user`（既定 `user`）。events に `profile` と `trigger` を記録する。
  同じ会話・snapshot・profile で origin なしの `auto` は2回目以降の記録を省く。`user` と出発点つきは毎回記録する。
- 徒歩の区間の直線距離が 8,000 m を超え、その区間の線を返したときに `warnings: ["walk_long"]`。区間の線は通常どおり返す。車・閾値以下・その区間が取れなかったとき（徒歩の OSRM が落ちているなど）は `[]`（誤りの行と2行にしない）。
  `route.walk_long` の文は ja「徒歩では遠い区間があります（車の利用を想定した行程です）」／
  en "Some legs are long on foot; this plan assumes a car."。
- 100 m 未満の2点は同じ場所として区間を作らない。移動時間は表示だけで、プランの計算には使わない
- 呼び出しは区間ごとに並行、各 `OSRM_TIMEOUT_S`（既定 5 秒）

### 2.7 複数条件の更新（POST /plan）

`POST /plan` は `action.kind: "set_conditions"` も受け付ける。
例：`{"conversation_id": 1, "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 4}, {"key": "youngest", "value": "preschool"}]}}`。
`items` は必須で1〜8件。各項目は `key`（文字列40字以内）と `value`（文字列200字以内・整数・真偽値。`key` が `areas` のときだけ文字列の配列）。
順に条件を適用して1回だけ組み直し、snapshot・events・会話の更新行を各1件保存する。
`change_note` は各変更の文を「・」でつなぐ。途中の項目が不正なら400で全体を取り消し、状態や保存内容は変わらない。
配列の件数や型などの形式違反は422。既存の `set_condition` の要求・応答とエラーの扱いは維持する。

関心の `key: "interest", value: "<tag>:neutral"` は、その関心の平均を0、statusをconfirmedに戻す。
観測数とavoidは維持する（避けるの解除はしない）。`value: "<tag>"` は従来どおり関心を加算する。
これは `set_condition` と `set_conditions` の両方で使える。中立化の変更文は
日本語「◯◯の関心を元に戻しました」、英語「Reset the interest in …」。

### 2.8 相談・登録プランの題とメニュー

ログイン必須。他人の id、存在しない id、削除済みの相談は 404。

| API | 本文 | 成功 |
| --- | --- | --- |
| `PATCH /conversations/{id}` | `{title?: string, pinned?: boolean, restore?: boolean}` | 204 |
| `DELETE /conversations/{id}` | なし | 204 |
| `PATCH /plans/saved/{id}` | `{title?: string, restore?: boolean}`。backend には別名 `PATCH /saved-plans/{id}` もある（nginx は中継しない） | 204 |
| `DELETE /plans/saved/{id}` | なし（既存の登録取り消し） | 204 |

手動の題は空白だけ不可、最大40字（422）。前後の空白を除いて保存する。手動の会話名は以後の自動生成で上書きしない。`GET /conversations` は `pinned: boolean` を返し、ピン留め、更新日時、id の降順。発話のない相談と論理削除した相談を除く。`GET /conversations/latest`、詳細、続きの発話も削除済みを対象外にする。

削除では `conversations.deleted_at` だけを更新し、発話・snapshot・events・登録プランは残す。`conversation_renamed`／`conversation_deleted` イベントの data は `{}`（題の本文を記録しない）。実験 CSV の turns・plans に `deleted` 真偽値を出し、削除前の研究記録も含める。

相談の題は仮の発話先頭から、最初の回答の保存・送信後、最初の成立済みプラン後の最大2段階で自動更新する。ja 最大20字、en 最大40字。登録プランは日付とテーマ（なければ主な体験名）を題にし、一覧もこの title を表示する。

## 3. 検索と LLM の接続

- 検索の実体（`catalog/knowledge_store.py`）は backend と同じプロセスで動く。`usecases` のツールが直接呼ぶ
- LLM 接続は `VLLM_BASE_URL`（OpenAI互換）。モデル名は `VLLM_MODEL`。追加の接続先は `VLLM_EXTRA_BASE_URLS`（カンマ区切り）

## 4. 設定（core/settings.py、環境変数）

| 変数 | 既定 | 意味 |
|---|---|---|
| `VLLM_BASE_URL` | `http://localhost:8000/v1` | vLLM OpenAI互換API |
| `VLLM_MODEL` | `cyankiwi/Qwen3.8-27B-AWQ-INT4` | 回答に使うモデル（[llm.md](llm.md)） |
| `EMBED_DEVICE` | `cpu` | ruri/bge の実行デバイス |
| `RERANK_ENABLED` | `false` | 再ランクの on/off |
| `NO_HIT_THRESHOLD` | `0.85` | 検索が「一致なし」とする密スコアの閾値 |
| `TOP_K_DEFAULT` / `TOP_K_RETRY` | `5` / `3` | 検索が返す件数（同一ターンの2回目以降は後者） |
| `LOOP_MAX_TOOL_CALLS` | `6` | 1ターンのツール呼び出しの上限 |
| `TURN_CONTEXT_BUDGET_CHARS` | `9500` | 1ターンのツール結果の累積上限（字）。`CONTEXT_CHAR_BUDGET` を設定するとそちらが優先される |
| `KNOWLEDGE_DIR` / `CACHE_DIR` | リポジトリ相対 | |
| `KNOWLEDGE_DATA_DIR` | `chokai_knowledge/data` | 計画エンジンのデータ（コンテナでは `/knowledge/data`） |
| `ANSWER_CHECK_ENABLED` | `true` | 通常のターンの照合と `answer_replace` |
| `ANSWER_REWRITE_MAX_TOKENS` / `ANSWER_REWRITE_TIMEOUT_S` | `700` / `30` | 照合に落ちた本文の LLM 書き直し（1回・温度0） |
| `ALLOW_SEARCH_AFTER_PLAN` | `true` | プランと一緒に聞かれた事実のため、`plan_day` のあとに検索（search・grep）を `POST_PLAN_SEARCH_MAX = 2` 回まで許す |
| `SEARCH_PROMOTE_POOL` | `10` | 上位 k 件にクエリの語のそろう行が無いとき、この件数までから1件繰り上げる（0で無効） |
| `MAX_REQUEST_CHARS` | `2000` | `message` の文字数上限（2,000字）。超過は413 |
| `CHAT_MAX_CONCURRENT` | 未設定（健全な vLLM 1 台につき 4） | 単一プロセスの `/chat` 同時生成枠（1以上）。満杯なら順番待ちにし、待ちの期限（180 秒）を超えると 503 `chat_capacity`（SSE では `error`） |
| `DATABASE_URL` | `postgresql+asyncpg://chokai:chokai@localhost:5433/chokai` | 保存先の PostgreSQL（compose 内の backend は `postgres:5432` に向ける） |
| `DB_ECHO` | `false` | SQL をログに出す（開発用） |
| `COOKIE_SECURE` | `false` | セッション Cookie の `Secure` 属性（§1.1）。HTTPS で公開するときに `true`（[deploy/README.md](../deploy/README.md)） |
| `OSRM_BASE_URL` | `http://localhost:5000` | ルート検索の OSRM（compose 内の backend は `http://osrm:5000`） |
| `OSRM_TIMEOUT_S` | `5` | OSRM への1回の問い合わせのタイムアウト（秒） |
| `OSRM_ENABLED` | `true` | `false` で問い合わせず `error_code: "disabled"` を返す（OSRM を立てない開発・評価用） |
| `JMA_ENABLED` / `JMA_TIMEOUT_S` | `true` / `5` | 気象庁の予報の取得（`false` で天気「不明」として計画する） |

### 4.1 SSE とクライアントの補足

1. **履歴上限**: 履歴はサーバが会話から読み、直近20往復・合計6,000字に切る。クライアントは履歴を送らない。1発話（`message`）は2,000字まで（超過は413）。連続 user の結合も最新2,000字まで（§2.1）
2. **`tool_start`/`tool_end` の `id`**: LangGraph `astream_events` の `run_id` をそのまま使う（一意性・start/end の対応付けに十分）
3. **`tool_end` のフィールド確定**: `{id, tool, hit_count, no_hit, top_score, docs（ヒットdocの重複排除リスト）, total_matches（grepのみ）, expanded_from（grepのみ）, elapsed_ms}`
4. **`done.citations`**: そのターンでツールが返し、かつ応答本文が出典表記（編名）で言及した doc だけを送る。実装は「ツール結果の doc 集合 ∩ 本文中の編名マッチ」の機械抽出
5. **SSEヘッダ**: `Cache-Control: no-cache` / `X-Accel-Buffering: no` / `Connection: keep-alive` を必須とする

## 5. エラー方針

- vLLM 不達: SSE を開いてから `error`（recoverable: false）。ヘルスは 503
- ツール内部例外: そのツール呼び出しを失敗としてLLMに返し（「検索が一時的に失敗した」）、ループは継続。同一ツールが2連続で例外なら `error` で打ち切り
- `/chat` の SSE の途中で想定外の例外が出たら、`error`（`generic`・recoverable: true）を 1 つ流して閉じる（ログに残す）。保存済みの発話・plan の snapshot はそのまま、答えは保存しない。取消・切断は error を流さない
- 入力バリデーション: SSE 開始前に 422
- 未ログイン（Cookie `session` が無い・無効・期限切れ）: 401。`/chat` は SSE 開始前に返す
- 他人の会話・存在しない会話: 404（`/chat` は SSE 開始前）
- 保存先（PostgreSQL）の停止: 503（JSON、`detail` に「保存先に接続できません…」）。ログイン中の利用者を引くとき
  （ログインが必要なすべてのエンドポイント）と、`/chat` が会話を用意するとき（SSE 開始前）に返す。
  SSE を開いたあとの保存の失敗は `error`（recoverable: true）
- 操作の記録（`events`）の書き込みに失敗しても、ターン・`/plan` は失敗にしない（警告のログだけ）

### 5.1 エラー応答の形と code 一覧

HTTP のエラーはすべて `{"detail": <文面>, "code": <code>}` で返し、同じ値を `X-Error-Code` ヘッダーにも載せる。
`detail` は今までの文面・形のまま（多くは文字列。ログイン失敗は `{code, message}`、`/chat` の取消は `{code: "cancelled"}`、
422 は FastAPI の検証エラーの配列）。画面は文も `code` から辞書（`chat.err.<code>`）で引く（英語は常に辞書の文、日本語はサーバの `detail` を優先し、辞書に無い `code` のときも `detail` が最後の手段）。画面は `code` を優先して読み、`code` が無い古い API では今までの判定（ステータス・
ヘッダー・文面）に落ちる。例外とステータスの対応は `backend/app/routers/_errors.py` の表 1 か所（例外 → `Problem`。
ログイン失敗・役割の変更・音声入力のように例外の code・key から引くものは、例外側の `Literal` の全値が表にあることを
起動時に確かめる）。OpenAPI には、各ルートが**実際に返しうるステータスだけ**を `responses=errors(401, 404)` の形で宣言し
（認証が要るルーターは router 全体で 401・503）、本文は `ErrorResponse`（`detail`・`code`）。422 は検証エラーの配列と
`code: "validation_error"` の `ValidationErrorResponse`（文字列の detail も返すルートだけ `ErrorResponse`）に差し替えてあり、
宣言と実際の応答は `backend/tests/api/test_error_openapi.py` が全操作で突き合わせる。`/health`（503 は別の本文）と
`/areas/boundaries` はエラーを宣言しない。`code` の定義は `backend/app/schemas/errors.py` の `ErrorCode`。
SSE の `error` イベントに載せる code はその部分集合 `SseErrorCode`（`generic`・`llm_unreachable`・`llm_timeout`・
`chat_busy`・`chat_capacity`・`model_switching`・`invalid_action`・`conversation_not_found`）だけで、表にあってもこれに
無い例外は SSE では `generic` にする。フロントの `ErrorCode`（`frontend/src/app/lib/api.ts`）は `ErrorCode` と同じ一覧で、
一致をテストで固定している。

| code | ステータス | 意味・出どころ |
|---|---|---|
| `unauthenticated` | 401 | Cookie `session` が無い・無効・期限切れ |
| `admin_required` | 403 | 管理者だけの API |
| `password_required` | 401 | 管理者の呼び名でパスワード無しのログイン（`detail` は `{code, message}`） |
| `password_wrong` | 401 | パスワードが違う（同上） |
| `too_many_attempts` | 429 | ログインの失敗が多い（同上） |
| `name_taken` | 409 | 登録の呼び名が使用済み |
| `name_not_found` | 404 | ログインの呼び名が未登録 |
| `validation_error` | 422 | 入力の形式違反（`detail` は検証エラーの配列） |
| `invalid_action` | 400・422 | `/plan` の操作が不正（`set_conditions` は 400、ほかは 422） |
| `too_long` | 413 | `/chat` の発話が上限超え |
| `not_savable` | 422 | プランの登録で、`status` が ok でない |
| `unsupported_media_type` | 415 | `/stt` の音声形式 |
| `empty_body` | 400 | `/stt` の本文が空 |
| `invalid_content_length` | 400 | `/stt` の Content-Length が不正 |
| `stt_too_many` | 429 | 音声入力の回数・同時実行の上限 |
| `stt_unavailable` | 503 | 音声入力の中継先が使えない |
| `stt_failed` | 422 | 聞き取れなかった |
| `stt_too_long` | 413 | 音声が長すぎる（中継先の判定） |
| `stt_too_large` | 413 | 音声のサイズが上限超え |
| `not_found` | 404 | 存在しないパス |
| `conversation_not_found` | 404 | 会話が無い・他人の会話 |
| `snapshot_not_found` | 404 | プラン（snapshot）が無い。`/route` は会話が無いときもこの code |
| `saved_plan_not_found` | 404 | 登録したプランが無い |
| `source_not_found` | 404 | `/knowledge/section` の出典が無い |
| `user_not_found` | 404 | 管理者の役割変更で、利用者が無い |
| `last_admin` | 409 | 最後の管理者は外せない |
| `duplicate_saved_plan` | 409 | 復元しようとした登録と同じ内容が登録済み |
| `profile_conflict` | 409 | モデルの切り替え中に別の切り替えを求めた |
| `cancelled` | 409 | `/chat` の発話が準備の前に取り消された（`detail` は `{code: "cancelled"}`） |
| `turn_already_sent` | 409 | `/chat` の `client_turn_id` の発話がもう保存されている（二重送信）。発話の保存もモデルの呼び出しもしない。同時に 2 本届いた場合も、索引（`uq_messages_client_turn`）の違反を同じ code にする。`detail` は `同じ発話はもう送ってあります`。画面はエラーも再送も出さず、会話を読み直して保存済みの履歴を表示し直す。判定は `meta.turn_scope` を書いた発話だけが対象（それ以前の行は対象外） |
| `chat_busy` | 409 | 同じ利用者の生成・待機が進行中（`detail` も `chat_busy`）。`/plan` は、同じ利用者の `/chat` が生成中のときも返す |
| `chat_capacity` | 503 | 生成枠の待機期限を超えた（`detail` も `chat_capacity`。SSE では recoverable）。nginx の回数制限（`limit_req`）に当たったときも、同じ `{detail, code}` の JSON を **429** で返す（`deploy/nginx/chokai-agent-*.conf` の `@rate_limited`。backend 自身の 429 は素通し） |
| `model_switching` | 503 | モデル切り替え中 |
| `db_unavailable` | 503 | 保存先（PostgreSQL）に接続できない・切れた・時間切れ（制約違反・データの誤りは 503 にせず 500 `internal_error`） |
| `llm_unreachable` | SSE のみ | vLLM に届かない |
| `llm_timeout` | SSE のみ | vLLM の時間切れ |
| `method_not_allowed` | 405 | 許していないメソッド |
| `http_error` | 各種 | 上のどれにも当たらない HTTP エラー |
| `internal_error` | 500 | 想定外の例外（`detail` は `Internal Server Error`） |
| `generic` | SSE のみ | そのほか |
