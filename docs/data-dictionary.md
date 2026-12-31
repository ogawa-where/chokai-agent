# データ辞書

研究で保存記録を読み直すための辞書です。コードが保存しうる形を記載しています。古い記録には現在のキーがない場合があります。JSONBはDB側でキーを制約していません。省略とJSONのnullとSQLのNULLは区別してください。

## 表と列

根拠は `backend/app/crud/models.py`、`backend/alembic/versions/` の 0001〜0006、読み書きは `backend/app/crud/repos_pg.py` です。時刻型はすべて時刻帯付きの `timestamptz` です。IDの連番は時刻や実験の順序そのものではありません。

### users

| 列 | 型 | NULL | 意味 |
|---|---|---|---|
| `id` | bigserial | 不可 | 利用者の識別子（主キー） |
| `login_id` | varchar(64) | 不可 | 入力した呼び名の照合用 ID（一意） |
| `display_name` | text | 不可 | 表示する呼び名 |
| `role` | varchar(16) | 不可 | 権限（member / admin） |
| `lang` | varchar(8) | 不可 | 表示言語（ja / en） |
| `created_at` | timestamptz | 不可 | 登録日時 |

### sessions

| 列 | 型 | NULL | 意味 |
|---|---|---|---|
| `is_admin` | boolean | 不可 | 管理者として認証済みか |
| `token` | varchar(128) | 不可 | セッションのトークン（主キー） |
| `user_id` | bigint | 不可 | 利用者（users.id） |
| `created_at` | timestamptz | 不可 | 発行日時 |
| `expires_at` | timestamptz | 不可 | 有効期限 |
| `revoked_at` | timestamptz | 可 | 失効日時 |

### preferences

| 列 | 型 | NULL | 意味 |
|---|---|---|---|
| `user_id` | bigint | 不可 | 利用者（users.id、主キー。1人1行） |
| `state` | jsonb | 不可 | 会話をまたいで持つ嗜好（後述） |
| `updated_at` | timestamptz | 不可 | 最終更新日時 |

### conversations

| 列 | 型 | NULL | 意味 |
|---|---|---|---|
| `id` | bigserial | 不可 | 会話の識別子（主キー） |
| `user_id` | bigint | 不可 | 所有者（users.id） |
| `started_at` | timestamptz | 不可 | 開始日時 |
| `last_at` | timestamptz | 不可 | 最終更新日時 |
| `title` | text | 不可 | 一覧の題名 |
| `pinned` | boolean | 不可 | 一覧で固定するか |
| `title_source` | varchar(16) | 不可 | 題名の由来（temporary / answer / plan / manual） |
| `deleted_at` | timestamptz | 可 | 論理削除日時 |

### messages

| 列 | 型 | NULL | 意味 |
|---|---|---|---|
| `id` | bigserial | 不可 | 発話の識別子（主キー） |
| `conversation_id` | bigint | 不可 | 所属する会話（conversations.id） |
| `role` | varchar(16) | 不可 | 話者（user / assistant） |
| `content` | text | 不可 | 発話本文 |
| `created_at` | timestamptz | 不可 | 記録日時 |
| `meta` | jsonb | 不可 | 発話に添える情報（後述） |

### plan_snapshots

| 列 | 型 | NULL | 意味 |
|---|---|---|---|
| `id` | bigserial | 不可 | 履歴の識別子（主キー） |
| `conversation_id` | bigint | 不可 | 所属する会話（conversations.id） |
| `seq` | integer | 不可 | 会話内の履歴番号 |
| `proposal_no` | integer | 不可 | 提案番号（既定1） |
| `created_at` | timestamptz | 不可 | 記録日時 |
| `payload` | jsonb | 不可 | 提示したプラン全体 |
| `state` | jsonb | 不可 | 会話側の計画状態 |
| `action` | jsonb | 可 | プランを作った操作（SQL NULL可） |
| `trigger` | varchar(16) | 不可 | 保存の契機（chat / plan / undo） |
| `undo_of` | bigint | 可 | 取り消した履歴（plan_snapshots.id） |

### saved_plans

| 列 | 型 | NULL | 意味 |
|---|---|---|---|
| `id` | bigserial | 不可 | 登録の識別子（主キー） |
| `user_id` | bigint | 不可 | 所有者（users.id） |
| `conversation_id` | bigint | 不可 | 元の会話（conversations.id） |
| `snapshot_id` | bigint | 不可 | 元の履歴（plan_snapshots.id） |
| `saved_at` | timestamptz | 不可 | 登録日時 |
| `title` | text | 不可 | 登録の題名 |
| `deleted_at` | timestamptz | 可 | 論理削除日時 |
| `content_hash` | varchar(128) | 不可 | プラン内容のハッシュ（重複防止） |

### events

| 列 | 型 | NULL | 意味 |
|---|---|---|---|
| `id` | bigserial | 不可 | 記録の識別子（主キー） |
| `user_id` | bigint | 不可 | 行為者（users.id） |
| `conversation_id` | bigint | 可 | 関連する会話（conversations.id）。全体操作ではNULL |
| `kind` | varchar(64) | 不可 | 記録の種類（後述） |
| `data` | jsonb | 不可 | 種類に応じた情報（後述） |
| `created_at` | timestamptz | 不可 | 記録日時 |

### app_settings

| 列 | 型 | NULL | 意味 |
|---|---|---|---|
| `key` | varchar(64) | 不可 | 設定名（主キー） |
| `value` | jsonb | 不可 | 設定内容（後述） |
| `updated_at` | timestamptz | 不可 | 最終更新日時 |

6表の id だけが連番です。sessions.token、preferences.user_id、app_settings.key は別の形の主キーです。外部キーは11本・7表にあり、ON DELETEの指定はありません。
取りうる値が決まっている列には CHECK 制約があります（移行 0005 で、既存行を検査しながら足します）。追加前に実データで違反する行が 0 件であることを確かめています。`events.kind` は種類が増えるため制約を付けていません。

| 制約名 | 表 | 条件 |
|---|---|---|
| `ck_users_role_valid` | users | `role IN ('admin', 'member')` |
| `ck_messages_role_valid` | messages | `role IN ('user', 'assistant')` |
| `ck_conversations_title_source_valid` | conversations | `title_source IN ('temporary', 'answer', 'plan', 'manual')` |
| `ck_plan_snapshots_trigger_valid` | plan_snapshots | `trigger IN ('chat', 'plan', 'undo')` |
| `ck_plan_snapshots_proposal_no_positive` | plan_snapshots | `proposal_no >= 1` |

制約・索引の名前は `naming_convention`（`models.py`）で決まります。主キーは `<表>_pkey`、外部キーは `<表>_<列>_fkey`（どちらも PostgreSQL の自動名と同じ）、索引は `ix_<表>_<列>`、一意制約は `uq_<表>_<列>`、CHECK は `ck_<表>_<名前>` です。`uq_plan_snapshots_conversation_seq` のように明示の名前を持つものは、その名前のままです。

会話内の seq は `(conversation_id, seq)` で一意です。保存プランは `deleted_at IS NULL` の行だけ `(user_id, content_hash)` が一意です。会話・保存プランの削除は論理削除ですが、取り消し経路では messages の物理削除もあります。完全な追記専用ログとは解釈しないでください。

索引は、主キーに付く索引（PostgreSQL が自動で作る）のほかに次があります。PostgreSQL は外部キーの列に索引を自動では作りません。`ix_sessions_user_id`、`ix_conversations_user_id`、`ix_messages_conversation_id`、`ix_events_user_id`、`uq_plan_snapshots_conversation_seq`（`conversation_id` 先頭なのでその外部キーの検索も兼ねる）、`uq_saved_plans_user_hash_active`（部分一意。`user_id` 先頭）、移行 0006 の `uq_messages_client_turn`（利用者の発話のうち `meta.turn_scope` と `meta.client_turn_id` が両方ある行だけの部分一意。再送の二重保存を止める）と `ix_messages_client_turn`（`meta->>'client_turn_id'` の検索用）。`turn_scope`（利用者の id）は `client_turn_id` つきの発話を保存するとき `usecases/records/turn_prep.py` が書きます。それ以前の行と `client_turn_id` を送らない発話は書かないので、一意索引の対象外です。
外部キーの列のうち索引が無いのは `events.conversation_id`、`plan_snapshots.undo_of`、`saved_plans.conversation_id`、`saved_plans.snapshot_id` です。どれも、その列で検索する問い合わせがなく（親行の物理削除もしない）、行数が少ないので、索引は足しません。

### messages の物理削除と取り消しの記録

物理削除されるのは、`cancel_turn`（画面の取り消し）と `cancel_client_turn`（取り消しが先に届いた場合の後始末、および `prepare_turn` の先取り取消）が、`drop_unanswered_turn` を通して消す「会話の最後の、答えの付いていない利用者の発話」1 件だけです（`delete_unanswered_user_message`。plan_note は対象外）。論理削除にしなかった理由は次のとおりです。
- 消える行は、利用者が自分で取り下げた発話で、答え（assistant の発話）・プランの履歴・events が付く前のものです。研究で読む嗜好・プラン・操作の記録（plan_snapshots、events）は変わりません。残らないのは「入力して取り下げた」という事実だけです。
- 論理化すると、messages を読む全クエリが取り下げ済みを除く必要があります（`list_messages` の呼び出し 9 か所（書き出しを含む）、`list_conversation_items` と `list_admin_users` の「発話のある会話」の判定、`find_message_by_client_turn_id`、「最後の 1 件」の判定、書き出し）。1 か所の書き忘れで、取り下げた発話が LLM の履歴や書き出しに混ざります。`uq_messages_client_turn` も `deleted_at IS NULL` を条件に足さないと、同じ client_turn_id の再送が拒否されます。
- 取り下げの事実は、内容を持たない events の 1 行 `turn_cancelled` として残します。`usecases/records/conversations.py` の `drop_unanswered_turn` が、発話の削除と同じトランザクションで書きます（片方だけ残りません。`cancel_turn`・`cancel_client_turn`・`prepare_turn` の先取り取消の 3 経路が共通で通ります）。`data` は `client_turn_id`（送っていなければ null）と `deleted`（実際に消せたか）だけで、発話の本文・表示名・位置情報は入れません。`events.kind` に CHECK 制約や列挙は無いので移行は要りません。消せなかった取り消し（すでに答えが付いた・もう無い）も `deleted: false` で 1 行残るので、同じ発話で `deleted: true` と `false` が並ぶことがあります（取り消しが先に届いて `cancel_client_turn` が消したあと、`prepare_turn` が確認する場合など）。書き出し（`experiment_export.py`）は kind を決め打ちしないので、`events.csv` の `kind` 列にそのまま出て、`detail` に `{"client_turn_id": …, "deleted": …}` が入ります（参加者表の `ev_*` 列には含めません）。発話の内容まで残すなら、`messages.deleted_at`（NULL 可・既定値なし）を足し、上の全クエリに条件を足して、テストで固定します。

### 保存の単位（トランザクション）

`Repos.transaction()` の中の書き込みは 1 つにまとめて確定され、例外で終われば全部取り消されます。現在これを使うのは次の 6 か所です。
- プランの保存（`usecases/records/snapshot_store.py` の `save_snapshot`：履歴の読み・proposal_no の決定・snapshot・嗜好）。先頭で `lock_conversation`（会話の行の `SELECT ... FOR UPDATE`）を取り、同じ会話への同時の保存が同じ履歴を読んで同じ `proposal_no` を取らないよう順番に通します。
- `/plan`（`usecases/records/plan_action.py` の `apply_plan_action`）：snapshot・嗜好・会話の行（plan_note・返信・保留中の問い）・touch・その間の events を 1 つにします。LLM・天気を待つ組み立ては先に済ませ、トランザクションの中は DB と純粋な計算だけです。`save_snapshot` はその中で入れ子（savepoint）になります。
- マイプラン登録（`usecases/records/saved_plans.py` の `save`：登録と嗜好）と、復元＋題の変更（`rename`）。
- 会話の復元＋題・ピンの変更（`usecases/records/conversations.py` の `update_conversation`）。
- 登録（`usecases/accounts/accounts.py` の `register`：利用者・管理者の役割・セッション。セッションが作れなければ利用者も残りません）。

events の記録は「失敗しても止めない」書き込みなので、`/chat` の `save_snapshot` ではトランザクションの外に置いています（記録が書けなくても、履歴と嗜好は確定します）。`/plan` では入れ子の savepoint の中で同じ関数を使うため、events も `/plan` 全体が失敗したときは一緒に取り消されます（events 単体の失敗では止めません）。

使っていない書き込みの組と、その理由です。
- `prepare_turn` の「会話の作成・確認の問い・user 発話の保存」：同じ `client_turn_id` の同時の 2 本目が `TurnAlreadySent` になったとき、2 本目の作った会話や問いを残さないために 1 つにまとめます。取消の確認と touch はこの外（発話の確定後）です。
- `prepare_turn` の「user 発話の保存＋会話の touch」：取消の確認（`cancellation_requested`）を発話の保存の後・touch の前に置き、取消が先に届いた場合は発話を消して touch しません。発話の保存を取消の確認より後（トランザクションの終わり）に回すと、`cancel_client_turn` が発話を見つけられず取消を取りこぼす順序ができます。touch だけ失敗した場合の「答えの付かない発話が 1 件残る」は、LLM の失敗でも起きる通常の状態です。
- `/chat` の SSE（`routers/chat.py` の `_sse_stream`）：snapshot は `plan` イベントの時点で確定します（画面へ snapshot_id を渡すため）。ストリームの最後の保存（答え 1 件）は 1 回の書き込みで、まとめる相手がありません。切断・キャンセル時の保存は `tests/api/test_sse_save_units.py` と `tests/api/test_conversations.py` で固定しています。
- `login`・`set_onboarding_interests`・`saved_plans.delete` など：本体の書き込みが 1 件で、あとは失敗しても止めない events だけです。

それ以外の書き込みは 1 メソッド 1 トランザクションです。

created_at・started_at・last_at・updated_at・saved_at の既定値は now()、meta と data は空オブジェクト、role は member、lang は ja、is_admin と pinned は false、title_source は temporary、proposal_no は1です。その他の値は呼び出し側が渡します。updated_at と last_at はリポジトリの更新処理で進めます。

## messages.meta

根拠は `backend/app/routers/chat.py` の中断処理、`backend/app/usecases/records/turn_record.py`、`backend/app/usecases/records/turn_prep.py` の発話保存、`backend/app/usecases/backends/llm_profile.py`、`backend/app/schemas/chat.py` の DoneEvent です。キーは発話経路によって異なり、全行にあるわけではありません。

| キー | 型・意味 |
|---|---|
| client_turn_id | 文字列。利用者の送信を識別します |
| kind | 操作メモ plan_note、問い plan_question、操作への返答 plan_reply。読み出しは旧来の plan も扱います |
| answer | 文字列。操作メモに添える選択した答えです |
| plan | 真偽値。今回のターンでsnapshotを保存したかです |
| plan_payload | オブジェクト。PlanPayload全体です。操作メモ（plan_note）の行にも付くことがあります |
| request | 真偽値。true のとき、操作の依頼として保存した利用者の行です（plan_note と一緒に付きます） |
| snapshot_id | 整数またはnull。関連する履歴です |
| cancelled | true。中断前にプランだけ保存され、回答を補って保存した記録です |
| highlights / highlight_count | 強調区間の配列（start、end、kind、text）と件数です |
| trace | 処理の配列です。計画操作は key、検索は id、tool、label、queries、pattern、presearch を持ちます |
| tools | ツール要約の配列です。tool、hit_count、任意の queries、計画操作では planKey を持ちます |
| replace_reasons | 回答を差し替えた理由の文字列配列です |
| llm_calls | LLM の呼び出しごとの配列です。purpose、tools（ツール名の配列）、prompt_tokens、completion_tokens、cached_tokens（null可）、ttft_ms（null可）、total_ms、host を持ちます。本文は入れず、会話の取得では返しません（[llm.md](llm.md) §4.4） |
| change_note | 計画変更を説明する文字列です |
| llm_profile / llm_model | 使用したモデルの設定名とモデル名の文字列です |
| thought / elapsed_ms | 考えの短い説明と応答に要したミリ秒（null可）です |
| finish_reason | 生成を終えた理由です |
| citations | 出典の配列です（下の型一覧も参照してください） |
| tool_calls / context_chars_used | ツール呼び出し数と文脈に使った文字数です |
| answer_check_failed | 回答の検証に失敗したか（null可）です |
| cards | 回答に添えるカードの配列です（下の型一覧も参照してください） |

cardsは `backend/app/usecases/answers/answer_cards.py` が作ります。天気カードはkind=weather、date、area、weather、weather_code、pops（from、to、pop）、pop、temp_max、temp_min、warnings、issued_atを持ちます。体験カードはkind=activity、activity_id、title、line、season、area、duration_label、interest_label、point（lat、lon、label）、maps_url、links（label、url）、action（kind=edit、value）を持ちます。

## 嗜好と計画状態

`backend/app/usecases/records/state_merge.py` は PlanState を分けて保存します。preferences.state は interests、values、prompted_avoid、learned、dismissed（reason が visited のものだけ）です。snapshot.state は残りの項目と visited 以外の dismissed です。読み出しでは最新snapshotに現在の嗜好を上書きします。過去の提示を分析するときは payload.plan_state を使います。snapshot.state だけで当時の嗜好を復元することはできません。

interests は関心タグをキーとする辞書、values は価値 view / learn / move / rest / local / unique をキーとする辞書です。各値の Interest は mean（評価、-1〜2）、n（重みの累計）、status（confirmed / inferred / default / unknown）、avoid（避けるか）、evidence（短い根拠、null可）、registered（登録時の選択、falseなら省略）を持ちます。n は人数や独立した観測件数ではありません。
prompted_avoid は既に避けるか尋ねたタグの配列、learned は状況の答えを保存する文字列→真偽値の辞書です。dismissed は id、reason（not_interested / too_hard / visited / none / booking）、automatic（自動で除いた場合、falseなら省略）です。

PlanState の conditions は条件名ごとに value と status を持ちます。visit_date は日付、party_size は人数、youngest は最年少の区分、has_75plus・has_car・pets・wheelchair は真偽値、effort は easy / normal / hard、start_time・end_time は0時からの分、areas は地域ID配列です。
origin / destination は kind（here / station / place）、ref、label、lat、lon、status、return_trip を持ちます。公共の駅やOSM参照以外の座標はモデルで小数2桁に丸めます。
version は状態形式の版（現在1）です。chosen_values は選んだ価値、preferences は quiet / less_walking / scenery / local_food / kids の選択です。history は seq、kind、target、reason、change の直近最大40件で、changeには文字列化したJSONが入る場合もあります。edits は直しの構造化記録（直近10件）です。これらの kind は events.kind とは別です。
day は一日の構成の指定です。include は必須体験と時間帯、counts は午前・午後の件数、period_tags は時間帯ごとの関心、pace は slow / normal / full、lunch_* は昼食の位置・場所・持参等、edit_*・keep_only・short_activities は組み直しで保持する体験、evening_until は延長上限、want_tags は必要な種類、addon は追加体験です。
その他の状態キーは下の型一覧に列挙します。asked は問い・省略などの印、pinned は時間帯→体験ID、focus は中心体験、excluded_areas は外した地域、weather_sig は前回の天気の要約です。

## plan_snapshots のJSONB

payload は `backend/app/schemas/plan.py` の PlanPayload をJSON化したものです。画面に提示する時点の状態・枠・説明・問いを含みます。state は上記の分割後の状態です。action は PlanAction.storage_fields() が必要なキーだけ残した操作です。操作なしはJSONのnullではなくSQLのNULLです。

| action.kind | 保存するキー（kind以外） |
|---|---|
| edit | value（構造化した直しの指定を文字列で保存） |
| chip | chip_id。key=start_plan の場合は key と任意の areas |
| remove | activity_id、reason |
| pin | activity_id、slot |
| unpin | slot |
| set_condition | key、value |
| set_conditions | items（key、value の配列） |
| restore | activity_id |
| skip_question | key |
| recompute / undo | なし |

payload.status は ok / need_date / need_time / need_experience / need_question / day_over / no_plan です。slots は時間順の枠で、体験・昼食・空き時間を区別します。plan_state は嗜好を含む提示時の状態です。excluded は候補から外した理由、dismissed_items は利用者が外した体験、assumptions は仮定、day_checks は注意、question と question_candidates は問いと候補です。
comparison_proposals と other_proposals はモデルにあってもJSON出力から除外されます。payload.snapshot_id は保存後に応答用に立てるため、DBのpayload内の値だけで行を識別せず外側の id を使ってください。PlanPayload自体には版のキーがありません。

## events.kind と data

以下は書き込み箇所を読んでまとめた一覧です。キーは経路によって省略・nullになるものがあります。種類全体をまとめた定数・Literal・列挙はありません。PlanAction.kind のLiteralだけでは管理操作や問いの記録を網羅できません。

| kind | dataのキー・意味 | 書き込み元（backend/app 内） |
|---|---|---|
| plan, edit, chip, remove, pin, unpin, set_condition, set_conditions, recompute, restore, undo, skip_question | snapshot_id、trigger、action_kind、undo_of。操作の詳細はsnapshot.actionを参照します | `usecases/records/snapshot_store.py: _record_event` |
| start_plan | kind=chip、key=start_plan、任意のareas。開始の操作です | `usecases/records/plan_action.py` |
| save, unsave | saved_id、snapshot_id。登録・解除です | `usecases/records/saved_plans.py` |
| route | snapshot_id、profile、trigger、origin（lat、lonまたはnull）、origin_mode、origin_ref、legs、任意のdestination（lat、lon）・destination_mode・destination_ref、error、error_code。座標は小数2桁です | `usecases/geo/route_legs.py` |
| origin_set | kind、ref、lat、lon、mode、via。出発点の指定です（座標は小数2桁） | `usecases/records/snapshot_store.py` |
| destination_set | mode、same、任意のref・lat・lon。same=trueは出発点と同じ帰着先です | `usecases/records/snapshot_store.py` |
| stay_length_set | choice、start、end、capped。滞在時間の選択です | `usecases/records/snapshot_store.py` |
| start_time_past_asked | stated、now。過去の出発時刻に対して確かめた時刻（分）です | `usecases/records/snapshot_store.py` |
| question_candidates | ids、kinds。問い候補の配列です | `usecases/records/snapshot_store.py` |
| question_chosen | id、by。選んだ問いと選択者です | `usecases/dialogue/question_writer.py → snapshot_store.py` |
| question_text | text、reason。問いの文と理由です | `usecases/records/snapshot_store.py` |
| question_stop | 空オブジェクト。問いの停止要求です | `usecases/records/snapshot_store.py` |
| question_skipped | key、reason。省略した問いです | `usecases/records/snapshot_store.py` |
| premise_shown | keys。提示した仮定のキー配列です | `usecases/records/snapshot_store.py` |
| question_asked | key、index。問いの種類と初出順です | `usecases/records/snapshot_store.py` |
| question_answered | key、via。価値の問いではsnapshot_id、chosen_valuesもあります | `usecases/records/snapshot_store.py` |
| options_shown | snapshot_id、liked、decision、options。体験候補の提示です | `usecases/records/snapshot_store.py` |
| experience_clear | snapshot_id、liked。体験選択の解除です | `usecases/records/snapshot_store.py` |
| option_omakase, option_skipped | snapshot_id、via。おまかせ・選択省略です | `usecases/records/snapshot_store.py` |
| option_chosen | snapshot_id、choice、via。またはlabel、spec（編集指定またはnull）。体験や編集案の選択です | `usecases/records/snapshot_store.py、plan_action.py` |
| lunch_chosen | snapshot_id、position、spot_id、near、source。昼食の選択です | `usecases/records/snapshot_store.py、planning/apply/preferences.py` |
| value_observed | value、v、w、status、source、任意のsnapshot_id。価値の評価・重み・根拠です | `usecases/records/snapshot_store.py、user_preferences.py、saved_plans.py` |
| activity_count | snapshot_id、total、morning、afternoon、pace、lunch_spot_id、packed。成立したプランの件数です | `usecases/records/snapshot_store.py` |
| addon_offered | activity_id、spare_minutes。追加体験の提示です | `usecases/records/snapshot_store.py` |
| addon_added | activity_id。追加した体験です | `usecases/records/snapshot_store.py` |
| edit_requested | source、ops（op、target、with、kind、when、time、count、proposal）。履歴由来ではintent、targetもあります | `usecases/planning/run/plan_edit.py → snapshot_store.py` |
| edit_result | status、applied、not_applied（op、reason、target等）。履歴由来ではreason、optionsもあります。適用・不適用の結果です | `usecases/records/snapshot_store.py` |
| intent_disagreement | rule、llm、confidence、selected、adopted。規則とLLMの判断の比較です | `usecases/dialogue/intent_router.py、chat_turn/intent_stage.py → routers/chat.py` |
| preference_adopted | keys、source。取り込んだ好みです | `usecases/chat_turn/rule_answers.py → routers/chat.py` |
| timeline_tap | kind（activity / leg / pin）、no、from_no、to_no。行程のタップで、0は出発、100は帰着です | `routers/events.py` |
| voice_input | duration_s、chars、lang、latency_ms。音声入力の統計のみです。音声・文字起こし本文は含みません | `usecases/backends/voice.py` |
| admin_login, admin_login_failed | ip。管理者認証の成否です | `usecases/accounts/accounts.py` |
| role_changed | target_user_id、from、to。権限変更です | `usecases/accounts/admin.py` |
| model_changed | from、to、status。完了時にはelapsed_s、errorもあります | `usecases/backends/llm_profile.py` |
| conversation_renamed, conversation_deleted, conversation_restored | 空オブジェクト。会話の題名変更・削除・復元です | `usecases/records/conversations.py` |
| turn_cancelled | client_turn_id（無ければ null）、deleted。答えの付く前に取り下げた利用者の発話の記録で、本文・表示名・位置情報は含みません。発話の削除と同じトランザクションで書きます | `usecases/records/conversations.py` の `drop_unanswered_turn`（`cancel_turn`・`cancel_client_turn`・`turn_prep.py` の先取り取消） |

記録の失敗を握って利用者の操作を続ける経路があります。イベントがないことだけで操作がなかったとは断定できません。SSEのtokenやdoneなどは配信の種類であり、この表のDBイベントとは別です。

### exportの集計対象

`backend/app/usecases/records/experiment_export.py` の EVENT_KINDS と対応します。participants.csvの ev_* の対象だけを表します。events.csv はこの一覧で絞らず、読み出した全種類を出します。value_observed と question_answered は価値の専用集計にも使います。

<!-- export-event-kinds:start -->
| kind | 集計の意味 |
|---|---|
| `origin_set` | ev_origin_set の件数 |
| `destination_set` | ev_destination_set の件数 |
| `plan` | ev_plan の件数 |
| `chip` | ev_chip の件数 |
| `remove` | ev_remove の件数 |
| `set_condition` | ev_set_condition の件数 |
| `recompute` | ev_recompute の件数 |
| `pin` | ev_pin の件数 |
| `unpin` | ev_unpin の件数 |
| `restore` | ev_restore の件数 |
| `undo` | ev_undo の件数 |
| `save` | ev_save の件数 |
| `unsave` | ev_unsave の件数 |
| `route` | ev_route の件数 |
| `lunch_chosen` | ev_lunch_chosen の件数 |
| `activity_count` | ev_activity_count の件数 |
| `timeline_tap` | ev_timeline_tap の件数 |
<!-- export-event-kinds:end -->

## app_settings.value

現在の設定名は llm_profile です。value は active（設定名）と switched_at（切り替え時刻の文字列）を持ちます。根拠は `backend/app/usecases/backends/llm_profile.py` です。

## JSONの型一覧（補足）

入れ子のキーを省略せずに探せる一覧です。型名は `backend/app/schemas/plan.py` と `backend/app/schemas/chat.py` のモデル名です。strは文字列、intは整数、floatは数、boolは真偽値、listは配列、dictは辞書、Noneはnullです。日付・日時はJSONでは文字列になります。モデルの既定値や省略条件によりキーがないこともあります。

### DateCond

| キー | 型 |
|---|---|
| `value` | Date ／ None |
| `status` | CondStatus |

### PartySizeCond

| キー | 型 |
|---|---|
| `value` | int |
| `status` | CondStatus |

### YoungestCond

| キー | 型 |
|---|---|
| `value` | Youngest |
| `status` | CondStatus |

### BoolCond

| キー | 型 |
|---|---|
| `value` | bool |
| `status` | CondStatus |

### EffortCond

| キー | 型 |
|---|---|
| `value` | Effort |
| `status` | CondStatus |

### TimeCond

| キー | 型 |
|---|---|
| `value` | int ／ None |
| `status` | CondStatus |

### AreasCond

| キー | 型 |
|---|---|
| `value` | list[str] |
| `status` | CondStatus |

### Conditions

| キー | 型 |
|---|---|
| `areas` | AreasCond |
| `visit_date` | DateCond |
| `party_size` | PartySizeCond |
| `youngest` | YoungestCond |
| `has_75plus` | BoolCond |
| `has_car` | BoolCond |
| `pets` | BoolCond |
| `wheelchair` | BoolCond |
| `effort` | EffortCond |
| `start_time` | TimeCond |
| `end_time` | TimeCond |

### Interest

| キー | 型 |
|---|---|
| `mean` | float |
| `n` | float |
| `status` | CondStatus |
| `avoid` | bool |
| `evidence` | str ／ None |
| `registered` | bool |

### Dismissed

| キー | 型 |
|---|---|
| `automatic` | bool |
| `id` | str |
| `reason` | DismissReason |

### HistoryEntry

| キー | 型 |
|---|---|
| `seq` | int |
| `kind` | str |
| `target` | str ／ None |
| `reason` | str ／ None |
| `change` | str ／ None |

### DayShape

| キー | 型 |
|---|---|
| `keep_only` | list[str] ／ None |
| `edit_area` | str ／ None |
| `short_activities` | list[str] |
| `edit_protected` | list[str] ／ None |
| `include` | dict[str, Literal['any', 'morning', 'afternoon', 'evening']] |
| `evening_until` | int ／ None |
| `want_tags` | list[InterestTag] |
| `addon` | str ／ None |
| `pace` | Literal['slow', 'normal', 'full'] ／ None |
| `counts` | dict[Literal['morning', 'afternoon'], Annotated[int, Field(ge=0, le=4, strict=True)]] |
| `period_tags` | dict[Literal['morning', 'afternoon'], InterestTag] |
| `lunch_position` | Literal['between', 'morning', 'afternoon'] ／ None |
| `lunch_near` | str ／ None |
| `lunch_spot` | str ／ None |
| `lunch_packed` | bool |
| `lunch_skip` | bool |
| `lunch_search_extra` | int |

### Origin

| キー | 型 |
|---|---|
| `kind` | Literal['here', 'station', 'place'] |
| `ref` | str ／ None |
| `label` | str |
| `lat` | Latitude |
| `lon` | Longitude |
| `status` | Literal['confirmed', 'device'] |
| `return_trip` | bool |

### PlanState

| キー | 型 |
|---|---|
| `preferences` | list[Literal['quiet', 'less_walking', 'scenery', 'local_food', 'kids']] |
| `origin` | Origin ／ None |
| `destination` | Origin ／ None |
| `pending_date_choices` | list[Date] |
| `day` | DayShape |
| `intake` | bool |
| `version` | int |
| `child_count` | int ／ None |
| `conditions` | Conditions |
| `interests` | dict[InterestTag, Interest] |
| `values` | dict[ValueId, Interest] |
| `chosen_values` | list[ValueId] |
| `weather_mode` | Literal['auto', 'rain', 'fair'] |
| `dismissed` | list[Dismissed] |
| `repeat_plan_ids` | list[str] |
| `repeat_plan_label` | str ／ None |
| `pinned` | dict[SlotName, str] |
| `focus` | str ／ None |
| `difficulty_cap` | Literal['L1'] ／ None |
| `excluded_areas` | list[str] |
| `prompted_avoid` | list[InterestTag] |
| `prompted_time` | bool |
| `asked` | list[str] |
| `peak_first` | bool ／ None |
| `avoid_previous` | bool ／ None |
| `previous_activities` | list[str] |
| `learned` | dict[str, bool] |
| `weather_sig` | str ／ None |
| `edits` | list[dict] |
| `history` | list[HistoryEntry] |

### ConditionItem

| キー | 型 |
|---|---|
| `key` | str |
| `value` | Annotated[str, Field(max_length=200)] ／ int ／ bool ／ list[str] |

### PlanAction

| キー | 型 |
|---|---|
| `kind` | Literal['edit', 'chip', 'remove', 'pin', 'unpin', 'set_condition', 'set_conditions', 'recompute', 'restore', 'undo', 'skip_question'] |
| `chip_id` | str ／ None |
| `activity_id` | str ／ None |
| `reason` | DismissReason ／ None |
| `slot` | SlotName ／ None |
| `key` | str ／ None |
| `value` | Annotated[str, Field(max_length=200)] ／ int ／ bool ／ list[str] ／ None |
| `areas` | list[str] ／ None |
| `items` | list[ConditionItem] ／ None |

### QuestionOption

| キー | 型 |
|---|---|
| `value_id` | ValueId ／ None |
| `answer` | str ／ None |
| `skip` | bool |
| `label` | str |
| `action` | PlanAction |
| `activity_id` | str ／ None |
| `detail` | str ／ None |
| `reason` | str ／ None |
| `area` | str ／ None |
| `duration` | str ／ None |

### Question

| キー | 型 |
|---|---|
| `kind` | Literal['edit', 'condition', 'experience', 'interest', 'values', 'lunch'] |
| `key` | str |
| `text` | str |
| `options` | list[QuestionOption] |
| `free_text` | bool |
| `max_choices` | int ／ None |
| `candidate_id` | str ／ None |
| `lead` | str |

### QuestionCandidate

| キー | 型 |
|---|---|
| `id` | str |
| `key` | str |
| `kind` | Literal['feasibility', 'preference'] |
| `value` | float |
| `why` | str |
| `topic` | str |
| `effect` | str |
| `facts` | list[str] |
| `text` | str |
| `options` | list[QuestionOption] |

### Link

| キー | 型 |
|---|---|
| `label` | str |
| `url` | str |

### Notice

| キー | 型 |
|---|---|
| `rule_id` | str |
| `level` | Level |
| `what` | str |
| `do` | str |
| `why` | str |
| `link` | Link ／ None |
| `merged_rule_ids` | list[str] |
| `collapsed` | bool |
| `applies_to` | list[int] |

### OptionItem

| キー | 型 |
|---|---|
| `value` | str |
| `label` | str |

### Assumption

| キー | 型 |
|---|---|
| `key` | str |
| `label` | str |
| `value_label` | str |
| `inferred` | bool |
| `options` | list[OptionItem] |

### ReasonFit

| キー | 型 |
|---|---|
| `key` | str |
| `label` | str |

### Reason

| キー | 型 |
|---|---|
| `code` | Literal['value', 'interest', 'interest_inferred', 'season', 'effort', 'variety', 'rain', 'pinned', 'lunch', 'none'] |
| `text` | str |
| `codes` | list[str] |
| `clauses` | list[str] |
| `fits` | list[ReasonFit] |

### Point

| キー | 型 |
|---|---|
| `lat` | float |
| `lon` | float |
| `label` | str |

### Tozan

| キー | 型 |
|---|---|
| `required` | bool |
| `links` | list[Link] |
| `note` | str ／ None |

### LunchOption

| キー | 型 |
|---|---|
| `position` | Literal['between', 'morning', 'afternoon'] |
| `label` | str |
| `spot_name` | str ／ None |
| `selected` | bool |

### LunchInfo

| キー | 型 |
|---|---|
| `links` | list[Link] |
| `kind_label` | str ／ None |
| `closed` | str ／ None |
| `spot_id` | str ／ None |
| `name` | str ／ None |
| `food` | str ／ None |
| `hours` | str ／ None |
| `checks` | list[str] |
| `experience` | str ／ None |
| `position` | str |
| `near_label` | str ／ None |
| `packed` | bool |
| `options` | list[LunchOption] |

### Slot

| キー | 型 |
|---|---|
| `after_sunset` | bool |
| `experience` | str ／ None |
| `value_tags` | dict[ValueId, int] ／ None |
| `slot` | SlotName |
| `no` | int |
| `span` | int |
| `start` | str |
| `end` | str |
| `order_in_slot` | int |
| `kind` | Literal['activity', 'free', 'lunch', 'lunch_placeholder'] |
| `travel_minutes` | int ／ None |
| `travel_estimated` | bool |
| `lunch` | LunchInfo ／ None |
| `activity_id` | str ／ None |
| `title` | str |
| `duration_label` | str ／ None |
| `interest_label` | str ／ None |
| `reason` | Reason ／ None |
| `verdict` | Literal['ok', 'check'] ／ None |
| `pinned` | bool |
| `notices` | list[Notice] |
| `access_notes` | list[Notice] |
| `point` | Point ／ None |
| `maps_url` | str ／ None |
| `links` | list[Link] |
| `tozan` | Tozan ／ None |
| `free_minutes` | int ／ None |
| `free_note` | str ／ None |

### ExcludedReason

| キー | 型 |
|---|---|
| `rule_id` | str |
| `level` | Level |
| `text` | str |

### Alternative

| キー | 型 |
|---|---|
| `activity_id` | str |
| `title` | str |
| `note` | str ／ None |

### Excluded

| キー | 型 |
|---|---|
| `activity_id` | str |
| `title` | str |
| `reason` | ExcludedReason |
| `alternatives` | list[Alternative] |

### WeatherSummary

| キー | 型 |
|---|---|
| `weather_code` | str ／ None |
| `source` | Literal['気象庁'] |
| `fetched_at` | datetime ／ None |
| `issued_at` | datetime ／ None |
| `text` | str ／ None |
| `pop` | int ／ None |
| `temp_max` | float ／ None |
| `rainy` | bool |
| `available` | bool |
| `note` | str ／ None |

### Chip

| キー | 型 |
|---|---|
| `id` | str |
| `label` | str |

### DateChip

| キー | 型 |
|---|---|
| `id` | str |
| `label` | str |
| `date` | Date |

### TimeChip

| キー | 型 |
|---|---|
| `id` | str |
| `label` | str |
| `minutes` | int ／ None |

### Area

| キー | 型 |
|---|---|
| `id` | str |
| `name` | str |

### DismissedItem

| キー | 型 |
|---|---|
| `activity_id` | str |
| `title` | str |
| `reason` | DismissReason |
| `reason_label` | str |

### Decision

| キー | 型 |
|---|---|
| `key` | str |
| `text` | str |

### Theme

| キー | 型 |
|---|---|
| `kind` | Literal['narrative', 'values'] |
| `id` | str ／ None |
| `text` | str |

### Departure

| キー | 型 |
|---|---|
| `label` | str |
| `time` | str |
| `travel_minutes` | int ／ None |
| `travel_estimated` | bool |

### ReturnLeg

| キー | 型 |
|---|---|
| `label` | str |
| `time` | str |
| `travel_minutes` | int |
| `travel_estimated` | bool |

### AddonOffer

| キー | 型 |
|---|---|
| `activity_id` | str |
| `sentence` | str |
| `action` | PlanAction |
| `spare_minutes` | int |

### PlanPayload

| キー | 型 |
|---|---|
| `areas` | list[Area] |
| `edit_result` | dict ／ None |
| `first_ok` | bool |
| `addon_offer` | AddonOffer ／ None |
| `departure` | Departure ／ None |
| `return_leg` | ReturnLeg ／ None |
| `travel_note` | str ／ None |
| `theme` | Theme ／ None |
| `status` | Literal['ok', 'need_date', 'need_time', 'need_experience', 'need_question', 'day_over', 'no_plan'] |
| `date` | Date ／ None |
| `weekday_ja` | str ／ None |
| `area` | Area ／ None |
| `assumptions` | list[Assumption] |
| `slots` | list[Slot] |
| `named_exclusion_mentions` | list[str] |
| `excluded` | list[Excluded] |
| `day_checks` | list[Notice] |
| `weather` | WeatherSummary |
| `mode` | Literal['fair', 'rain'] |
| `chips` | list[Chip] |
| `date_chips` | list[DateChip] |
| `sunset` | str ／ None |
| `time_chips` | list[TimeChip] |
| `change_note` | str ／ None |
| `decisions` | list[Decision] |
| `safety_lead` | str |
| `notes` | list[str] |
| `dismissed_items` | list[DismissedItem] |
| `plan_state` | PlanState |
| `question` | Question ／ None |
| `question_candidates` | list[QuestionCandidate] |
| `proposal_no` | int |
| `proposal_note` | str |
| `undo_proposal_no` | int ／ None |
| `can_undo` | bool |
| `snapshot_id` | int ／ None |
| `suggest_new_conversation` | bool |

### PlanTraceRow

| キー | 型 |
|---|---|
| `key` | str |

### Highlight

| キー | 型 |
|---|---|
| `start` | int |
| `end` | int |
| `kind` | Literal['answer', 'fact', 'plan'] |
| `text` | str |

### Citation

| キー | 型 |
|---|---|
| `doc` | str |
| `heading_path` | list[str] |

### Highlight

| キー | 型 |
|---|---|
| `start` | int |
| `end` | int |
| `kind` | Literal['answer', 'fact', 'plan'] |
| `text` | str |
