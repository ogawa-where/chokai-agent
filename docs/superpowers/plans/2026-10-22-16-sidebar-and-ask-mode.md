# サイドバーと「プランはそのままで質問する」（計画16） 実装計画

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** チャット画面に「新しい相談／登録したプラン／これまでの相談」のサイドバー（パソコン常時・スマホ引き出し）、入力欄の上の状態の 1 行、
「プランはそのままで質問する」チップ（次の 1 発話は状態もプランも変えない）を足す。

**Architecture:** backend は `GET /conversations`（一覧）と `ChatRequest.ask_only` → `PlanTurn.ask_only` → `run_plan_day` の早期 return の 2 点だけ。
frontend は `lib/conversations.ts` に一覧の取得、`lib/chat-stream.ts` に `ask_only` の送信、新しい `Sidebar.tsx`、`ChatScreen` に引き出し・状態の行・
質問モード、`App` が今の会話 id を `ChatScreen` に渡して登録したプランから戻れるようにする。固定プロンプト・ツール定義・計画エンジンは不変。

**Tech Stack:** FastAPI + SQLAlchemy（pg）/ memory repos、pytest。React 18 + TypeScript + Tailwind、vitest + testing-library（jsdom、`matchMedia` 無し＝モバイル扱い）。

**Spec:** `docs/superpowers/specs/2026-10-22-sidebar-and-ask-mode-design.md`

## Global Constraints

- 固定プロンプト＋ツール定義は変えない（`tests/test_prompt_budget.py` が 6,400 トークン以下を見る。今 6,393）。
- `plan()` は純粋。日本語の既存の文言は変えない（`tests/test_english_plan.py` の golden ハッシュ）。
- 390px で横スクロールなし。既存の `data-testid`（`chat-header-actions`・`plan-reopen`・`chat-layout`・`chat-screen`）と入力欄の `aria-label`（`chat.placeholder`）は残す。
- 日本語・英語の両方（i18n は `frontend/src/app/lib/i18n.ts` の `{ja, en}`）。
- コミットの末尾：`Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>` と `Claude-Session: https://claude.ai/code/session_01GbDtwJzAEYDhCobG5K16Yg`。
- 文言（確定）：「＋ 新しい相談」/"+ New conversation"、「登録したプラン」/"Saved plans"、「これまでの相談」/"Past conversations"、
  「まだ登録したプランはありません」/"No saved plans yet"、「まだ相談はありません」/"No conversations yet"、「プランあり」/"Plan"、
  「今日」/"Today"、「昨日」/"Yesterday"、「メニュー」/"Menu"、「プランはそのままで質問する」/"Ask without changing the plan"、
  「このプランについて質問…」/"Ask about this plan…"、「● プランを表示中。質問には組み直さずに答えます」/"● Plan shown. Questions are answered without changing it"、
  「● 次の発話はプランを変えません」/"● Your next message won't change the plan"、「やめる」/"Cancel"。`chat.my_plans` は「登録したプラン」/"Saved plans" に変える。

## Review Focus

1. 送信中（`busy`）に「新しい相談」や会話の行を押しても何も起きない（Task 4 のテスト `sidebar rows are disabled while busy`）。
2. 質問モードで送った発話が LLM の `plan_day` 呼び出しを経ても snapshot が増えず、`interests`・`conditions` が変わらない（Task 2 の router テスト）。
3. 質問モードの送信がエラー・中断で終わっても質問モードが解除される（Task 5 のテスト `ask mode resets after a failed send`）。
4. 会話を切り替えたあと、前の会話の plan overlay・質問カード・チップが残らない（Task 4 のテスト `switching conversation replaces messages and plan`）。
5. `GET /conversations` に他人の会話・発話の無い会話が出ない（Task 1 のテスト）。

---

### Task 1: `GET /conversations`（一覧）

**Files:**
- Modify: `backend/app/crud/repos.py`（`ConversationItemRow`・Protocol に `list_conversation_items`）
- Modify: `backend/app/crud/repos_memory.py`、`backend/app/crud/repos_pg.py`
- Modify: `backend/app/schemas/conversations.py`（`ConversationItem`）
- Modify: `backend/app/routers/conversations.py`（`GET ""`）、`backend/app/usecases/conversations.py`（`list_conversation_items`）
- Modify: `docs/04_api.md`（`GET /conversations` の節）
- Test: `backend/tests/test_conversations.py`

**Interfaces:**
- Produces: `ConversationItemRow(id:int, title:str, started_at:datetime, last_at:datetime, has_plan:bool)`（frozen dataclass、`repos.py`）。
  `Repos.list_conversation_items(user_id: int, limit: int = 50) -> list[ConversationItemRow]`：`last_at` 降順（同値は id 降順）、
  発話（messages）が 1 つも無い会話は除く、`has_plan` は payload の `status == "ok"` の snapshot が 1 つ以上あるとき真。
  API：`GET /conversations` → `list[ConversationItem]`（同じ 5 項目、`response_model`）。

- [ ] **Step 1: 失敗するテストを書く**（`tests/test_conversations.py`。既存の `chat_client`/memory repos の作り方に合わせる）

```python
def test_list_conversations_orders_by_last_at_and_hides_empty_and_others(client, ...):
    # 利用者 A：会話1（発話あり・ok snapshot あり）、会話2（発話あり・snapshot なし、last_at が新しい）、会話3（発話なし）
    # 利用者 B：会話4（発話あり）
    r = client.get("/conversations")            # A でログイン
    ids = [c["id"] for c in r.json()]
    assert ids == [conv2.id, conv1.id]          # last_at 降順、空の会話3と他人の会話4は無い
    by_id = {c["id"]: c for c in r.json()}
    assert by_id[conv1.id]["has_plan"] is True and by_id[conv2.id]["has_plan"] is False
    assert set(by_id[conv1.id]) == {"id", "title", "started_at", "last_at", "has_plan"}

def test_list_conversations_need_date_snapshot_is_not_a_plan(...):
    # status need_date の snapshot だけの会話 → has_plan False

def test_list_conversations_requires_login(client):
    assert client.get("/conversations").status_code == 401

def test_list_conversations_limit_50(...):
    # 51 会話（各 1 発話）→ 50 件、最新から
```

- [ ] **Step 2: 走らせて失敗を確認** `cd backend && .venv/bin/python -m pytest -q tests/test_conversations.py -k list_conversations` → 404/AttributeError で FAIL
- [ ] **Step 3: `ConversationItemRow` と `list_conversation_items` を memory と pg に実装**（pg は `_convs` に `exists(messages)` と
  `exists(snapshots where payload->>'status' = 'ok')` のサブクエリ、`order_by(last_at.desc(), id.desc()).limit(limit)`。memory は dict を走査）
- [ ] **Step 4: schema・usecase・router**：`ConversationItem(BaseModel)`、`conversations.list_conversation_items(repos, user) -> list[ConversationItemRow]`、
  `@router.get("", response_model=list[ConversationItem])`（`/latest`・`/{id}` より前でも後でもよい。`""` は衝突しない）
- [ ] **Step 5: テストが通る** 同じコマンド → PASS。`-q tests/test_conversations.py tests/test_api.py` も PASS
- [ ] **Step 6: docs/04_api.md に `GET /conversations` の節**（応答の 5 項目、順序、除外、`has_plan` の定義、50 件）
- [ ] **Step 7: Commit** `git add backend docs/04_api.md && git commit -m "feat(api): GET /conversations（これまでの相談の一覧。last_at 降順・空の会話を除く・has_plan）"`

### Task 2: `ask_only`（質問モードの保険）

**Files:**
- Modify: `backend/app/schemas/chat.py:31-44`（`ask_only: bool = False`）
- Modify: `backend/app/usecases/plan_day.py:187-205`（`PlanTurn.ask_only: bool = False`）、`run_plan_day` の `shown` の直後
- Modify: `backend/app/routers/chat.py:93-97, 160-175`（`_sse_stream(..., ask_only)` → `PlanTurn(lang=prep.lang, ask_only=payload.ask_only)`）
- Modify: `docs/04_api.md`（`POST /chat` の `ask_only`）
- Test: `backend/tests/test_chat_plan.py`

**Interfaces:**
- Consumes: `PlanTurn`（`plan_payload`・`latest`・`question`）、`run_plan_day(args, turn)`。
- Produces: `PlanTurn.ask_only`。`run_plan_day`：`turn.ask_only` が真で `shown is not None and shown.status == "ok"` なら、
  `apply_args` の**前**に `turn.question = True` にして `shown` を返す（`turn.payloads` に積まない、`turn.hints` は空のまま）。
  それ以外は今までどおり。

- [ ] **Step 1: 失敗するテストを書く**（`tests/test_chat_plan.py` の既存の `PlanTurn(now=NOW, weather=fair(...))` の作り方で）

```python
async def test_ask_only_returns_shown_plan_and_changes_nothing():
    t = PlanTurn(user_text="明日18時から", now=NOW, weather=fair(TOMORROW)); await run_plan_day(PlanDayArgs(date_text="明日"), t)
    shown = t.latest
    t2 = PlanTurn(plan_state=shown.plan_state, plan_payload=shown, user_text="静かな所が好き。駐車場はありますか？",
                  now=NOW, weather=fair(TOMORROW), ask_only=True)
    out = await run_plan_day(PlanDayArgs(interest_changes=[InterestChange(tag="wetland_forest", direction="like",
                                                                        strength="strong", evidence="静かな所が好き")]), t2)
    assert out is shown and t2.question is True and t2.payloads == []
    assert t2.current_state().model_dump() == shown.plan_state.model_dump()   # 嗜好も条件も変わらない

async def test_ask_only_is_ignored_without_an_ok_plan():
    # plan_payload が need_time の payload → ask_only=True でも普通のターン（payloads に 1 つ積まれる）

def test_router_ask_only_turn_adds_no_snapshot(chat_client, store_mototaki):
    # 既存の test_router_question_and_other_date_turns_add_no_snapshot に倣い、{"message": "駐車場は？", "conversation_id": cid, "ask_only": True}
    # → plan イベント無し、GET /conversations/{cid} の snapshot_id が前と同じ
```

- [ ] **Step 2: 失敗を確認** `pytest -q tests/test_chat_plan.py -k ask_only` → TypeError（`ask_only` 未定義）
- [ ] **Step 3: 実装**（schema → PlanTurn → `run_plan_day` の早期 return → router の受け渡し）
- [ ] **Step 4: 通る** `pytest -q tests/test_chat_plan.py tests/test_prompt_budget.py` → PASS（プロンプトは不変）
- [ ] **Step 5: docs/04_api.md の `POST /chat` に `ask_only`（省略時 false。表示中の `ok` のプランがあるとき、そのターンは状態もプランも変えず質問として答える）**
- [ ] **Step 6: Commit** `git commit -m "feat(chat): ask_only（プランはそのままで質問する）——表示中の ok のプランがあれば状態もプランも変えない"`

### Task 3: frontend の lib と i18n（一覧の取得・`ask_only` の送信・会話 id の復元）

**Files:**
- Modify: `frontend/src/app/lib/conversations.ts`（`ConversationItem`・`listConversations`）
- Modify: `frontend/src/app/lib/chat-stream.ts:119-135, 161-175`（`ChatStreamHandlers.askOnly?: boolean` → body `ask_only`）
- Modify: `frontend/src/app/lib/i18n.ts`（Global Constraints の文言。キー：`side.new`, `side.saved`, `side.past`, `side.saved_empty`, `side.past_empty`,
  `side.has_plan`, `side.today`, `side.yesterday`, `side.menu`, `chat.ask_only`, `chat.ask_placeholder`, `chat.state_plan`, `chat.state_ask`, `chat.cancel`；`chat.my_plans` の値を変更）
- Modify: `frontend/src/app/components/ChatScreen.tsx:99-120`（props `initialConversationId?: number | null`、`loadConversation?: (id: number) => Promise<ConversationDetail | null>`；
  起動時に `initialConversationId` があれば `loadConversation(id)`、無ければ今までどおり `loadLatest()`）
- Modify: `frontend/src/app/App.tsx:195-205`（`initialConversationId={conversationId}` を渡す）
- Test: `frontend/test/chat-stream.test.ts`、`frontend/test/chatscreen.test.tsx`、`frontend/test/i18n.test.tsx`

**Interfaces:**
- Produces: `interface ConversationItem { id: number; title: string; started_at: string; last_at: string; has_plan: boolean }`、
  `listConversations(): Promise<ConversationItem[]>`（`GET /conversations`、401 は `AuthError`）。
  `sendChatStream(text, conversationId, { askOnly: true })` → body に `ask_only: true`（省略時は key を付けない）。
  `ChatScreen` が `initialConversationId` と `loadConversation` を受ける（既存の復元 `applyDetail` 相当を再利用）。

- [ ] **Step 1: 失敗するテスト**
  - `chat-stream.test.ts`：`sendChatStream("q", 3, { askOnly: true })` の fetch body に `"ask_only":true`、省略時は `ask_only` が無い。
  - `chatscreen.test.tsx`：`<ChatScreen initialConversationId={7} loadConversation={fn} loadLatest={latest}>` → `fn` が 7 で呼ばれ `latest` は呼ばれない；
    `loadConversation` が null を返したら `loadLatest` にフォールバック。
  - `i18n.test.tsx`：新しいキーが ja/en 両方にある（既存の「全キーに両言語」テストがあればそれで足りる）。
- [ ] **Step 2: 失敗を確認** `cd frontend && npx vitest run test/chat-stream.test.ts test/chatscreen.test.tsx test/i18n.test.tsx`
- [ ] **Step 3: 実装**
- [ ] **Step 4: 通る** 同じコマンド → PASS。`npx vitest run` 全体も PASS
- [ ] **Step 5: Commit** `git commit -m "feat(web): 会話一覧の取得・ask_only の送信・会話 id からの復元（計画16 の土台）"`

### Task 4: サイドバー（`Sidebar.tsx`）と引き出し

**Files:**
- Create: `frontend/src/app/components/Sidebar.tsx`
- Modify: `frontend/src/app/components/ChatScreen.tsx`（レイアウト `chat-layout` の左に `Sidebar`、ヘッダ左端の ≡（スマホ）、ヘッダ中央の文言、「マイプラン」ボタンの削除、再取得のカウンタ）
- Modify: `frontend/src/app/App.tsx`（`onOpenPlans` に `id?: number` を渡せるようにし、`/my-plans/{id}` へ）
- Modify: `frontend/src/styles/plan.css`（必要なら引き出しの幅・影）
- Test: `frontend/test/sidebar.test.tsx`（新規）、`frontend/test/chatscreen.test.tsx`、`frontend/test/app-routing.test.tsx`

**Interfaces:**
- Consumes: Task 3 の `listConversations`、`listSaved`（`lib/savedPlans.ts`）、`ChatScreen` の `handleNewConversation`・`busy`・`conversationId`・`handleSave`。
- Produces:
  ```ts
  export function Sidebar(props: {
    currentId: number | null; busy: boolean; refreshKey: number;
    onNew: () => void; onOpenConversation: (id: number) => void; onOpenSaved: (id: number) => void;
    listConversations?: () => Promise<ConversationItem[]>; listSaved?: () => Promise<SavedSummary[]>;   // テストで差し替え
  }): JSX.Element
  ```
  `data-testid`：`sidebar`、`sidebar-new`、`sidebar-saved-row`、`sidebar-conv-row`（`aria-current="true"` が今の会話）、`sidebar-menu`（≡）、`sidebar-drawer`。
  `refreshKey` が変わるたび 2 本の GET を再取得（`ChatScreen` は新しい相談・最初の発話の完了・保存のあとに `setRefreshKey(k => k + 1)`）。

- [ ] **Step 1: 失敗するテスト**（`sidebar.test.tsx`）
  - 一覧：2 件の会話（1 件 `has_plan`）と 1 件の登録したプランを渡す → 行の文言（title、「今日」「昨日」「M/D」、「プランあり」）、`aria-current` が `currentId` の行。
  - 空：両方 `[]` → 「まだ登録したプランはありません」「まだ相談はありません」。
  - `busy` のとき `sidebar-new` と行が `disabled`（押しても `onNew`/`onOpenConversation` が呼ばれない）＝ Review Focus 1。
  - 登録したプランの行：`date`・`area` ありは「10/24（土） 遊佐（吹浦・丸池様）」、どちらか null は `title`。
  - `refreshKey` を変えると両方の取得関数がもう一度呼ばれる。
- [ ] **Step 2: 失敗するテスト**（`chatscreen.test.tsx`）
  - モバイル（jsdom）：`sidebar-menu` を押すと `sidebar-drawer` が出て、外側クリックと Escape で閉じる。会話の行を押すと閉じる。
  - 会話の切り替え：`loadConversation` を差し替え、行を押すと別の `ConversationDetail` に置き換わる（前のメッセージ・プランが消える、`onConversation` が新しい id で呼ばれる）＝ Review Focus 4。
  - `chat-header-actions` に「マイプラン」のボタンが無い。
  - デスクトップ：`window.matchMedia` を `min-width: 1024px` に matches:true で stub → `sidebar` が常時あり `sidebar-menu` が無い。
- [ ] **Step 3: 失敗を確認** `npx vitest run test/sidebar.test.tsx test/chatscreen.test.tsx`
- [ ] **Step 4: 実装**（`Sidebar` は幅 240px の `<nav aria-label="メニュー">`。スマホは `fixed inset-0` の背景＋左 78% の引き出し。相対の日付は JST で `today`/`yesterday`/`M/D`。
  デスクトップのヘッダ中央は今の会話の `title`（無ければアプリ名）。`App.tsx` の `onOpenPlans(id?)` は `navigate(id ? \`/my-plans/${id}\` : "/my-plans")`）
- [ ] **Step 5: 通る** `npx vitest run` 全体 → PASS。`npx tsc --noEmit && npm run build` → OK
- [ ] **Step 6: Commit** `git commit -m "feat(web): サイドバー（新しい相談・登録したプラン・これまでの相談）、スマホは ≡ の引き出し（計画16）"`

### Task 5: 状態の 1 行と「プランはそのままで質問する」チップ

**Files:**
- Modify: `frontend/src/app/components/ChatScreen.tsx`（`askOnly` state、チップ、状態の行、placeholder、送信時の `handlers.askOnly`、送信後の解除）
- Modify: `frontend/src/app/components/PlanPanel.tsx:101-120`（`PlanChips` に `extra?: ReactNode` を足して末尾に出す。または `ChatScreen` 側でチップ列の隣に置く——作り手の判断）
- Test: `frontend/test/chatscreen.test.tsx`

**Interfaces:**
- Consumes: Task 3 の `ChatStreamHandlers.askOnly`、`planReady`、`busy`、`onSend`。
- Produces: `data-testid`：`ask-only-chip`（`aria-pressed`）、`chat-state`（状態の行）、`ask-only-cancel`。

- [ ] **Step 1: 失敗するテスト**
  - `planReady` のとき `chat-state` が「● プランを表示中。質問には組み直さずに答えます」、プランが無いときは無い。
  - `ask-only-chip` を押すと `aria-pressed=true`、`chat-state` が「● 次の発話はプランを変えません」、入力欄の placeholder が「このプランについて質問…」、`ask-only-cancel` で戻る。
  - 質問モードで送信 → `onSend` の handlers に `askOnly: true`；完了後 `aria-pressed=false`、placeholder が元に戻る。
  - `ask mode resets after a failed send`：`onSend` が reject → それでも解除＝ Review Focus 3。
  - 英語（`setCurrentLang("en")`）で同じ文言の英語版。
- [ ] **Step 2: 失敗を確認** `npx vitest run test/chatscreen.test.tsx`
- [ ] **Step 3: 実装**
- [ ] **Step 4: 通る** `npx vitest run` 全体、`npm run build`
- [ ] **Step 5: Commit** `git commit -m "feat(web): 状態の 1 行と「プランはそのままで質問する」チップ（質問モード。計画16）"`

### Task 6: 文書

**Files:**
- Modify: `docs/21_stage2_design.md`（§21.19 計画16：作ったもの・判断・確認）、`CHANGELOG.md`、`docs/06_frontend.md`（画面の節があれば）
- Test: なし（統括が実機の確認のあとに結果を書き足す）

- [ ] **Step 1: §21.19 を書く**（設計書の §2・§3 の要点、「私の判断」の表、回帰の数は統括が埋める）
- [ ] **Step 2: CHANGELOG に「2026-10-22 サイドバーと質問モード（計画16、21編 §21.19）」**
- [ ] **Step 3: Commit** `git commit -m "docs: 計画16（サイドバーと質問モード）の 21編 §21.19 と CHANGELOG"`
