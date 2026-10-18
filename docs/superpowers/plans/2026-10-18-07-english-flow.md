# 計画7: 英語フローの補強 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 英語の一言「I want to go on a trip tomorrow, please make a plan」から、時刻の聞き返し・要望・質問・別の日の勧めまで、日本語と同じ挙動で通す（録画の台本 §6）。

**Architecture:** 英語の語句表を日本語と同じ関数に足す（`planning/dates.py` の日付・時刻、`plan_day.py` の質問・合図・提案）。英語は NFKC 小文字化した文字列に単語境界つきの正規表現で先に照合し、残りを日本語の規則に渡す。解けなかった日付・時刻の語句は `Applied.hints`（`warnings` とは別）で1行伝える。プロンプト・ツール定義・`chat_turn.py` の検索経路は変えない。

**Tech Stack:** 既存の Python 正規表現（`re`）、pytest、fake LLM（`tests/test_chat_plan.py`）、Playwright（コンテナ内）。

**Spec:** docs/superpowers/specs/2026-10-18-english-flow-design.md

## Global Constraints

- 固定プロンプト＋ツール定義は増やさない（6,393/6,400 トークン。`tests/test_prompt_budget.py` が守る）
- 日本語の解釈・出力は変えない：`tests/test_english_plan.py` の golden、`test_planning_dates.py`・`test_planning_time.py`・`test_plan_day.py` の既存ケースはそのまま通る
- `PlanContext` に言語を入れない。`plan()` は純粋関数のまま
- 英語の表は日本語の表と**同じ関数**で読む（入口を分けない）。英語の照合は単語境界（`\b`）で、空白を潰す `_normalize` の**前**に行う
- 英語の判定は決定的な正規表現。LLM に判断させない
- 時間帯は日本時間のまま
- レイヤ規則（`tests/test_layering.py`）はそのまま

## Review Focus

1. "2 pm" が 2:00 にならない。"by 4 pm" は終了であり出発ではない → Task 2 のテスト
2. "Make the afternoon an onsen." は要望のまま（質問にならない）。"What time does Apon Nishihama close?" は質問 → Task 3 のテスト
3. 日本語の「14:00まで」「2時から」は英語の規則を足しても同じ値 → Task 2 のテスト（既存の `test_parse_time_text_table` 全件＋この2件）
4. "noon" が "afternoon" に、"now" が "know" に、"sun" が "sunset" に当たらない（単語境界） → Task 2 のテスト
5. LLM が `date_text="tomorrow"` を渡しても渡さなくても、プラン未表示なら明日に解ける（`resolve_date` は `find_date_phrases` の語句と一致するときだけ `date_text` を採る） → Task 1 と Task 5 のテスト

---

### Task 1: 英語の日付の語句

**Files:**
- Modify: `backend/app/usecases/planning/dates.py:150-260`（`_VAGUE`, `_WEEKDAY`, `_REL`, `find_date_phrases`, `parse_date_text`）, `:276-330`（`find_period`）
- Test: `backend/tests/test_planning_dates.py`

**Interfaces（Produces）:**
```python
# 既存の形のまま。英語の語句も (語句, 日付|None) で返る
def find_date_phrases(text: str | None, today: Date) -> list[tuple[str, Date | None]]
def parse_date_text(text: str | None, today: Date) -> Date | None
def find_period(text: str | None, today: Date) -> Period | None
# 新規（Task 4 が使う）
def looks_like_datetime(text: str | None) -> bool   # 日付・時刻らしい語（英: 数字+am/pm・:MM・o'clock、曜日名、month 名、today/tomorrow/weekend、25th；日: N時・N月N日・曜日・N日）があるか
```

- [ ] **Step 1: 失敗するテストを書く**（`test_planning_dates.py` の `test_parse_date_text` の parametrize に追記。相対語は today=2026-10-18(日)、曜日・週末は today=2026-10-20(火) で、日本語の「今度の土曜」=10/24・「来週の土曜」=10/31 と同じ値になることを固定）

```python
("tomorrow", "2026-10-18", "2026-10-19"), ("Tomorrow.", "2026-10-18", "2026-10-19"),
("the day after tomorrow", "2026-10-18", "2026-10-20"), ("today", "2026-10-18", "2026-10-18"),
("tonight", "2026-10-18", "2026-10-18"),
("this Saturday", "2026-10-20", "2026-10-24"), ("on Saturday", "2026-10-20", "2026-10-24"), ("Saturday", "2026-10-20", "2026-10-24"),
("next Saturday", "2026-10-20", "2026-10-31"),   # = 「来週の土曜」（_WEEKDAY の 来週 と同じ計算）
("this weekend", "2026-10-20", "2026-10-24"), ("the weekend", "2026-10-20", "2026-10-24"),
("in 3 days", "2026-10-18", "2026-10-21"), ("Oct 25", "2026-10-18", "2026-10-25"),
("October 25", "2026-10-18", "2026-10-25"), ("Oct. 25th", "2026-10-18", "2026-10-25"),
("25 Oct", "2026-10-18", "2026-10-25"), ("10/25", "2026-10-18", "2026-10-25"),
("2026-10-25", "2026-10-18", "2026-10-25"), ("Jan 5", "2026-10-18", "2027-01-05"),
("I want to go on a trip tomorrow, please make a plan.", "2026-10-18", "2026-10-19"),
```
`test_parse_date_text_unresolvable` に `"25th"`, `"the 25th"`, `"late October"`, `"next week"`, `"someday"` を追記（None）。
`test_find_date_phrases_english`（新規）：`"tomorrow or Saturday"` → 語句2件で日付がそれぞれ 10/19・10/24；`"tomorrow"` の語句が `resolve_date("tomorrow", "I want to go tomorrow", today)` で採られる（`plan_day.resolve_date` を呼ぶ）。
`test_find_period_english`（新規）：`"late October"` → 10/21〜10/31 の Period、`"next week"` → 来週の月〜日、`"this weekend"` → None（日付であり期間ではない）。
`test_looks_like_datetime`（新規）：True: `"from 2 pm"`, `"Saturday?"`, `"Oct 25"`, `"the 25th"`, `"in 2 days"`, `"14時"`, `"25日"`；False: `"We're 3 people"`, `"onsen"`, `"I know the way"`, `"2"`（裸の数字だけは日付・時刻らしくない）。
`test_japanese_dates_unchanged`：既存 parametrize 全件が通る（追加の assert なし。既存で足りる）。

- [ ] **Step 2: 失敗を確認** Run: `cd backend && .venv/bin/python -m pytest tests/test_planning_dates.py -q` Expected: 新規ケースが FAIL（English → None）
- [ ] **Step 3: 実装** `dates.py`：英語の照合を `_normalize` の前に、小文字化した NFKC 文字列へ単語境界つきで行い、見つけた語句を「＿」で潰してから日本語の規則へ渡す。相対語 `_REL_EN`（today/tonight→0, tomorrow→1, the day after tomorrow→2, this weekend|the weekend→次の土曜, in N days）、曜日 `_WEEKDAY_EN`（(this|next|on)? + 曜日名/略）、絶対 `_MD_EN`（month名 d(st|nd|rd|th)? / d month名 / ISO）。`_VAGUE` に英語（late|early|mid + month名, next week, this week, this month, next month, the 25th）。`find_period` に late/early/mid + month → 下旬/上旬/中旬、next|this week、this|next month。`looks_like_datetime` を追加。
- [ ] **Step 4: 合格を確認** Run: 同上＋`tests/test_plan_day.py -q` Expected: PASS、既存ケース不変
- [ ] **Step 5: Commit** `git commit -m "feat(i18n): 英語の日付の語句を解く"`

### Task 2: 英語の時刻の語句

**Files:**
- Modify: `backend/app/usecases/planning/dates.py:394-470`（`parse_time_text`, `_CLOCK`, `_START_WORDS`, `_END_WORDS`, `_END_AFTER`）
- Test: `backend/tests/test_planning_time.py`（`test_parse_time_text_table` の parametrize に追記）

**Interfaces:** `parse_time_text(text, sun) -> (start, end) | None` は不変。`NOW = -1` は共通。

- [ ] **Step 1: 失敗するテストを書く**（sun.sunset=1018 の日で）

```python
("from 2 pm", (840, None)), ("From 2 pm.", (840, None)), ("at 2pm", (840, None)), ("2 pm", (840, None)),
("2:30 pm", (870, None)), ("14:00", (840, None)), ("9 o'clock", (540, None)), ("from 9 am", (540, None)),
("from 2", (840, None)),            # 手がかり語あり・am/pm なしの 1〜6 は午後
("by 4 pm", (None, 960)), ("until 4 pm", (None, 960)), ("back by 4", (None, 960)), ("be back at 3 pm", (None, 900)),
("from 9 am to 3 pm", (540, 900)), ("9 am - 3 pm", (540, 900)), ("between 1 and 4 pm", (780, 960)),
("now", (NOW, None)), ("right now", (NOW, None)), ("this morning", (540, None)), ("this afternoon", (780, None)),
("after lunch", (780, None)), ("from noon", (720, None)), ("until sunset", (None, 1018)), ("before dark", (None, 1018)),
("till evening", (None, 1018)), ("from 2 pm until sunset", (840, 1018)),
("2", None), ("We're 3 people", None), ("in 2 days", None), ("Oct 25", None),   # 目印なし
("I know the way", None), ("the sunset is nice", None),                         # now/sun の部分一致なし
("14:00まで", (None, 840)), ("2時から", (840, None)),                            # 日本語は不変
```

- [ ] **Step 2: 失敗を確認** Run: `cd backend && .venv/bin/python -m pytest tests/test_planning_time.py -q -k parse_time_text` Expected: 英語ケース FAIL
- [ ] **Step 3: 実装** `parse_time_text`：NFKC 小文字化した原文に対し、英語の時刻 `_CLOCK_EN = r"\b(?:(from|at|starting at|start at|leave at|depart at|by|until|till|back by|return by|finish by|be back at|between|and|to)\s+)?(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?|o'clock)?\b"` を走らせ、目印（am/pm・`:MM`・o'clock・手がかり語）の無い一致は捨てる。終了の手がかり語（by/until/till/back by/return by/finish by/be back at）→ 終了、それ以外→出発。範囲（to / - / between…and）は左を出発・右を終了、右に pm があれば左も pm。語句 `_START_WORDS_EN`（now|right now→NOW, this morning|in the morning|early→540, this afternoon|in the afternoon|after lunch|from noon→780）、`_END_WORDS_EN`（until|till|before + sunset|dark|evening|night→日の入り）、`noon|midday`→720。一致部分を「＿」で潰してから、既存の日本語の処理へ渡す。
- [ ] **Step 4: 合格を確認** Run: `tests/test_planning_time.py -q` Expected: PASS（既存ケース全件含む）
- [ ] **Step 5: Commit** `git commit -m "feat(i18n): 英語の時刻の語句を解く"`

### Task 3: 英語の質問・別の日・日付の提案の合図

**Files:**
- Modify: `backend/app/usecases/plan_day.py:1253-1295`（`FACT_WORDS`, `_QUESTION`, `_OTHER_DAY_CUE`, `_ADDITIVE_CUE`, `wants_another_plan`, `asks_about_shown_plan`, `asks_fact_beyond_plan`）, `:848-866`（`_DATE_PROPOSAL`, `_BARE_DATE_TAIL`, `_proposes_date`）
- Verify only: `backend/app/usecases/chat_turn.py:1620`（`strip_plan_narration` は `FACT_WORDS` を共用。英語の語が増えても日本語の答えの整形が変わらないことをテストで固定）
- Test: `backend/tests/test_plan_day.py`

**Interfaces:** 関数名・引数は不変。`FACT_WORDS` は英語を含む1つの正規表現のまま（`chat_turn` が import）。

- [ ] **Step 1: 失敗するテストを書く**（`test_plan_day.py` に parametrize で追記）

```python
# asks_fact_beyond_plan
True: "What time does Apon Nishihama close?", "Is there parking at Mototaki?", "How much is the admission?",
      "When does the visitor center open", "Do they have a restroom?", "Could you tell me the phone number?"
False: "Make the afternoon an onsen.", "I want to go to an onsen in the afternoon", "Please add a waterfall",
       "I'd prefer something easier", "Replace the morning with Shishigahana"
# wants_another_plan(text, date_changed)
True: ("Could you also make a plan for Sunday?", True), ("another day as well", False), ("one more day please", False),
      ("a plan for a different day too", False)
False: ("Actually, let's make it Sunday", True), ("Sunday instead", True), ("I also want an onsen", False)
# _proposes_date(text, today)
True: "How about tomorrow?", "Can we change it to Sunday?", "Is tomorrow OK?", "Let's make it Saturday", "Sunday?", "Switch to Oct 25"
False: "Is tomorrow sunny?", "Will it rain on Sunday?"
# asks_about_shown_plan
True: "Is tomorrow sunny?", "What time does it close?"  False: "Make the afternoon an onsen."
# strip_plan_narration unchanged for Japanese (existing cases) and an English sentence with a fact word is kept
```

- [ ] **Step 2: 失敗を確認** Run: `cd backend && .venv/bin/python -m pytest tests/test_plan_day.py -q -k "fact or another or proposes or shown"` Expected: 英語ケース FAIL
- [ ] **Step 3: 実装** 設計書 §4.3–4.4 の語を各正規表現に `|` で足す（英語側は `(?i)` と `\b`）。`_QUESTION` の英語は文頭・句頭の疑問語（`^\s*(what|when|where|which|how|is there|are there|do they|does it|can i|can we|could you|should|tell me|let me know)\b` または `\?`）に限る。`_proposes_date` の英語は、英語の日付の語句（Task 1 の `find_date_phrases`）があり `_DATE_PROPOSAL_EN` に当たるか、日付の語句だけの発話（`Sunday?`）のとき True。
- [ ] **Step 4: 合格を確認** Run: `tests/test_plan_day.py tests/test_chat_plan.py tests/test_turn_check.py -q` Expected: PASS
- [ ] **Step 5: Commit** `git commit -m "feat(i18n): 英語の質問・別の日・日付の提案の合図"`

### Task 4: 解けなかった日付・時刻の語句を1行で伝える（§4.6）

**Files:**
- Modify: `backend/app/usecases/plan_day.py:238-246`（`Applied.hints: list[str]` を追加。`warnings` とは別）, `:540-580`（`apply_args`：`date_from_text`/`time_from_text` で本文を読んだのに日付も時刻も期間も解けず、`looks_like_datetime(user_text)` が True なら `hints` に `tr("answer.unparsed_datetime", lang)`）, `:800`（質問ターンの判定は `warnings` のみ見る：`hints` は見ない）, `:829`（notes の先頭に `warnings`、次に `hints`）, `plan_answer_text`（`hints` を答えに1行足す）
- Modify: `backend/app/usecases/i18n.py`（key `answer.unparsed_datetime`：ja「日付や時刻の語句を読み取れませんでした。チップを押すか『明日』『14時から』のように書いてください」/ en "I couldn't read the date or time in your message. Please tap a chip or write it like 'tomorrow' or 'from 2 pm'."）
- Test: `backend/tests/test_plan_day.py`, `backend/tests/test_english_plan.py`

**Interfaces（Produces）:** `Applied.hints: list[str]`；`PlanPayload.notes` に hint が入る（新フィールドなし）。

- [ ] **Step 1: 失敗するテストを書く**
  - `run_plan_day` でプラン未表示・`date_text=None`・発話 `"Let's go on the 25th"`（英語, lang=en）→ `need_date`、`p.notes` に en の hint が含まれ、`plan_answer_text` にも含まれる。
  - 聞き返し中（need_time の payload あり）・発話 `"2"` → `need_time` のまま、hint あり；発話 `"From 2 pm"` → hint なし、start 840。
  - 表示中のプラン（status ok）・発話 `"We'll be back by 4 pm"`（`end_text` なし）→ hint **なし**（本文を読まない状態）、質問ターンの判定は従来どおり。
  - `"late October"`（期間のチップになる）→ hint なし。
  - 日本語：プラン未表示・`"２５日に行きたい"` → hint（ja 文面）；golden テストは不変。
  - `test_i18n` の key 対称性が通る。
- [ ] **Step 2: 失敗を確認** Run: `cd backend && .venv/bin/python -m pytest tests/test_plan_day.py -q -k unparsed` Expected: FAIL（hints 未定義）
- [ ] **Step 3: 実装**（上の Files のとおり）
- [ ] **Step 4: 合格を確認** Run: `tests/test_plan_day.py tests/test_english_plan.py tests/test_i18n.py tests/test_chat_plan.py -q` Expected: PASS、golden 不変
- [ ] **Step 5: Commit** `git commit -m "feat(i18n): 解けなかった日付・時刻の語句を1行で伝える"`

### Task 5: 英語の一連の統合テスト（fake LLM）

**Files:**
- Test: `backend/tests/test_chat_plan.py`（既存の fake LLM harness と plan 1 の `tests/test_chat_prompt_context.py` の `stream_chat_turn(plan_state=, plan_payload=)` の使い方を流用）

**Interfaces:** 変更なし。`/chat` の保存契約（plan イベント→snapshot、質問ターンは保存なし）は plan 1・4 のまま。

- [ ] **Step 1: テストを書く** `test_english_script_end_to_end`：user lang=en、today=2026-10-18 10:00、fake LLM が各ターンで渡す引数は次のとおり（LLM は語句をそのまま渡す）：
  1. "I want to go on a trip tomorrow, please make a plan." → `plan_day(date_text="tomorrow")` → `need_time`、`time_chips` 4件が英語（"From 9 am" …）
  2. "From 2 pm." → `plan_day(start_text="From 2 pm")` → status ok、start 840、英語の assumptions
  3. "Make the afternoon an onsen." → `plan_day(interest_changes=[onsen like strong …])` → 組み直し、`plan` イベント1回、質問ターンでない
  4. "What time does Apon Nishihama close?" → `plan_day({})`（空）→ 質問ターン：`plan` イベントなし、検索1回、答えに出典
  5. "Could you also make a plan for Sunday?" → `plan_day(date_text="Sunday")` → `suggest_new_conversation=True`、プラン不変、保存なし
  加えて `test_english_script_without_llm_args`：1 と 2 で LLM が引数を渡さなかった場合（`plan_day({})`）でも本文から同じ結果になる（Review Focus 5）。
- [ ] **Step 2: 失敗を確認** Run: `cd backend && .venv/bin/python -m pytest tests/test_chat_plan.py -q -k english_script` Expected: Task 1–4 が入っていれば PASS。FAIL なら原因を該当 Task に戻す（このタスクでは harness の不備のみ直す）
- [ ] **Step 3: 全体** Run: `cd backend && .venv/bin/python -m pytest -q && .venv/bin/python -m pytest tests/test_prompt_budget.py -q -s` Expected: 0 fail、6393
- [ ] **Step 4: Commit** `git commit -m "test(i18n): 英語の一連（台本 §6）の統合テスト"`

### Task 6: 通しの確認・回帰・文書

**Files:**
- Modify: `docs/21_stage2_design.md`（§21.7「英語フローの補強（計画7）」を追加、§21.6 の英語の制限一覧を更新）, `docs/04_api.md`（`date_text`/`start_text` の説明に英語の例 "tomorrow" / "from 2 pm" を1つずつ）, `CHANGELOG`（あれば）
- Verify: Playwright（コンテナ内、390×844、lang=en）で設計書 §6 の台本を順に通し、スクリーンショットを読む；日本語の §9 の短い再確認；評価の回帰

- [ ] **Step 1: スタックの再ビルド** `docker compose build -q backend frontend && docker compose up -d --no-deps backend frontend`（vllm・postgres・osrm は触らない）
- [ ] **Step 2: 英語の台本を Playwright で通す**（方法は `.superpowers/sdd/_archive/2026-10-17-02-accounts-ui/task-5-context.md` と `_archive/2026-10-17-05-route/task-4-report.md` の localhost プロキシの手順）。各ステップの結果（need_time／プラン／組み直し／質問・出典／勧め）と LLM の答えの言語を表に記録。崩れや誤動作が小さければ直す（コード）、大きければ記録して裁定を仰ぐ
- [ ] **Step 3: 日本語の再確認** 「今度の土曜、子どもと」→ 聞き返し → 「午後から」→ プラン → 「元滝の駐車場は？」（質問）の4手が従来どおり
- [ ] **Step 4: 回帰** backend 全件・`-m slow`・frontend 全件；64問・46問（`eval/e2e_runner.py`、run-name `en7-64` / `en7-46`、コンテナ内で実行）を基準（64/64；46問 E1 0.964 以上・E3 0.83・E4 1.00・E5 1.00）と比較。後退があれば id を記録し、プロンプトは変えない
- [ ] **Step 5: 文書** 上の Files のとおり。§21.6 の「英語の日付・時刻は解かない」「英語の要望＋質問で答えない」「別の日の合図は日本語のみ」を §21.7 で撤回し、残る制限（データの文は日本語のまま、同行者の抽出の揺れ、"this afternoon" の初手が LLM 依存）を明記
- [ ] **Step 6: Commit** `git commit -m "docs: 計画7（英語フローの補強）の記録と英語の通し確認"`
