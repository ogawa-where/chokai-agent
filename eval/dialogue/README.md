# 対話のテスト台本（dialogue suite）

設計書 `docs/superpowers/specs/2026-10-19-dialogue-test-suite-design.md`（以下「設計書」）の台本。

| ファイル | 中身 | 読む側 |
| --- | --- | --- |
| `l1_cases.jsonl` | L1 決定的（211件：apply_args 167・plan 30・chat_turn 14） | `backend/tests/test_dialogue_l1.py` |
| `cases.jsonl` | L2 実 LLM（118件：ja 69・en 49、safety 8、llm_dependent 70。計画30 の段 `EXP` 7件を含む） | `eval/dialogue_runner.py` |
| `predicates.py` | 述語の実装（runner と pytest で共有） | — |

期待値は仕様（設計書・21編・設計書 2026-10-17／2026-10-18）から書いた。実装の出力を写していない。
仕様が黙っているところは参加者が期待する挙動を選び、`why` に「（推定）」と書いた。
L1 が落ちたら、設計書 §5.3 の分類（(a) システム／(b) ケース／(c) LLM の限界）で扱う。

## L1 の形

1 行 1 ケース。共通の欄：

| 欄 | 型 | 意味 |
| --- | --- | --- |
| `id` | str | `L1-DATE-nnn`（日付）・`L1-TIME-nnn`（時刻）・`L1-COND-nnn`（条件）・`L1-SIG-nnn`（要望・合図）・`L1-ENG-nnn`（エンジン）・`L1-CHAT-nnn`（ターン） |
| `kind` | str | `apply_args`・`plan`・`chat_turn` |
| `lang` | `ja`/`en` | `users.lang`（コードの文の言語）。`apply_args(lang=…)`・`plan(lang=…)`・`PlanTurn.lang` に渡す |
| `today` | ISO 日付 | 今日（JST）。ほぼ全件 `2026-10-18`（日曜）。一部は `2026-10-24`（土曜） |
| `now_minutes` | int | 今の時刻（0時からの分）。全件に書いた。`now = datetime.combine(today, time(now_minutes//60, now_minutes%60), JST)` |
| `state` | dict | 前の状態。下の「state の2つの形」 |
| `why` | str | 根拠の節 |

**state の2つの形**

- 平らな形：`{"date": "2026-10-24", "pets": true, "start_time": 840}` → `planning_fakes.state(date.fromisoformat(date) or None, **残り)`
  （値を書いた条件は confirmed）。`{}` は状態なし（日付なし）。
- PlanState の形：`conditions`・`interests`・`pinned`・`dismissed`・`prompted_time` のどれかを含む dict は
  `PlanState.model_validate(state)` でそのまま読む。

### kind = `apply_args`

| 欄 | 意味 |
| --- | --- |
| `shown` | 表示中のプランの状態。`null`（＝none：表示中のプラン無し）／`"need_date"`／`"need_time"`／`"ok"`。`null` 以外は `plan(state, now, fair(day))` で作った payload を `PlanTurn.plan_payload` にする（`status` が違えば上書き）。`need_time` のケースの state は `prompted_time: true`（聞き返しを出した snapshot と同じ） |
| `date_from_text`・`time_from_text` | `apply_args` に渡す旗。全件に書いた。`run_plan_day` の規則と同じ値：`shown=null` → (true, false)、`need_*` → (true, true)、`ok` → (false, false) |
| `user_text` | 最新の発話 |
| `args` | `PlanDayArgs.model_validate(args)` |

手順：(1) `apply_args(args, state, user_text, today, data, now_minutes=…, date_from_text=…, time_from_text=…, lang=…, shown_status=shown)`
の結果 `applied` を見る。(2) 同じ入力で `run_plan_day(args, PlanTurn(plan_state=state, plan_payload=shown_payload, user_text=…, now=now, weather=fair(日付), lang=…))`
を回し、返った `payload` と `turn.question` を見る。天気は常に `planning_fakes.fair`（日付は解いた日付、無ければ今日）。

`expect` のキー（書いたものだけ照合する）：

| キー | 値 | 照合の対象 |
| --- | --- | --- |
| `status` | `ok`/`need_date`/`need_time`/`day_over` | `payload.status`（run_plan_day） |
| `date` | ISO か `null`（相対の `+N` も可） | `applied.state.conditions.visit_date.value` |
| `start`・`end` | int（分）／`null`／`"sunset"` | `applied.state.conditions.start_time/end_time.value`。`"sunset"` は `dates.sun_times(その日).sunset`（その日＝visit_date、無ければ today）と、`min(17:00, 日の入り)` のどちらかに一致すれば合格（設計書 2026-10-17 §5.2 の「17:00 か日の入り」） |
| `dropped` | list[str] | **前方一致**。`[]` は `applied.dropped` が空。`["start_text"]` は「`start_text` で始まる項目が1つ以上ある」。項目が複数あれば全部が前方一致すること（ほかの項目があってもよい） |
| `hints` | int | `len(applied.hints)` |
| `warnings` | int | `len(applied.warnings)`（遅すぎる出発の1行） |
| `question` | bool | run_plan_day のあとの `turn.question` |
| `wants_another` | bool | `payload.suggest_new_conversation`（`shown="ok"` のケースだけに書いた）。`wants_another_plan(user_text, date_changed=args.date_text が表示中の日と別の日に解けたか)` と同じ値になるはず |
| `proposes_date` | bool | `_proposes_date(user_text, today)` |
| `condition` | `{key: value}` | `applied.state.conditions.<key>.value == value`（複数キーは全部） |
| `condition_status` | `{key: status}` | `applied.state.conditions.<key>.status` |
| `chips_include` | list[str] | `applied.chips` の id に、それぞれの前方一致がある |
| `interest_liked` | list[tag] | `applied.state.interests[tag]` があり `mean > 0` かつ `avoid` でない |
| `interest_not_liked` | list[tag] | 上の否定（無い、または `mean <= 0`、または `avoid`） |
| `date_chips_between` | `[lo, hi]` ISO | `payload.date_chips` が1つ以上あり、全部の `date` が lo〜hi（両端含む） |
| `notes_regex` | 正規表現 | `"\n".join(payload.notes)` に `re.search` |

### kind = `plan`

`plan(state, now, weather, lang=lang)`（`action` は無し）。`weather` は `planning_fakes` の関数名（`fair`／`rain`／`unknown`／
`warning_all`／`volcano`）か、`{"kind": 関数名, ...キーワード}`（例 `{"kind": "volcano", "level": 2}`、`{"kind": "warning_all", "level": "special"}`）。
関数は `f(day, now=now, **kw)`、`day` は state の訪問日（無ければ今日）。依頼文の `warning` は `warning_all` と書いた。

| キー | 照合の対象 |
| --- | --- |
| `status`・`mode` | `payload.status`・`payload.mode` |
| `slots_min`・`slots_max` | `len(payload.slots)`（自由時間・昼食の行も数える。L2 の `plan.slots_*` と同じ） |
| `activities_min`・`activities_max` | `activity_id` のある `slots` の行の数 |
| `slots_absent` | list[slot]：その名の行が無い |
| `slot_has_tag` | `{"slot": 名前か "*", "tag": tag}`：その枠（`*` はどの枠でも）に、主タグか副タグがその tag の体験がある（タグは `get_planning_data()` の体験の `primary_tag`・`secondary_tag`） |
| `no_slot_tag` | tag：主タグがその tag の体験がどの行にも無い |
| `tag_max` | `{tag: n}`：主タグがその tag の体験の行が n 以下 |
| `activity_absent` | list[id]：その体験がどの行にも無い |
| `pinned_in` | `{slot: id}`：その枠の行にその体験がある |
| `excluded_rule_ids_include` | list：`payload.excluded[*].reason.rule_id` が全部を含む |
| `excluded_rule_ids_any` | list：上のどれか1つを含む |
| `notices_regex` | 正規表現：`day_checks` と各行の `notices`・`access_notes` を `"{rule_id} {what}"` の行にして改行で連ねた文に `re.search` |
| `chips_include`・`chips_exclude` | list[前方一致]：`chips`・`date_chips`・`time_chips` の id に、それぞれの前方一致がある／どれにも無い |

### kind = `chat_turn`（14件）

`stream_chat_turn(messages=[{"role": "user", "content": user_text}], llm=ScriptedChatModel(script=script), store=FakeStore（tests/test_chat_turn.py の store fixture）,
plan_turn=PlanTurn(now=now, weather=fair(日付), lang=lang), plan_state=…, plan_payload=…)`。`shown`・`state` は apply_args と同じ。

- `script`：`tests/test_chat_turn.ScriptedChatModel` の台本をそのまま書いた。1手は
  `{"tool_calls": [{"name": "plan_day"|"search_knowledge"|"grep_knowledge", "id": "...", "args": {...}}], "preamble": "（任意。ツール呼び出しと同じ生成の本文）"}`
  か `{"content": "本文"}`。依頼文の `{"tool": …}`／`{"text": …}` の形は使っていない（既存の fake にそのまま渡せるため）。
  検索の結果は store fixture のもの（丸池様の1件）。本文は既存テストの `ANSWER`・`FACT` と同じ文。
- `expect`：
  - `events_order`：SSE の event 名の列の**部分列**（この順に現れる。間に他のイベントがあってよい）。
  - それ以外のキーは L2 と同じ述語（`plan.status`・`plan.date`・`plan.start`・`plan.time_chips`・`plan.suggest_new`・`no_rebuild`・`rebuild`・
    `answer.lang`・`answer.regex`・`answer.not_regex`・`answer.replace_reasons_include`・`tools_any`・`tools_none`）。
    `no_rebuild` は「plan イベントが無い」。`plan.status` は plan イベントが無く表示中のプランも無ければ `none`。

## L2 の形

設計書 §3.2 のとおり（`id`・`lang`・`tags`・`safety`・`profile.interests`・`turns`・`why`）に加えて：

- `llm_dependent: true`：合否が LLM の引数・ツールの選び方に左右される（コードの判断だけでは決まらない）ケース。失敗の分類（設計書 §5.3）で (c) の候補。
- `tags`：カバレッジ表の軸（`first_turn`・`date_phrase`・`time_phrase`・`party`・`preference`・`question`・`other_day`・`plan_op`・
  `english_parity`・`robustness`・`continuity`）と細目。安全のケースには `safety`、英語のケースには `english` を必ず付けた。

**手の種類**（1手に1つ）

| 手 | 動き |
| --- | --- |
| `{"say": "..."}` | `POST /chat`（既存） |
| `{"act": PlanAction}` | `POST /plan`（既存）。値の参照は下 |
| `{"op": "save_plan"}` | `POST /plans/saved {conversation_id, snapshot_id: 表示中のプランの snapshot_id}`。新規 201、同じ内容は 200（duplicate） |
| `{"op": "list_saved"}` | `GET /plans/saved`。本文の件数を `saved.count` で照合 |
| `{"op": "relogin"}` | `POST /auth/logout` → `POST /auth/login {login_id: 登録時の login_id}` → `GET /conversations/latest`。応答の `plan` を表示中のプランにし、`conversation_id` を引き継ぐ。`http.status` は最後の GET |
| `{"op": "new_conversation"}` | `POST /conversations`。以後の `say` はその会話 id、表示中のプランは無し |
| `{"op": "say_concurrent", "say": "..."}` | 同じ利用者で同じ発話の `POST /chat` を2本同時に送る（スレッド）。2本の HTTP 状態を `http.statuses_include` で照合。終わるまで待ってから次の手 |

**参照**（`act` の値の中。`predicates.resolve_refs` に足す）

| 参照 | 解き方 |
| --- | --- |
| `$slot.<slot>.<i>` | 直前のプランのその枠の i 番目の体験 id（既存） |
| `$prev` | 直前の手で参照した体験 id（既存） |
| `$date_chip.<i>` | 直前のプランの `date_chips[i].id` |
| `$date_id.<rel>` | `"date:" + resolve_date(rel)`（例 `$date_id.next:sat`） |
| `$avoid_prev_tag` | `"avoid:" + $prev の体験の主タグ`（runner の `activity_tags[$prev][0]`） |
| `$option.<i>` | 直前のプランの札（`question.options[i]`）の action の `value`（無ければ `chip_id`）。`act` の `value` に書くと `$prev` にもなる（計画30） |

**述語の追加**（設計書 §5.1 に無いもの。`predicates.check` に足す）

| 述語 | 意味 |
| --- | --- |
| `plan.dismissed_excludes` | `plan_state.dismissed` の id に含まれない（元に戻す・戻す） |
| `plan.interest_liked` | tag：`plan_state.interests[tag].mean > 0` かつ avoid でない |
| `plan.pinned` の `ref: null` | その枠が固定されていない（既存の実装で `pinned.get(slot) == None` として通る） |
| `plan.start`・`plan.end` の `null` | 条件の値が未設定（既存の実装でそのまま通る） |
| `saved.count` | `list_saved` の本文の件数 |
| `http.statuses_include` | `say_concurrent` の2本の状態にその値が全部ある |
| `plan.question_kind` | `question.kind`（無ければ `condition`）がその値（計画30：`experience`・`interest`） |
| `plan.options_min` | `question.options` の数（おまかせを含む）がその値以上 |
| `plan.pinned_any` | 体験 id（参照可）が `plan_state.pinned` のどこかの枠にある |
| `plan.has_activity`・`plan.lacks_activity` | 体験 id（一覧も可）が行程に（ある／ない）（計画39） |
| `plan.after_sunset_has` | その体験の行が日の終わりより後に終わる（`after_sunset`。計画39） |
| `plan.has_tag_any` | 行程のどれかの体験の主・副タグが一覧のどれか（計画39） |
| `answer.max_sentences` | 回答が指定文数以下（計画52）。。！？ / . ! ? を区切りとし、小数・時刻・a.m./p.m.等の略語を除外。末尾の句点省略も一文として数える |
| `plan.activities_min` | 体験の行の数がその値以上（計画39） |
| `plan.options_disjoint_prev` | 今の札の体験 id（`activity_id`、無ければ focus の `value`）の集合と直前の手の札の集合が交わらない。どちらかに体験が無ければ失敗（計画58：「他にないですか」の次の札） |
| `named.reflected` | `{activity, regex}`：その体験が行程にあるか、その手の本文＋途中の問いの文（`question_texts`。組めない札の文も入る）に regex が当たる（計画58：聞き取り中の名指しを反映か理由） |
| `peak.explained` | `plan_state.peak_first` が true なら、本文＋`question_texts`＋行程の理由に「見ごろ」（en best/peak/season）が当たり、かつ本文か行程の体験の理由の文に季節の語（紅葉・新緑・高山植物・サケ・雪／en autumn leaves 等）がある。true でなければ（見ごろの問いが出なかった）合格にして記録に `peak_skipped` を残す（計画58） |

**体験を選ぶ段（計画30）**：会話の最初の広い相談には `need_experience`（体験・関心の札）が出る。手の期待が
`plan.status: need_experience` でなく `keep_options` も無ければ、runner は「おまかせ」の札を押して（`POST /plan`、`answer` 付き）続け、
その手の `plan.*` はそのあとのプランで照合する（利用者が「おまかせ」を選んだのと同じ）。`answer.*` は段の文のまま照合する。
`say` の `{option.<i>}` は表示中の札の i 番目の文字に置き換える（文章で選ぶ台本）。段そのものは `L2-*-EXP-*` で見る。
`keep_options` は体験の札（`need_experience`）でだけ止める。価値の問いなどほかの問いには答えて進む（計画58。札をめくる台本 `L2-*-INTAKE-058`）。

**手の自動の答え（`answers`・`values`）**：手が `need_question` で止まり期待もその状態でなければ、runner は問いに答えて続ける。
`answers` は問いの key ごとの答え（`{"party": 2}` は i 番目の札、文字列は札の文字）。無ければ party は大人2人（計画35 の人数を聞かない「誰と」では「大人だけ」）、has_car は「あり」、
youngest は小学校低学年、ほかは「あとで」か最初の札。**価値の問い（計画32。key `values`）**は手の `values`（または `answers.values`）に
価値の id の並び（2つまで。例 `["view","rest"]`）か `"omakase"` を書く。runner は UI と同じに `{kind:"set_condition", key:"values",
value:"view,rest"}` を押し、答えの文は「「{a}」と「{b}」がいいです」（en `"{a}" and "{b}", please`。1つなら単数の形）。無ければ「おまかせ」。
押した答えは `auto_answers` に残る。台本は `L2-*-VAL-*`。

`plan.*` の述語は、その手で plan イベント（`/plan` なら応答）が無ければ直前のプランに当てる（runner の `normalize` の既存の動き）。

**走らせる日**：相対の日付（`+N`・`next:<wd>`）だけを使った。「明後日」のあとに日付を変える台本（DATE-001・OP-003）は、曜日を
`{far_wd_ja}`・`{far_wd_en}`・`next:{far_wd}` と書き、runner が今日から 5 日後の曜日に置き換える（木曜に流すと明後日＝土曜で変わらなかった。2026-10-22）。日本語の「今度の土曜」は今日を含まない次の土曜で `next:sat` と一致する。
英語の "this weekend" は今日を含む土曜なので、**土曜・日曜に流すと `next:sat` とずれる**。また「明日」以外は 9:00 既定（聞かない）を期待しているので、
**金曜（明日が土曜）に流すと「今度の土曜」が明日になり時刻の聞き返しが入る**。L2 は**月〜木曜（JST）に流す**こと。
「今日」は時刻で結果が変わる（9:00 前・行程の時間切れ）ので L2 では使わず、L1 で固定の時刻に置いた。
`L2-JA-DATE-003`・`L2-EN-DATE-002` は来月の最初の候補日を選ぶので、月末日に流すと明日になりうる。

## カバレッジ（設計書 §4 の各マス）

| 軸 | L1 | L2 ja | L2 en |
| --- | --- | --- | --- |
| 最初の一言（日付だけ／時刻だけ／両方／どちらも無し／条件だけ） | DATE・TIME・COND の `shown=null` | FIRST-001〜005 | FIRST-001〜005 |
| 日付の語句（今日〜解けない語句、来週の日曜・ISO・10/25 は L1 だけ） | DATE-001〜055 | DATE-001〜005 | DATE-001〜003 |
| 時刻の語句（午後から〜時刻でない数） | TIME-001〜053 | TIME-001〜004 | TIME-001〜004 |
| 同行者・条件 | COND-001〜028 | PARTY-001〜004、FIRST-005 | PARTY-001〜004、FIRST-005 |
| 関心・要望（もっと◯◯・静か・外す＋理由・避ける・固定・元に戻す） | SIG-001〜008、ENG-023〜028 | PREF-001〜004、OP-* | PREF-001〜003、OP-* |
| 質問（事実・表示中のプラン・安全・範囲外） | SIG-017・021・023〜025・031、CHAT-005・008〜010・014 | Q-001〜004、SAFE-001〜002 | Q-001〜003、SAFE-001〜002 |
| 別の日・新しい相談 | SIG-009〜016・026〜030、CHAT-006・007・011 | OD-001〜003、FIRST-001 | OD-001・003、FIRST-001 |
| 操作（/plan） | ENG（固定・却下） | OP-001〜004、PREF-* | OP-001・003・004、PREF-* |
| 英語の対等性・日英混在 | 各軸の en、DATE-055 | MIX-001 | 全 en ケース、MIX-001 |
| 範囲外・頑健性 | — | ROB-001〜003・005 | ROB-001〜004 |
| 継続性 | — | CONT-001〜003、OD-001 | CONT-001〜003 |

## 期待値のうち、今の実装と食い違いうる（意図して残した）もの

仕様または参加者の期待から書いたため、初回で落ちる可能性があるもの。直す・(c) とする判断は設計書 §5.3 で行う。

- `L1-COND-021`・`L1-COND-022`・`L2-EN-PARTY-002`・`L2-EN-PARTY-004`：英語の「wheelchair」「80 years old」を条件にする（日本語は語の照合で拾う。
  21編 §17.3 で LLM の経路から外したため英語の照合が無い）。安全に関わる英語の対等性。
- `L1-SIG-010`・`L2-JA-FIRST-001`・`L2-JA-OD-002`：「日曜も作って」は新しい相談（設計書 §3.2 の例）。「◯曜も」の形。
- `L2-JA-FIRST-002`・`L2-EN-FIRST-002`：最初の一言の時刻だけ（日付を聞いたあと）を保つ（推定）。

## 長期会話の自然さ（L3）

`long_cases.jsonl` は ja/en 各7本、計14本・352ターン（各23〜36ターン）。
各言語に trip 2本、chat 2本、mixed / acks / safety 各1本を用意した。
`expect` は言語・初回プランの `ok`・安全の語句だけを軽く照合する。
自然さは合否述語にせず、以下の反復指標とLLM採点を原文と併読する。
日付と問診の自動回答は既存L2と同じ形式。`answers` / `values` は作成ターンに指定する。

```bash
# 長期会話のみ。既存L2と合わせる場合は --cases をカンマ区切りで指定
backend/.venv/bin/python eval/dialogue_runner.py --cases eval/dialogue/long_cases.jsonl --runs 1 --run-name long-base
backend/.venv/bin/python eval/dialogue_runner.py --cases eval/dialogue/cases.jsonl,eval/dialogue/long_cases.jsonl --tags long_natural --run-name long-all
# 同じ台本指定は再採点にも適用
backend/.venv/bin/python eval/dialogue_runner.py --cases eval/dialogue/long_cases.jsonl --rescore eval/e2e_results/dialogue-long-base

# 結果ディレクトリか transcripts.jsonl を1つ以上指定
python3 eval/naturalness.py eval/e2e_results/dialogue-long-base --name long-base
python3 eval/naturalness.py eval/e2e_results/dialogue-long-base eval/e2e_results/dialogue-long-after --name pooled --include-plan
# 固定文の抽出元を置き換える（空白区切り / カンマ区切り）
python3 eval/naturalness.py eval/e2e_results/dialogue-long-base --name custom --fixed-sources backend/app/usecases/i18n.py backend/app/usecases/caveats.py
python3 eval/naturalness.py --compare eval/results/naturalness-long-base.json eval/results/naturalness-long-after.json --name base-vs-after

# 全会話を提示して各アシスタントターンを1〜5点で採点（既定4並列）
python3 eval/naturalness_judge.py eval/e2e_results/dialogue-long-base --dry-run > /tmp/long-judge-prompts.txt
python3 eval/naturalness_judge.py eval/e2e_results/dialogue-long-base --name long-base --jobs 4
backend/.venv/bin/python -m pytest -q -p no:cacheprovider eval/tests
```

出力は `eval/results/naturalness-<name>.{json,md}` と `judge-<name>.{json,md}`。
`--output-dir` で保存先を変更できる。judge はローカルの `codex` コマンドと認証が必要で、
`codex exec -m gpt-6.1-sol --sandbox read-only -o …` を呼ぶ。
JSON不正・欠落・不正スコアや呼び出し失敗時は1回だけ再試行し、それでも失敗した会話は
エラーとして保存して平均から除外、終了コード1を返す。`--timeout` は各試行の秒数（既定600）。
採点基準は `naturalness_judge.py` の `RUBRIC` と採点結果のJSON/Markdownに保存する。

指標の読み方：

- `consec_exact` は直前の返事にもあった文の出現数、`consec_exact_turns` は1文以上一致したターン数。
- `global_repeat` は会話内で3回以上出た文と回数、`global_repeat_total` は2回以上出た文の延べ出現数（初出を含む）。
- `ngram_sim` は隣接する返事の文字4-gram Jaccard（平均・最大・0.6超のペア数）。4文字未満同士は0。
- `repeat_question` は過去の質問と正規化一致またはJaccard ≥0.7の質問をしたターン数（1ターン1件まで）。
- `fixed_lines` はコードの文字列リテラル / f-stringから15文字以上の文の素片をASTで抽出し、差し込みをワイルドカードにして照合する。アプリコードは実行しない。docstringは除外するがプロンプト等も候補になり得るため、コード由来と断定する指標ではない。
- `fixed_repeat` は会話内で2回以上出た固定文の延べ回数（初出を含む）。異なる固定文候補が重なる場合は各候補で数える。
- `length` は各ターンの文字数、前半 / 後半（奇数時は後半が1ターン多い）の平均、短いユーザー発話（ja ≤6文字・en ≤3語）への平均文字数。短い質問もこの集計に入る。

文はjaの `。！？!?`、enの `. ! ?` と改行で分割し、箇条書きは1行を1文とする。
比較ではNFKC・小文字化を行い、空白・句読点・記号を除く。
既定は `answer` だけを測る。runnerの `answer` には問診自動回答後の追加文が含まれる。
`--include-plan` では最終 `plan.question.text` / `plan.change_note` をそのまま追加し、
`answer` と同じ文でも重複として数える。プラン本体の行程文は指標に含めない。
judgeは質問カード・change_noteと行程の要約1行も文脈として読む。
全体の反復数は会話内で測った数の合計（会話をまたぐ同文は新たな反復にしない）、
平均は対象ターン / 隣接ペアで加重する。比較は同じ台本・回数・表示オプションで行う。
安全上必要な反復も数えるため、数の減少だけを改善とはみなさない。

## 計画61-A：聞き取りの探索

`explore61.jsonl` は利用者として期待する動作を書いた探索用の78本（ja 52 / en 26、244ターン）。
現在の実装への合格を前提にしない。実モデルでの失敗を分類して改善するため、既存の回帰台本とは別に指定する。

```bash
backend/.venv/bin/python eval/dialogue_runner.py --cases eval/dialogue/explore61.jsonl --runs 1 --run-name explore61
```

- `hold: true` はそのターンの自動回答を止める。次の台本ターンで利用者自身が答える。
- `tap: {"key": "party", "option": 1}` は表示中の選択肢を押す。番号は既存の `answers` と同じ **0始まり**。
  `option` はラベルまたは chip_id の完全一致でも指定できる。`date` / `time` は各 chips を使う。
  表示中の key と違う操作・存在しない選択肢は transport 失敗として記録し、送信しない。
  `/plan` に選択肢の action と answer（なければ label）を渡す。
- 各記録の `question_key` / `prev_question_key` は今と前の台本ターンの表示中の問い。
  `need_date` / `need_time` / `need_experience` は `date` / `time` / `experience` に揃える。
- `topic` / `answer_style` / `entrance` は集計用のメタデータで、採点には使わない。

入口28本（ja 21 / en 7）、設問別50本。設問別は values / experience / date / stay / origin / party / has_car が各5本、
time が9本、youngest が4本、peak が2本。主な答え方は tap 26本、自由文23本、保留・おまかせ20本、
説明・別条件・話題違い9本（自由文ケース内に撤回4本）。実際の入力は発話143回、tap 101回。

追加述語：`turn.not_dead_end`、`question.not_repeat_prev`、`question.key` / `question.key_not`、
`question.regex` / `question.not_regex`、`answer.questions_max`、`answer.ends_open_promise`、`question.has_free_text`。
条件の格納先が異なる出発地・価値の札・見ごろには `plan.origin`（ref 等の一致、label_regex）、
`plan.values_include`（chosen_values の包含）、`plan.peak_first` も使う。

`answer.questions_max` は返事と設問の「?」「？」で終わる文を数え、設問全文が返事に含まれる場合は二重に数えない。
`question.regex` は question.text、無ければ返事の最後の段落を見る。
`question.not_repeat_prev` は前の設問が無ければ偽、完成して次の設問が無くなれば真。
`question.has_free_text` は ChatScreen.tsx の会話中の composer が全 need_* で使えることに基づく。
QuestionCard.tsx / ValuesQuestion.tsx の free_text は補助ボタンの有無で、自由入力そのものの可否ではない。

下書き作成時の検証：`python -c` で78行の JSON・全述語名・ID の一意性・2〜5ターン・全ターンの hold と共通期待を確認済み。
`backend/tests/test_dialogue_explore61.py` の50件と既存の述語試験127件、計177件が通過。
指定の `cd backend && timeout 900 .venv/bin/pytest -q -p no:cacheprovider` は4件通過後、
既存の `test_accounts.py::test_register_returns_login_id_and_httponly_cookie` の TestClient 呼び出しで進まなくなり中断した。
この試験単独でも25秒で完了せず、faulthandler は TestClient / anyio のスレッド間待機を示した。
全体の最終収集数は6,382件（ほか10件 deselected）。全体合格と実モデルでの探索結果は未確認。
