# 計画11: 条件はチャットで選び、「プランを見る」は行程だけに Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 条件（日付・時間・人数と同行者・車・体力・関心）を最新の返答の下のチップとボトムシートで選べるようにし、「プランを見る」を行程だけの画面にする。

**Architecture:** backend は `/plan` の操作に `set_conditions`（複数項目を 1 回で）と関心の中立化（`"<tag>:neutral"`）を足すだけ。frontend は新しい部品に切り出す：`ConditionChips`（チャット）・`BottomSheet`（共通）・`ConditionSheet`（6 種）・`Calendar`・`PlanItinerary`（行程）・`ActivitySheet`（カードの詳細）・`NoticesSheet`（当日の注意と入れなかった体験）。既存の `PlanPanel.tsx`・`ChatScreen.tsx` はそれらを使う形に薄くする。

**Tech Stack:** FastAPI・pydantic、React 19・Tailwind（既存）、vitest。新しい依存は入れない（ボトムシートとカレンダーは自作）。

**Spec:** docs/superpowers/specs/2026-10-20-chat-conditions-design.md（モックアップ `.superpowers/mocks/mock2/index.html`、開発環境 `http://localhost:5173/mock2/`）

## Global Constraints

- 計画エンジン・判定規則・プロンプトは変えない（6,393/6,400）。API は足すだけ（既存の要求・応答の形は不変）
- 安全の情報は消さない：注意のあるカードには印、当日の注意・入れなかった体験は 1 行で存在を知らせる
- 返答の前の「◯回調べました」（ToolTrace）と折りたたみの出典は残す
- 条件チップは**最新のプランの返答にだけ**。古い返答のチップは出さない
- 日英。日本語の既存の文（チップ・前提・更新の行）は、置き換える部品以外では変えない
- 新しい npm 依存を入れない。既存のテストは、置き換えた部品の分だけ書き換える（書き換えはコミットの説明に列挙）

## Review Focus

1. 「中止」レベルの当日の注意があるプランで、行程の画面に赤系の 1 行が出る → Task 3
2. カレンダーで今日より前・60 日より先を押せない、月をまたぐ → Task 2
3. シートを閉じた（×・背景・戻る）ときは何も送らない。「これで組み直す」で 1 回だけ → Task 2
4. 関心の「苦手（避ける）」のタグはシートで選べない → Task 2（表示）・Task 1（値）
5. 聞き返し（need_date / need_time）の返答でも、聞いている項目のチップが先頭で開ける → Task 2

---

### Task 1: backend の `set_conditions` と関心の中立化

**Files:** `backend/app/schemas/plan.py`（PlanAction）、`backend/app/usecases/planning/preferences.py`、`backend/app/usecases/conversations.py`（更新の行）、`docs/04_api.md`；Test `backend/tests/test_plan_actions*.py` または `test_preferences.py`（既存に足す）

**Interfaces:**
- Produces: `PlanAction.kind` に `"set_conditions"`、`PlanAction.items: list[ConditionItem] | None`（`ConditionItem{key: str (≤40), value: str|int|bool (文字列は ≤200)}`、最大 8 件）。`apply_action` は items を順に `_set_condition` に当て、1 回だけ組み直す（呼び出し側の流れは `set_condition` と同じ）。途中の 1 件でも `ActionError` なら全体を失敗（400、状態は不変）。`change_note` は各項目の文を「・」でつないだ 1 文
- `_set_condition(..., key="interest", value="<tag>:neutral")` は、そのタグの `Interest` を `mean=0, status="confirmed"` にし `avoid` は変えない（避けるの解除はしない）。`value="<tag>"`（今まで）は今までどおり。change_note は ja「◯◯の関心を元に戻しました」/ en "Reset the interest in …"
- [ ] **Step 1 (RED)** — `set_conditions` で party_size=4・youngest=preschool を 1 回で → snapshot 1 つ・events 1 件・note は 2 項目を含む 1 文；不正な key を含むと 400 で状態不変；items 0 件・9 件以上は 422；interest neutral で平均 0；avoid のタグに neutral を当てても avoid は残る；既存の `set_condition` のテストは不変
- [ ] **Step 2** — 実装。`docs/04_api.md` に追記
- [ ] **Step 3** — `tests/test_plan*.py tests/test_preferences*.py tests/test_layering.py tests/test_prompt_budget.py`（TestClient は統括がホストで）
- [ ] **Step 4: Commit** — `feat(plan): 複数の条件を1回で変える set_conditions と関心の中立化`

---

### Task 2: チャットの条件チップと選ぶ画面

**Files:** Create `frontend/src/app/components/ConditionChips.tsx`・`BottomSheet.tsx`・`ConditionSheet.tsx`・`Calendar.tsx`；Modify `ChatScreen.tsx`（最新のプランの返答の下に ConditionChips、今の日付・時刻チップの表示を置き換え）、`lib/plan.ts`（`set_conditions` の型）、`lib/i18n.ts`；Test `frontend/test/conditions.test.tsx`（新）＋置き換えた既存テスト

**Interfaces:**
- Consumes: Task 1 の `{kind:"set_conditions", items}`（Task 1 と並行なので型だけ先に足し、テストは fetch のモックで）
- Produces: `ConditionChips({ plan, disabled, onAction })`（plan の `assumptions` から値と推定を読む。`need_date` なら 📅 を先頭・強調、`need_time` なら 🕙）；`BottomSheet({ open, title, onClose, children })`（背景・×・Esc で閉じる、`role="dialog"`、`aria-modal`、フォーカスを閉じ込める）；`Calendar({ value, min, max, onSelect })`（月送り、`min` 未満・`max` 超は `aria-disabled`）
- [ ] **Step 1 (RED)** — チップ 6 つの表示と推定の点線（`data-estimated`）；最新の返答だけ；need_date で 📅 が先頭；日付シート：近道と、カレンダーで 10/25 → `set_condition visit_date 2026-10-25`、過去・61 日目は押せない、月送り；時間シート：出発 13:00・終了 16:00 → `set_conditions [start_time 780, end_time 960]`；人数・同行者：4 人・未就学・ペット → `set_conditions`（3 件）；車・体力：1 件の `set_condition`；関心：温泉を付け、滝を外す → `set_conditions [interest onsen, interest water:neutral]`、避けるのタグは「苦手」で無効；閉じれば何も送らない；日英
- [ ] **Step 2** — 実装（スタイルは既存の Tailwind・色に合わせる。mock2 の見た目）
- [ ] **Step 3** — `cd frontend && npm run typecheck && npm run lint && npm test -s && npm run build`
- [ ] **Step 4: Commit** — `feat(chat): 条件をチャットのチップと下から出る画面で選ぶ`

---

### Task 3: 「プランを見る」を行程だけに

**Files:** Create `frontend/src/app/components/PlanItinerary.tsx`・`ActivitySheet.tsx`・`NoticesSheet.tsx`；Modify `PlanPanel.tsx`（行程・地図のタブはそのまま、行程の中身を PlanItinerary に。条件の一覧・長い天気の文・カードの中の注意／リンク／ボタンを出さない）；Test `frontend/test/itinerary.test.tsx`（新）＋置き換えた既存テスト

**Interfaces:**
- Consumes: Task 2 の `BottomSheet`
- Produces: `PlanItinerary({ plan, onAction })`：見出し（日付・地域）、天気の 1 行（☂ 雨の日版 / ☀ 晴れの日版＋降水確率）、注意の 1 行（`day_checks`＋`excluded` の件数。中止レベルがあれば強調。0 件なら出さない）、カード（番号・名前・時間・理由 1 行・注意の印）、昼食の行。カードを押す → `ActivitySheet`（時間・所要・タグ・注意の全文・公式リンク・Google マップ・固定する／外す（外すの理由の選択は今の部品））
- [ ] **Step 1 (RED)** — 行程の画面に条件の一覧が無い；カードに名前・時間・理由・注意の印；カードを押すと詳細に注意の全文・リンク・固定／外す、外す → 理由 → `remove` 要求；注意の 1 行の件数と、中止レベルの強調；0 件で行なし；地図のタブ・ルートの操作は今のまま；パソコン幅の右の欄も同じ中身；日英
- [ ] **Step 2** — 実装
- [ ] **Step 3** — frontend の全チェック
- [ ] **Step 4: Commit** — `feat(plan): プランを見るを行程だけにし、詳細はカードを押して開く`

---

### Task 4: 実機の確認・回帰・文書

- [ ] **Step 1** — `docker compose build -q backend frontend && docker compose up -d --no-deps backend frontend`
- [ ] **Step 2: Playwright**（390×844、日英）— プランを組む → チップ → 日付のカレンダーで 10/25 → 人数を 4 人 → 関心に温泉 → 更新の行 → プランを見る（行程だけ）→ カードを押して詳細と注意 → 外す（理由）→ 当日の注意の 1 行を押して一覧。パソコン幅（1280×800）で 1 回。スクリーンショットを報告に
- [ ] **Step 3: 回帰** — backend 全体・`-m slow`・prompt 6,393、frontend 全体、対話の台本 80 件 ×1（`--runs 1`）
- [ ] **Step 4: 文書** — docs/21 §21.13（作ったもの、判断、スクリーンショットの表、結果）、CHANGELOG、docs/22 の前日の一通しにチップの操作を 1 行
- [ ] **Step 5: Commit** — `docs: 計画11（条件はチャットで、行程だけの画面）の記録と確認`
