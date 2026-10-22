# 見た目の刷新「森と湧水」＋思考中の「ブナの木」（計画17） 実装計画

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 配色・字体・部品の見た目を自然・緑ベースの「森と湧水」に置き換え、思考中の表示を Canvas の「ブナの木」にする。機能・文言・`data-testid`・API は不変。

**Architecture:** 見た目は CSS トークン（`theme.css`・`dark.css`・`fonts.css`）と `plan.css`・部品の className の置き換えだけで実現する（React の構造・状態は触らない）。
ブナの木は新しい部品 `BeechThinking.tsx`（Canvas 2D、props `status`・`reducedMotion`）で、`ChatScreen` の既存の思考中ブロックの中に置き、状態は既存の SSE ハンドラ
（`onToolStart`/`onToken`/`onDone`）から 1 か所のアダプタで決める。

**Tech Stack:** React 18 + TypeScript + Tailwind v4（`@theme` でトークンを参照）、vitest + testing-library（jsdom：Canvas は `HTMLCanvasElement.prototype.getContext` をスタブ）、Playwright（実機）。

**Spec:** `docs/superpowers/specs/2026-10-23-visual-design-design.md`（§3 トークン表、§4 字体、§5 部品表、§6 テストの置き換え、§9 ブナの木）。引き継ぎ：`docs/handoff/chokai-forest/`。

## Global Constraints

- 機能・レイアウトの並び・文言・`data-testid`・`aria-label`・API・backend は変えない。既存の部品テストは文言と testid に依存しているので通ったままにする。
- トークンの値は設計書 §3 の表のとおり（名前は既存のまま）。`--primary #3F6E46` は地 `#EEF1E8` と card `#FFFFFF` の上で対比 ≥ 4.5。
  `--accent-amber #D99A2B` は文字色に使わない（文字は `--accent-amber-text #8A5E12`）。
- 旧 Claude 風パレット `#faf9f5 #f5f0e8 #efe9de #e8e0d2 #cc785c #a9583e #e6dfd8 #ece9e3` を `frontend/src` に残さない。
- 字体：本文 `"BIZ UDPGothic", "Noto Sans JP", …`、見出し `"Noto Serif JP", …`。Cormorant Garamond・Inter の読み込みをやめる。
- 影（`box-shadow`）を部品に使わない（引き出しの背景の半透明は可）。角丸：カード 8px・チップ 6px・入力欄 10px・ボタン 8px・シート上端 12px。
- 390px で横スクロールなし。`prefers-reduced-motion` を尊重。
- コミットの末尾：`Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>` と `Claude-Session: https://claude.ai/code/session_01GbDtwJzAEYDhCobG5K16Yg`。

## Review Focus

1. 文字の対比：`--muted-foreground` の理由の 1 行が白のカード・`--surface-soft` の両方で AA（Task 1 のテスト）。
2. 旧パレットの取り残し：`PlanMap.tsx` の `#1f5fbf`・`#3d3d3a`、`dark.css`、Tailwind の任意値 `bg-[#…]`（Task 1 のテストが `frontend/src` 全体を走査）。
3. 思考中の木が前のターンのイベントで動く（Task 5 のテスト：`client_turn_id` が違うイベントは無視）。
4. 木のアンマウント・非表示で rAF が止まる（Task 4 のテスト）。
5. 引き出し・シートから影を外しても境界が分かる（Task 3 の Playwright の目視、罫で区別）。

---

### Task 1: トークン・字体・テストの置き換え

**Files:**
- Modify: `frontend/src/styles/theme.css`（`:root` と `.dark` の値、`--accent-amber-text` の追加、`--font-*`、`--radius`）、`frontend/src/styles/dark.css`、`frontend/src/styles/fonts.css`、`frontend/src/styles/index.css`（必要なら）
- Modify: `frontend/src/app/components/PlanMap.tsx:52, 285`（`#1f5fbf` → `var(--primary)` 相当の `#3F6E46`、`#3d3d3a` → `#3B4A37`）
- Test: `frontend/test/theme.tokens.test.ts`（全面置き換え）、`frontend/test/contrast.aa.test.ts`、`frontend/test/dark.contrast.test.ts`

**Interfaces:**
- Produces: 設計書 §3 の全トークン（名前は既存）。`--accent-amber-text`。`--font-sans`／`--font-serif` の新しいスタック。

- [ ] **Step 1: 失敗するテストを書く**（`theme.tokens.test.ts` を書き直す）
  - 「トークンの値は設計書 §3 のとおり」：`--background #EEF1E8`、`--surface-soft #E1E7D9`、`--card #FFFFFF`、`--foreground #22301F`、`--primary #3F6E46`、`--primary-active #2F5636`、`--primary-foreground #F4F7EE`、`--accent-amber #D99A2B`、`--accent-amber-text #8A5E12`、`--accent-teal #3F9C9A`、`--destructive #A4482A`、`--border #D4DCCB`、`--radius 8px` を正規表現で固定。
  - 「旧 Claude 風パレットが `frontend/src` に残らない」：上の 8 色＋`rgba(204, 120, 92`。既存の `walk(SRC)` を流用。
  - 「fonts.css は BIZ UDPGothic と Noto Serif JP を読み込み、Cormorant・Inter を読み込まない」。`--font-sans` が `BIZ UDPGothic`、`--font-serif` が `Noto Serif JP` を指す。
  - `contrast.aa.test.ts`：コーラルの回帰の記録を削除し、`--primary` on `--background`・`--card` ≥ 4.5、`--muted-foreground` on `--background`・`--surface-soft`・`--card` ≥ 4.5、`--primary-foreground` on `--primary` ≥ 4.5、`--accent-amber-text` on `--background` ≥ 4.5、`frontend/src` に `text-[var(--accent-amber)]`／`color: var(--accent-amber)` が 0 件。
  - `dark.contrast.test.ts`：`.dark` の新しい値で同じ規則。
- [ ] **Step 2: 失敗を確認** `cd frontend && npx vitest run test/theme.tokens.test.ts test/contrast.aa.test.ts test/dark.contrast.test.ts`
- [ ] **Step 3: 実装**（`theme.css`・`dark.css`・`fonts.css`・`PlanMap.tsx`）。`@theme` のマッピング（`--color-*`）は名前が同じなので触らない。
- [ ] **Step 4: 通る** 同じ 3 ファイル → PASS。`npx vitest run` 全体 → PASS（部品テストは文言・testid 依存なので通る。落ちたら色名に依存しているテストを確かめ、意図した置き換えとして直す）。`npx tsc --noEmit`・`npm run build`。
- [ ] **Step 5: Commit** `git commit -m "feat(web): 配色と字体を「森と湧水」に（トークン・fonts・地図の色。計画17）"`

### Task 2: 会話側の部品（ヘッダ・発話・入力欄・チップ・状態の行・要約カード・行程）

**Files:**
- Modify: `frontend/src/styles/plan.css`（`.plan-chip`・要約カード・行程のカード・サムネイル・`.bubble-assistant`・ユーザー発話）、`frontend/src/app/components/ChatScreen.tsx`（ヘッダ・入力欄・送信ボタン・状態の行の className）、`PlanPanel.tsx`、`PlanItinerary.tsx`（時間帯の帯）、`AssistantAnswer.tsx`、`ConditionChips.tsx`
- Test: `frontend/test/chatscreen.test.tsx`・`itinerary.test.tsx`（既存が通ること。帯のテストを 1 つ追加：午前・午後の行に `data-slot="morning|afternoon"`、昼に `data-slot="lunch"` が付き、CSS で色を分ける）

**Interfaces:**
- Consumes: Task 1 のトークン。
- Produces: 行程の行の `data-slot` 属性（`morning`/`lunch`/`afternoon`）。`.plan-chip--ask`（破線＋苔色）のクラス。

- [ ] **Step 1: 失敗するテスト**（`itinerary.test.tsx`：各行に `data-slot` が付く。`chatscreen.test.tsx`：`ask-only-chip` が `plan-chip--ask` を持つ）
- [ ] **Step 2: 失敗を確認**
- [ ] **Step 3: 実装**（設計書 §5 の表の 1〜7 行目。影を外し、罫と面で区別。ユーザー発話は `--user-bubble`・角丸 10px/右下 2px。要約カードは白地＋左 3px 苔色の罫。行程の行は左に 3px の帯：午前・午後 `--primary`、昼 `--accent-amber`。サムネイル角丸 6px。送信ボタンは苔色の塗り＋白文字）
- [ ] **Step 4: 通る** `npx vitest run`・`tsc`・`build`
- [ ] **Step 5: Commit** `git commit -m "feat(web): 会話側の部品を「森と湧水」に（発話・入力欄・チップ・要約カード・行程の時間帯の帯。計画17）"`

### Task 3: サイドバー・シート・質問カード・登録したプラン・空の画面

**Files:**
- Modify: `frontend/src/app/components/Sidebar.tsx`、`BottomSheet.tsx`、`ActivitySheet.tsx`、`ConditionSheet.tsx`、`NoticesSheet.tsx`、`QuestionCard.tsx`、`InlineAnswer.tsx`、`SavedPlansScreen.tsx`、`ChatScreen.tsx`（空の画面の稜線 SVG、`data-testid="empty-ridge"`、`aria-hidden`）、`LoginScreen.tsx`・`RegisterScreen.tsx`・`OnboardingScreen.tsx`（ボタン・入力欄の規則を揃えるだけ）、`plan.css`
- Test: `frontend/test/sidebar.test.tsx`（既存が通る）、`chatscreen.test.tsx`（空の画面に `empty-ridge` がある。プランがあるときは無い）

**Interfaces:**
- Consumes: Task 1 のトークン、Task 2 の `.plan-chip` の規則。

- [ ] **Step 1: 失敗するテスト**（`empty-ridge`）
- [ ] **Step 2: 失敗を確認**
- [ ] **Step 3: 実装**（設計書 §5 の 8〜14 行目：サイドバーの面と今の会話の白地＋罫、「＋ 新しい相談」の苔色、シートは白地・上端 12px・罫、質問カードは白地チップ・選択は苦色の塗り、ボタン規則、フォーカスの `--ring`）
- [ ] **Step 4: 通る** `npx vitest run`・`tsc`・`build`
- [ ] **Step 5: Commit** `git commit -m "feat(web): サイドバー・シート・質問カード・登録したプラン・空の画面を「森と湧水」に（計画17）"`

### Task 4: `BeechThinking.tsx`（Canvas の「ブナの木」）

**Files:**
- Create: `frontend/src/app/components/BeechThinking.tsx`、`frontend/src/app/lib/beech.ts`（物理と描画。`demo/chokai-forest.js` の TypeScript 移植、React 非依存）
- Test: `frontend/test/beech.test.tsx`（新規）

**Interfaces:**
- Produces:
  ```ts
  export type BeechStatus = "thinking" | "searching" | "organizing" | "generating" | "done";
  export function BeechThinking(props: { status: BeechStatus; size?: "md" | "sm"; reducedMotion?: boolean; className?: string }): JSX.Element
  // lib/beech.ts
  export class BeechScene { constructor(ctx: CanvasRenderingContext2D, w: number, h: number, palette: BeechPalette, now?: () => number);
    setStatus(s: BeechStatus): void; step(dtMs: number): void; draw(): void; get leafCount(): number; drawStatic(): void }
  export interface BeechPalette { trunkDark: string; trunkLight: string; crown: string; crownHighlight: string; leaves: string[] }
  ```
  `md` = 160×100 CSS px、`sm` = 128×80。DPR に合わせて `canvas.width/height` を拡大。`aria-hidden="true"`、`data-testid="beech-thinking"`、`data-status={status}`。
  パレットの既定：幹 `#756E5C`/`#A59B83`、樹冠 `#779276`/`#9AAE88`、葉 `["#3F6E46", "#D99A2B", "#B68B56"]`。

- [ ] **Step 1: 失敗するテスト**（jsdom では `getContext` を `vi.fn()` でスタブし、`requestAnimationFrame`/`cancelAnimationFrame` も `vi.spyOn`）
  - `BeechScene`：`searching` で 2 秒 step すると `leafCount ≥ 3`；`organizing` に切り替えても直後の `leafCount` は 0 にならない（葉を破棄しない）；`done` で 5 秒 step すると `leafCount == 0`（新しい葉が出ず着地で消える）；葉の位置は毎 step で境界外のものが消える（`leafCount` が単調増加しない）。
  - `BeechThinking`：`aria-hidden="true"`・`data-status`；アンマウントで `cancelAnimationFrame` が呼ばれる；`reducedMotion` のとき `requestAnimationFrame` が呼ばれず `drawStatic` が 1 回；`document.hidden` 相当（`visibilitychange`）で rAF が止まる。
- [ ] **Step 2: 失敗を確認** `npx vitest run test/beech.test.tsx`
- [ ] **Step 3: 実装**（`demo/chokai-forest.js` の風・重力・揺らぎ・突風・寿命・樹形の描画を移植。状態変更は目標値（風の強さ・発生頻度）を補間。`ResizeObserver` は使わず固定サイズ。`matchMedia("(prefers-reduced-motion: reduce)")` を初期値に。）
- [ ] **Step 4: 通る**。`npm run build`。
- [ ] **Step 5: Commit** `git commit -m "feat(web): 思考中の「ブナの木」（Canvas 2D、状態で風と葉が変わる。計画17）"`

### Task 5: `ChatScreen` への統合（状態の対応）

**Files:**
- Modify: `frontend/src/app/components/ChatScreen.tsx:1255-1265`（思考中ブロックに `<BeechThinking status=… size={desktop ? "md" : "sm"} />` を文の左に。`ThinkingDots` は削除）、同 `390-450`（`onToolStart`/`onToken`/`onDone`/error/cancel で `thinkingStatus` を更新）、`ToolTrace.tsx` は不変
- Modify: `frontend/src/app/lib/beech.ts` に `statusFromTool(tool: string): BeechStatus`（`search_knowledge`/`grep_knowledge` → `searching`、`plan_day` → `organizing`、それ以外 → `thinking`）
- Test: `frontend/test/chatscreen.test.tsx`

**Interfaces:**
- Consumes: Task 4 の `BeechThinking`・`BeechStatus`。既存のハンドラと `client_turn_id`（`clientTurnId`）。

- [ ] **Step 1: 失敗するテスト**（送信直後に `beech-thinking` が `data-status="thinking"`；`onToolStart({tool:"search_knowledge"})` で `searching`；`plan_day` で `organizing`；最初の `onToken` で `generating` のまま `chat-thinking` は消え本文のバブルに替わる（既存の挙動）；`onDone` のあと木が無い；前のターンの `clientTurnId` のイベントは無視；止めるで木が消える；`chat-thinking` と「考えています…」の文は不変）
- [ ] **Step 2: 失敗を確認**
- [ ] **Step 3: 実装**（状態は `useState<BeechStatus>`、ターンごとに `thinking` に戻す。`generating` は本文が届いたら木を `done` にして閉じるのではなく、本文バブルに場所を譲る既存の条件 `streamingText === null` のまま＝木は本文到着で消える。`done` の着地の余韻はツール実行だけで終わったターン（本文なし）には出さず、設計の「完了は静かに閉じる」に従う）
- [ ] **Step 4: 通る** `npx vitest run`・`tsc`・`build`
- [ ] **Step 5: Commit** `git commit -m "feat(web): 思考中の表示をブナの木に（SSE の tool_start/token/done から状態を決める。計画17）"`

### Task 6: 文書

**Files:**
- Modify: `docs/21_stage2_design.md`（§21.20 計画17）、`CHANGELOG.md`、`docs/06_frontend.md`（スタイルの節があれば）
- [ ] **Step 1: §21.20**（設計書 §2〜§5・§9 の要点、判断の表、置き換えたテストの列挙。回帰の数は統括が埋める）
- [ ] **Step 2: CHANGELOG** 「2026-10-23 見た目の刷新「森と湧水」と思考中の「ブナの木」（計画17、21編 §21.20）」
- [ ] **Step 3: Commit** `git commit -m "docs: 計画17（森と湧水・ブナの木）の 21編 §21.20 と CHANGELOG"`
