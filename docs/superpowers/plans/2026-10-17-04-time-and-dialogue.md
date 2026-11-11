# 計画4: 出発・終了時刻と、計画中の柔軟な対話

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 出発・終了時刻を参加者の実情に合わせ（今日・明日は聞いてから組む）、プランを練っている最中の質問・要望・日付変更に、プランを壊さずに応える。

**Architecture:** `conditions` に `start_time`/`end_time` を足し、`PlanContext.bounds` を**唯一の出所**にして `verify` もそれを読む。時刻の聞き返しは `status="need_time"`＋`TimeChip`。計画中の質問は「差分の無い `plan_day`＋事実の問い」で再計算・イベント・保存を止める。プラン後の検索は2回まで。

**Tech Stack:** 既存の planning・plan_day・chat_turn。

**Spec:** 設計書 §5.2–5.3（D）

## Global Constraints

索引の共通の制約。追加（利用者の決定）：
- 出発は **9:00 以後**（「朝イチ」= 9:00）、終了は **日の入りを超えない**（17:00 と日の入りの早い方が上限）
- 今日・明日で出発時刻が無ければ **聞いてからプランを出す**。日付も無ければ日付が先（1画面に1つ。最大2往復）。今日で 9:00 を過ぎていれば「今から」が既定で聞かない
- 固定プロンプト＋ツール定義 ≤ 6,400 トークン。新しい引数の分（約 +60）は、`PLAN_DAY_SCHEMA` の `description` を削って賄う（Task 2 で測る）
- プランを組んだ後の検索は **2回まで**（search・grep の両方）

## Review Focus

1. 「14時に出る」で今日が 15時 → 出発は今（`max(now, start)`）、注記「出発を今の時刻にしました」 → Task 1 のテスト
2. 「夕方まで」が日の入り（10月中旬 17:03）より遅い 18:00 に解けても、終了は 17:03 → Task 1 のテスト
3. 終了 12:30 指定 → 午後なし・昼なし、午前だけ。`verify` が違反にしない → Task 1 のテスト
4. 質問（「元滝の駐車場は？」）のターンで LLM が空引数の `plan_day` を呼んでも、`plan` イベントが出ず snapshot が増えない → Task 4 のテスト
5. 「やっぱり明日にする」で `pinned` が消え、固定していた体験が翌日成立しなければ入らない → Task 5 のテスト

---

### Task 1: `start_time` / `end_time` と枠・検査

**Files:**
- Modify: `backend/app/schemas/plan.py`（`TimeCond(value: int | None (分), status)`、`Conditions.start_time`, `Conditions.end_time`、`PlanState.prompted_time: bool = False`）
- Modify: `backend/app/usecases/planning/context.py`（`bounds` を `start/end` 込みに：`start = max(DAY_START, c.start_time.value or DAY_START, earliest or 0)`、`end = min(day_end, c.end_time.value or day_end)`。`base_bounds = (start, max(start, LUNCH_START), max(start, LUNCH_END), end)` で、`end <= LUNCH_END` なら午後の枠は長さ0、`start >= LUNCH_START` なら午前は長さ0。`passed` は長さ0の枠を含む）
- Modify: `backend/app/usecases/planning/verify.py:148-157`（自前の 9/12/13/17 を捨て `ctx.bounds` を読む。「終了が13時より前」の違反を削除。長さ0の枠に体験があれば違反）
- Modify: `backend/app/usecases/planning/preferences.py`（`_set_condition` に `start_time`/`end_time`（値は `"HH:MM"` 文字列か分）。9:00 未満 → 9:00、終了は `day_end` で切る。変化の1行「出発を14:00にしました」）
- Modify: `backend/app/usecases/planning/render.py`（`assumptions` に `start_time`（「出発 14:00」、既定なら「9時出発として」推定印）と `end_time`（「17:03（日の入り）まで」））
- Test: `backend/tests/test_planning_time.py`（新規）、`test_planning_invariants.py` に start/end を振る格子を追加（start ∈ {9:00, 13:00, 15:00}, end ∈ {12:30, 15:00, None}）

- [ ] **Step 1: テスト** Review Focus 1–3、`bounds` の表（start 13:00 → (780,780,780,end)）、既存の `earliest` との合成、`verify` が新 bounds で既存 43,800 を通す、格子で違反0
- [ ] **Step 2: 失敗を確認**
- [ ] **Step 3: 実装**
- [ ] **Step 4: 合格を確認**（`-m slow` も）
- [ ] **Step 5: Commit** `feat(plan): 出発・終了時刻を枠と検査に通す`

### Task 2: 時刻の語句の解釈と `plan_day` の引数

**Files:**
- Modify: `backend/app/usecases/planning/dates.py`（`parse_time_text(text: str, sun: SunTimes) -> tuple[int, int] | None`：出発/終了の分。対応表：今から/いまから → 現在、朝イチ/朝一/朝から → 9:00、午前中に出る → 9:00、お昼過ぎ/昼から/午後から/午後に → 13:00、`N時(半)?`/`N:MM` → その時刻、`N時までに(戻|帰)` → 終了 N:00、夕方まで/日没まで/暗くなる前 → 終了 日の入り、夜まで → 終了 日の入り（切る）。解けなければ None）
- Modify: `backend/app/usecases/plan_day.py`（`PlanDayArgs.start_text: str | None`, `end_text: str | None`（evidence 不要、語句そのまま）。`apply_args` で `parse_time_text` → `act("start_time"/"end_time", ...)`。`PLAN_DAY_SCHEMA` に2項目、既存の `description` を短くして合計を保つ）
- Modify: `backend/app/usecases/prompts/system.py`（プラン節に「出発・終了の語句は start_text/end_text にそのまま」1行。他を削って差し引きゼロ）
- Test: `backend/tests/test_planning_time.py` 追記、`tests/test_plan_day.py` 追記、トークン数の測定スクリプト（`scratchpad/measure.py` の方法）を `backend/tests/test_prompt_budget.py` に（`transformers` が無ければ skip、上限 6,400）

- [ ] **Step 1: テスト** 対応表の各語、「14時に出て夕方まで」→ (840, sunset)、「夜まで」→ end=sunset、解けない「そのうち」→ None；`apply_args` が `start_text="午後から"` を `start_time=780 confirmed` にする；トークン ≤ 6,400
- [ ] **Step 2〜4**
- [ ] **Step 5: Commit** `feat(plan): 時刻の語句の解釈と plan_day の引数`

### Task 3: 時刻の聞き返し（`need_time`）

**Files:**
- Modify: `backend/app/schemas/plan.py`（`status` に `"need_time"`、`TimeChip(id, label, minutes)`、`PlanPayload.time_chips`）
- Modify: `backend/app/usecases/planning/engine.py`（`_needs_time(state, now)`：訪問日が今日か明日、`start_time.status in (default, unknown)`、`prompted_time == False`、今日なら `now < 9:00`。該当なら `status="need_time"`、`time_chips=[今から(今日のみ), 午後から(780), 14時(840), 15時(900)]`、`notes=["何時ごろ出発しますか？"]`、`prompted_time=True` を state に）
- Modify: `backend/app/usecases/planning/preferences.py`（chip `time:<minutes>` → `set_condition start_time`）
- Modify: `backend/app/usecases/plan_day.py`（`summarize_payload`・`plan_answer_text` に `need_time` の定型文「何時ごろ出発しますか？（今から／午後から／14時…）」、`INSTRUCTION_NEED_TIME`）
- Modify: `frontend/src/app/lib/plan.ts`（`PlanStatus` に `need_time`、`TimeChip`）、`PlanPanel.tsx`/`ChatScreen.tsx`（`date_chips` と同じ見た目で `time_chips`、chip id `time:840`）
- Test: `backend/tests/test_planning_time.py`・`test_chat_plan.py` 追記、`frontend/test/plan.test.tsx` 追記

- [ ] **Step 1: テスト** 今日 8:00・時刻なし → `need_time`；今日 10:00 → 聞かず `start=今`；明日・時刻なし → `need_time`；明後日 → 聞かず 9:00 既定・推定印；日付も時刻も無し → `need_date` が先、日付 chip 後に `need_time`；`prompted_time` 後は聞かない；chip `time:840` → start 14:00
- [ ] **Step 2〜4**（実機：「明日、子どもと」→ 時刻を聞く → 「午後から」→ プラン）
- [ ] **Step 5: Commit** `feat(plan): 出発時刻の聞き返し`

### Task 4: 計画中の質問・要望・検索回数

**Files:**
- Modify: `backend/app/usecases/chat_turn.py`（(a) `plan_day` の結果が「差分なし・条件変更なし」かつ `asks_fact_beyond_plan` → `plan` イベントを出さず、`PlanTurn.payloads` に積まない（保存も起きない）、通常の検索へ。(b) `post_plan_searches < 2`、grep も許可、2回目の後に `POST_PLAN_INSTRUCTION`。(c) 「新しい相談」の判定：`plan_day` が `date_text` を今の訪問日と別の日に解いたら組み直さず、`plan_answer_text` に「別の日の相談は新しい相談として始めると、前の予定と混ざりません」を足し、`PlanPayload.suggest_new_conversation: bool`）
- Modify: `backend/app/usecases/plan_day.py`（`Applied.changed: bool` を返す（条件・嗜好・時刻のどれかが変わったか））
- Modify: `frontend`（`suggest_new_conversation` で「新しい相談」ボタン → `POST /conversations` → 会話を切り替え）
- Test: `backend/tests/test_chat_plan.py` 追記（fake LLM）

- [ ] **Step 1: テスト** 質問ターン（空引数 plan_day＋事実の問い）→ `plan` イベント無し、snapshot 数が変わらない、答えに出典（Review Focus 4）；要望＋質問 → `plan` 1回＋検索 ≤2；検索3回目は `POST_PLAN_INSTRUCTION` で止まる；別の日の `date_text` → `suggest_new_conversation==True`、プランは変わらない
- [ ] **Step 2〜4**（実機：「元滝の駐車場は？」「午後は温泉にして。あぽん西浜は何時まで？」）
- [ ] **Step 5: Commit** `feat(chat): 計画中の質問・要望・検索回数・新しい相談の勧め`

### Task 5: 日付変更で固定を外す

**Files:**
- Modify: `backend/app/usecases/planning/preferences.py:237-`（`visit_date` が変わったら `pinned = {}`、`prompted_time = False`、変化の1行に「固定を外しました」）
- Test: `backend/tests/test_plan_followup.py`・`test_planning_time.py` 追記

- [ ] **Step 1: テスト** 固定 → 日付変更 → `pinned` 空、固定していた体験が翌日不成立なら入らない（Review Focus 5）；同じ日の時刻変更では `pinned` が残る
- [ ] **Step 2〜5** Commit `fix(plan): 日付変更で固定と時刻の聞き返しをリセット`
