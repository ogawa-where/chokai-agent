# 計画12: プランの「どう組んだか」 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** プランを組んだ返答の前のトレースに、組んだ理由（天気・安全・条件・関心と地域・入れなかった体験・並べ方）を最大 6 行で出す。

**Architecture:** backend は `AssembleResult`・`PlanContext`・`PlanState` から `render.decisions()` で文を作り、`PlanPayload.decisions`（足すだけ）に載せる。frontend は `onPlan` で受けた `decisions` を `plan_day` のトレースの行に持たせ、その下に並べる。見出しはプランのターンだけ「どう組んだか」。

**Tech Stack:** FastAPI・pydantic、React 19、vitest。新しい依存は入れない。

**Spec:** docs/superpowers/specs/2026-10-21-plan-decisions-design.md

## Global Constraints

- 計画エンジン・判定規則・プロンプトは変えない（6,393/6,400）。API は足すだけ（既存の要求・応答の形と既存テストの期待値は不変）
- 行は最大 6。数値の重みは出さない。文は判定の結果から作る（推測しない）
- 日英。文は backend（組んだときの利用者の言語）、絵文字は frontend
- 聞き返し（need_date・need_time・day_over）では `decisions` は空

## Review Focus

1. 雨の日版なのに「晴れの日版で組みます」のような食い違い → Task 1 のテストでモードごとに固定
2. 8日以上先・取得失敗で落ちない（`weather is None`・`forecast None`） → Task 1
3. `plan` イベントが `tool_end` より先に届いても、あとに届いても行が付く → Task 2
4. 畳んだあと（履歴の表示）でも行が残る → Task 2
5. 対話の台本 80 件が不変（API は足すだけ） → Task 3

---

### Task 1: backend `render.decisions` と `PlanPayload.decisions`

**Files:** Modify `backend/app/schemas/plan.py`（`Decision{key: str, text: str}`、`PlanPayload.decisions: list[Decision] = []`）、`backend/app/usecases/planning/render.py`（`decisions()`）、`backend/app/usecases/planning/engine.py`（`status="ok"` の `PlanPayload` に `decisions=`）、`backend/app/usecases/i18n.py`（文）、`docs/04_api.md`；Test `backend/tests/test_planning_decisions.py`（新）

**Interfaces:**
- Produces: `render.decisions(res: AssembleResult, ctx: PlanContext, state: PlanState, weather: WeatherSummary, excluded: list[Excluded], slots: list[Slot], lang) -> list[Decision]`。key の順：weather・safety・conditions・area・excluded（0 件なら無し）・placed。文は設計書 §2 の例文
- [ ] **Step 1 (RED)** — `planning_fakes` と既存の `test_planning_engine.py` の組み方で：雨の予報 → weather の文に「雨の日版で組みます」、晴れ → 「晴れの日版」、`weather_mode="rain"` → 「指示どおり」、8日以上先 → 「予報がまだ無いので」、`weather=None` → 「取得できなかった」；山が好きで effort normal → conditions に「登山は入れません」；固定あり → area に「固定した体験のある」；`excluded_areas` → 「◯◯を除いて」；excluded の文が 2 つまで；placed の文の件数・時刻・昼食；組めない → 「見つかりませんでした」；英語；need_date では `decisions == []`
- [ ] **Step 2** — 実装。`docs/04_api.md` に `decisions` を追記
- [ ] **Step 3** — `pytest tests/test_planning_decisions.py tests/test_planning_engine.py tests/test_plan_day.py tests/test_layering.py tests/test_prompt_budget.py`（純粋なテストのみ。TestClient は統括がホストで）
- [ ] **Step 4: Commit**（統括が行う）

---

### Task 2: frontend トレースの行

**Files:** Modify `frontend/src/app/lib/plan.ts`（`Decision`、`PlanPayload.decisions?: Decision[]`）、`frontend/src/app/components/ToolTrace.tsx`（`ToolTraceEntry.decisions?`、`plan_day` の行の下に子の行、見出し）、`frontend/src/app/components/ChatScreen.tsx`（`onPlan` で `decisions` を `plan_day` の行へ。`plan_day` の行がまだ無ければ次の `tool_start(plan_day)` か `tool_end` で付ける）、`frontend/src/app/lib/i18n.ts`（`trace.summary_plan`）；Test `frontend/test/tooltrace.test.tsx`・`chatscreen.test.tsx`（足す）、`test/fixtures/plan_ok.json` に `decisions` を足す

**Interfaces:**
- Consumes: Task 1 の `decisions: [{key, text}]`（並行なので型だけ先に。テストは fixture で）
- Produces: 子の行 `data-testid="tool-trace-decision"`、`data-key`。絵文字：weather 🗓・safety ⚠・conditions 👪・area ♨・excluded 🚫・placed ✓
- [ ] **Step 1 (RED)** — `plan_day` の行の下に 6 行、key ごとの絵文字；`onPlan` が `tool_end` より前でも後でも付く；畳んだあとも残る；見出しは plan_day があれば「どう組んだか」/ "How I built it"、無ければ「どう調べたか」；`decisions` が無い古い応答でも壊れない
- [ ] **Step 2** — 実装（子の行は `ml-6`、字は親と同じ 13px、色は muted）
- [ ] **Step 3** — `cd frontend && npm run typecheck && npm run lint && npm test -s && npm run build`
- [ ] **Step 4: Commit**（統括が行う）

---

### Task 3: 実機の確認・回帰・文書（統括）

- [ ] **Step 1** — `docker compose build -q backend frontend && docker compose up -d --no-deps backend frontend`
- [ ] **Step 2: Playwright**（390×844、日英）— 「明日、子どもと滝を見に行きたい。10時から」→ トレースを開いて 6 行 → 📅 で 30 日先 → 「予報がまだ無いので」の行 → 「晴れの日版」チップ → 「指示どおり」の行。スクリーンショットを報告に
- [ ] **Step 3: 回帰** — backend 全体・`-m slow`・prompt 6,393、frontend 全体、対話の台本 80 件 ×1
- [ ] **Step 4: 文書** — docs/21 §21.15、CHANGELOG、docs/06（トレースの節に 1 行）
- [ ] **Step 5: Commit・push**
