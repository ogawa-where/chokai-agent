# 計画15: 嗜好に結びついた理由 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** カードの理由を「好みに合う理由」＋「この日・この枠に置いた理由」の 2 句で組み、詳細に合っている条件の印を出す。本人の言葉を引く。

**Architecture:** backend `render.reason_for` を 2 句の組み立てに置き換え、`Reason` に `clauses`・`fits`・`codes` を足す（`text` は全文）。`Interest.evidence` を足して関心の反映時に保存。frontend はカードに `clauses[0]`、詳細に全文と `fits`。

**Tech Stack:** FastAPI・pydantic、React 19、vitest。新しい依存は入れない。

**Spec:** docs/superpowers/specs/2026-10-21-preference-reasons-design.md

## Global Constraints

- 計画エンジン・点数・判定・固定プロンプトは不変。API は足すだけ（`Reason.text` の文は変わる＝意図した変更）
- 材料は判定の結果だけ。推定は言い切らない。本人の言葉は発話にある語句だけ
- 既存テストの文言の期待値・golden ハッシュの更新はコミットの説明に列挙
- 日英

## Review Focus

1. 屋外の体験に「屋内」、体力の不一致など、判定と食い違う句 → Task 1 のテストで条件ごとに固定
2. `evidence` に発話に無い語句が入る → Task 1（`evidence_ok`）
3. 雨の日版で全カードが同じ文になる → Task 1
4. カードが長くなる／詳細に印が出ない → Task 2
5. 対話の台本が理由の文言で落ちる → Task 3（期待値の更新を列挙）

---

### Task 1: backend（Codex）

**Files:** Modify `backend/app/schemas/plan.py`（`Reason.clauses/fits/codes`、`code` に `none`、`Interest.evidence`）、`backend/app/usecases/planning/render.py`（`reason_for`）、`backend/app/usecases/i18n.py`（句の文）、`backend/app/usecases/plan_day.py`（`Interest.evidence` の保存）、`docs/04_api.md`（統括が反映）；Test `backend/tests/test_reasons.py`（新）＋既存の期待値
- [ ] **Step 1 (RED)** — 設計書 §2-1 の各行を 1 ケースずつ（日英）。既存の `reason` の文を見るテストは列挙して更新
- [ ] **Step 2** — 実装。golden の更新
- [ ] **Step 3** — `pytest tests/test_reasons.py tests/test_planning_engine.py tests/test_plan_day.py tests/test_chat_plan.py tests/test_english_plan.py tests/test_dialogue_l1.py tests/test_layering.py tests/test_prompt_budget.py`
- [ ] **Step 4: Commit**（統括）

### Task 2: frontend（Codex）

**Files:** Modify `frontend/src/app/lib/plan.ts`（`Reason` 型）、`PlanItinerary.tsx`（カードは `clauses[0] ?? text`）、`ActivitySheet.tsx`（全文と `fits` の印）、`lib/i18n.ts`；Test `frontend/test/itinerary.test.tsx`・fixtures
- [ ] **Step 1 (RED)** — カードは主句だけ、詳細に全文と印、`clauses` が無い古い応答でも `text` で動く、日英
- [ ] **Step 2** — 実装 → **Step 3** — frontend の全チェック → **Step 4: Commit**（統括）

### Task 3: 実機・回帰・文書（統括）

- [ ] build・up → Playwright（日英）→ 回帰（backend 全体・slow・prompt、frontend、台本 80）→ docs/21 §21.18・CHANGELOG・docs/04 → Commit・push
