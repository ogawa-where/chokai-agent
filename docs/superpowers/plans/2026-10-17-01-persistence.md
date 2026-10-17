# 計画1: サーバ側の保存（PostgreSQL・ユーザー・会話・嗜好）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 会話の履歴・嗜好・プランの状態をユーザーに紐づけて PostgreSQL に保存し、`/chat` と `/plan` がブラウザから状態を受け取る代わりにサーバの記録を読む形にする。

**Architecture:** crud 層に「リポジトリ」の口（Protocol）と2つの実装（PostgreSQL／テスト用 in-memory）を置き、usecases 層の `accounts.py`・`conversations.py` が router と `stream_chat_turn`／`build_plan` の間に入る。既存の `stream_chat_turn(messages, plan_state=...)` と `plan()` の入出力は変えない。移行は Alembic、backend 起動時に `upgrade head`。

**Tech Stack:** PostgreSQL 16（Docker 公式イメージ）、SQLAlchemy 2.x（async、asyncpg）、Alembic、既存の FastAPI / pydantic。

**Spec:** `docs/superpowers/specs/2026-10-17-field-experiment-design.md` §4（B）、§3.1（ログイン ID・セッションの仕様）、§1.4・§1.5

## Global Constraints

索引 `2026-10-17-00-index.md` の共通の制約に加えて：

- `PlanState` の項目の置き場所（設計書 §4.3 の表）：`preferences` に `interests`・`dismissed` のうち `reason == "visited"`・`prompted_avoid`。残り（`conditions`・`weather_mode`・`pinned`・`difficulty_cap`・`excluded_areas`・`weather_sig`・`history`・他の `dismissed`）は会話ごとの `plan_snapshots.state`
- 読み出しの合成：最新 snapshot の state を土台に、`preferences` の項目を**上書き**する
- ログイン ID：英大文字＋数字の **8文字**、`0 O 1 I` を使わない。セッションは HttpOnly Cookie `session`、有効期限 **7日**
- 既存のテスト 1,018 件は **DB 無しで**走る（in-memory リポジトリ）。PostgreSQL が要る統合テストは `@pytest.mark.db`、接続できなければ skip
- 個人情報は集めない（ユーザー名だけ）。パスワードは無い

## Review Focus

1. 別のユーザーのセッション Cookie で `/conversations/{id}` を叩くと 404（403 ではなく存在を漏らさない） → Task 7 のテスト
2. セッションの期限切れ・ログアウト後（`revoked_at`）の Cookie は 401 → Task 4 のテスト
3. 同じ会話に `/chat` と `/plan` が続けて来たとき、snapshot の順序と「最新」が入れ替わらない（同一秒の並び） → Task 6 のテスト（`created_at` に加え `seq` 連番で並べる）
4. 会話A のチップで変わった嗜好が、会話B の最新 snapshot（古い嗜好）を読んでも上書きされる（合成規則） → Task 6 のテスト
5. DB が落ちているときの `/chat`：500 の JSON ではなく、SSE を開く前に 503 を返す（フロントが「接続できません」を出せる） → Task 7 のテスト

---

### Task 1: PostgreSQL のサービスと依存

**Files:**
- Modify: `compose.yaml`（`backend` の前に `postgres` サービス、`volumes:` に `pgdata`、backend の `environment` に `DATABASE_URL`、`depends_on`）
- Modify: `backend/pyproject.toml`（runtime に `sqlalchemy[asyncio]>=2.0`, `asyncpg>=0.30`, `alembic>=1.13`）
- Modify: `backend/app/core/settings.py`（`database_url: str = "postgresql+asyncpg://chokai:chokai@localhost:5433/chokai"`、`db_echo: bool = False`）
- Modify: `Makefile`（`doctor` に postgres の疎通、`db-shell` ターゲット）
- Test: `backend/tests/test_settings_db.py`

**Interfaces:**
- Produces: `Settings.database_url`（env `DATABASE_URL`）。compose 内の URL は `postgresql+asyncpg://chokai:chokai@postgres:5432/chokai`

- [ ] **Step 1: テスト** `backend/tests/test_settings_db.py`

```python
def test_database_url_default_and_env(monkeypatch):
    from app.core.settings import Settings
    assert Settings().database_url.startswith("postgresql+asyncpg://")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@h:1/d")
    assert Settings().database_url == "postgresql+asyncpg://u:p@h:1/d"
```

- [ ] **Step 2: 失敗を確認** `cd backend && .venv/bin/python -m pytest -q tests/test_settings_db.py` → `AttributeError: database_url`
- [ ] **Step 3: 実装** settings に2項目。`uv add "sqlalchemy[asyncio]>=2.0" "asyncpg>=0.30" "alembic>=1.13"`。compose に `postgres:16`（`POSTGRES_USER/PASSWORD/DB=chokai`、`ports: "127.0.0.1:5433:5432"`、`healthcheck: pg_isready`、volume `pgdata`）。backend に `DATABASE_URL` と `depends_on: postgres: condition: service_healthy`
- [ ] **Step 4: 合格を確認**、`docker compose up -d postgres` が healthy、`make doctor` に postgres の行
- [ ] **Step 5: Commit** `feat(db): PostgreSQL サービスと接続設定`

### Task 2: リポジトリの口と in-memory 実装

**Files:**
- Create: `backend/app/crud/repos.py`（Protocol と dataclass の行）
- Create: `backend/app/crud/repos_memory.py`
- Test: `backend/tests/test_repos_memory.py`

**Interfaces（Produces。以後の全タスクが使う）:**

```python
@dataclass(frozen=True)
class UserRow:        id: int; login_id: str; display_name: str; lang: str; created_at: datetime
@dataclass(frozen=True)
class SessionRow:     token: str; user_id: int; created_at: datetime; expires_at: datetime; revoked_at: datetime | None
@dataclass(frozen=True)
class ConversationRow: id: int; user_id: int; started_at: datetime; last_at: datetime; title: str
@dataclass(frozen=True)
class MessageRow:     id: int; conversation_id: int; role: str; content: str; created_at: datetime; meta: dict
@dataclass(frozen=True)
class SnapshotRow:    id: int; conversation_id: int; seq: int; created_at: datetime; payload: dict; state: dict; action: dict | None; trigger: str; undo_of: int | None
@dataclass(frozen=True)
class SavedPlanRow:   id: int; user_id: int; conversation_id: int; snapshot_id: int; saved_at: datetime; title: str; deleted_at: datetime | None; content_hash: str

class Repos(Protocol):
    # users / sessions
    async def create_user(self, login_id: str, display_name: str, lang: str) -> UserRow
    async def get_user_by_login(self, login_id: str) -> UserRow | None
    async def get_user(self, user_id: int) -> UserRow | None
    async def set_user_lang(self, user_id: int, lang: str) -> None
    async def create_session(self, token: str, user_id: int, expires_at: datetime) -> SessionRow
    async def get_session(self, token: str) -> SessionRow | None
    async def revoke_session(self, token: str, at: datetime) -> None
    # preferences
    async def get_preferences(self, user_id: int) -> dict | None
    async def set_preferences(self, user_id: int, state: dict) -> None
    # conversations / messages
    async def create_conversation(self, user_id: int, title: str) -> ConversationRow
    async def get_conversation(self, conversation_id: int) -> ConversationRow | None
    async def latest_conversation(self, user_id: int) -> ConversationRow | None
    async def list_conversations(self, user_id: int) -> list[ConversationRow]
    async def touch_conversation(self, conversation_id: int, at: datetime) -> None
    async def add_message(self, conversation_id: int, role: str, content: str, meta: dict) -> MessageRow
    async def list_messages(self, conversation_id: int) -> list[MessageRow]
    # snapshots
    async def add_snapshot(self, conversation_id: int, payload: dict, state: dict, action: dict | None, trigger: str, undo_of: int | None) -> SnapshotRow   # seq は前の最大+1
    async def latest_snapshot(self, conversation_id: int) -> SnapshotRow | None
    async def list_snapshots(self, conversation_id: int) -> list[SnapshotRow]   # seq 昇順
    async def get_snapshot(self, snapshot_id: int) -> SnapshotRow | None
    # saved plans
    async def save_plan(self, user_id: int, conversation_id: int, snapshot_id: int, title: str, content_hash: str) -> SavedPlanRow
    async def find_saved_by_hash(self, user_id: int, content_hash: str) -> SavedPlanRow | None  # deleted_at is None のみ
    async def list_saved(self, user_id: int) -> list[SavedPlanRow]   # deleted_at is None、saved_at 降順
    async def get_saved(self, saved_id: int) -> SavedPlanRow | None
    async def delete_saved(self, saved_id: int, at: datetime) -> None
    # events
    async def add_event(self, user_id: int, conversation_id: int | None, kind: str, data: dict) -> None
```

- [ ] **Step 1: テスト** `backend/tests/test_repos_memory.py` — 各メソッドの往復（作る → 取る → 一覧）、`latest_snapshot` が `seq` 最大を返す、`find_saved_by_hash` が削除済みを返さない、`get_session` が無ければ None
- [ ] **Step 2: 失敗を確認** → `ModuleNotFoundError: app.crud.repos`
- [ ] **Step 3: 実装** `repos.py` に Protocol と行の dataclass、`repos_memory.py` に `MemoryRepos`（dict と連番）。全メソッド `async def`
- [ ] **Step 4: 合格を確認**、`tests/test_layering.py` も通る（crud は fastapi/LLM を import しない）
- [ ] **Step 5: Commit** `feat(db): リポジトリの口と in-memory 実装`

### Task 3: SQLAlchemy モデル・Alembic・PostgreSQL 実装

**Files:**
- Create: `backend/app/crud/db.py`（engine・session factory・`get_repos(settings)`）
- Create: `backend/app/crud/models.py`（`users`, `sessions`, `preferences`, `conversations`, `messages`, `plan_snapshots`, `saved_plans`, `events`。設計書 §4.2 の列。JSON は `JSONB`）
- Create: `backend/app/crud/repos_pg.py`（`PgRepos(Repos)`）
- Create: `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/versions/0001_initial.py`
- Modify: `backend/app/core/startup.py`（`init_db(settings)`：`alembic upgrade head` を `asyncio.to_thread` で、失敗は例外のまま）、`backend/app/main.py` の `lifespan`（`init_db` を最初に）
- Test: `backend/tests/test_repos_pg.py`（`@pytest.mark.db`）、`backend/tests/conftest.py`（`db` marker、`DATABASE_URL_TEST` が無いか接続できなければ skip、各テストをトランザクションで巻き戻す）
- Modify: `backend/pyproject.toml` の `[tool.pytest.ini_options]` に `db` marker

**Interfaces:**
- Consumes: Task 2 の `Repos`
- Produces: `app.crud.db.get_repos(settings) -> Repos`（PostgreSQL）、`app.core.startup.init_db(settings) -> None`、`app.core.startup.get_repos() -> Repos`（起動時に作った1つを返す。テストでは `set_repos(MemoryRepos())` で差し替え）

制約：`seq` は `plan_snapshots` に `UNIQUE(conversation_id, seq)`、`add_snapshot` は `SELECT max(seq)` ではなく `INSERT ... SELECT coalesce(max(seq),0)+1` で同時実行に耐える（Review Focus 3）。`sessions.token` 主キー。`users.login_id` UNIQUE。`saved_plans` に部分 index `(user_id, content_hash) WHERE deleted_at IS NULL`

- [ ] **Step 1: テスト** `test_repos_pg.py` — Task 2 と同じ往復を `PgRepos` で（共通化：`tests/repo_contract.py` に関数群を置き、両実装から呼ぶ）。加えて `add_snapshot` を `asyncio.gather` で10本同時に呼び `seq` が 1..10 で重複なし
- [ ] **Step 2: 失敗を確認**（DB あり）→ `ModuleNotFoundError`。DB なし → skip を確認
- [ ] **Step 3: 実装** モデル、`PgRepos`、Alembic 初期移行（`alembic revision --autogenerate` ではなく手書きで列を固定）、`init_db`、`get_repos/set_repos`
- [ ] **Step 4: 合格を確認** `DATABASE_URL_TEST=postgresql+asyncpg://chokai:chokai@localhost:5433/chokai_test .venv/bin/python -m pytest -q -m db`、`make up` で backend が移行を流して healthy
- [ ] **Step 5: Commit** `feat(db): SQLAlchemy モデル・Alembic 移行・PostgreSQL リポジトリ`

### Task 4: ユーザー登録・ログイン・セッション（usecase と API）

**Files:**
- Create: `backend/app/usecases/accounts.py`
- Create: `backend/app/schemas/accounts.py`（`RegisterRequest{display_name: str(1..40)}`, `RegisterResponse{login_id, display_name}`, `LoginRequest{login_id}`, `MeResponse{login_id, display_name, lang}`）
- Create: `backend/app/routers/accounts.py`（`POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`）
- Create: `backend/app/core/auth.py`（FastAPI 依存 `current_user(request) -> UserRow`：Cookie `session` → `accounts.resolve_session`、無効なら 401。core は fastapi を import できないので、**この依存は `routers/_deps.py` に置く**）
- Modify: `backend/app/main.py`（router 登録）、`frontend/nginx.conf`・`frontend/vite.config.ts`（`/auth/` の proxy）
- Test: `backend/tests/test_accounts.py`

**Interfaces（Produces）:**

```python
# usecases/accounts.py
LOGIN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # 0 O 1 I を除く
SESSION_TTL = timedelta(days=7)
def new_login_id() -> str                                  # secrets.choice ×8
def new_session_token() -> str                             # secrets.token_urlsafe(32)
async def register(repos, display_name: str, lang: str, now: datetime) -> tuple[UserRow, str]   # (user, token)。login_id 衝突は再生成
async def login(repos, login_id: str, now: datetime) -> tuple[UserRow, str] | None
async def logout(repos, token: str, now: datetime) -> None
async def resolve_session(repos, token: str | None, now: datetime) -> UserRow | None  # 期限切れ・revoked は None
```

Cookie：`Set-Cookie: session=<token>; HttpOnly; SameSite=Lax; Path=/; Max-Age=604800`（`Secure` は settings `cookie_secure: bool = False`、公開時に True）

- [ ] **Step 1: テスト** `test_accounts.py`（`MemoryRepos` を `set_repos` で差す、`TestClient`）
  - `new_login_id()` は8文字・`LOGIN_ALPHABET` のみ
  - register → 200、`login_id` が返る、Cookie `session` が HttpOnly
  - login（正しい ID）→ 200・Cookie。知らない ID → 404
  - `GET /auth/me` Cookie なし → 401、ありで → login_id 一致
  - logout 後の同じ Cookie で `/auth/me` → 401（Review Focus 2）
  - 期限切れ（`now` を8日進める）→ 401
- [ ] **Step 2: 失敗を確認** → 404 Not Found（route 無し）
- [ ] **Step 3: 実装**
- [ ] **Step 4: 合格を確認**、layering テスト（routers は usecases/schemas だけ）
- [ ] **Step 5: Commit** `feat(auth): 登録・ログイン・セッション`

### Task 5: 嗜好の保存とオンボーディングの API

**Files:**
- Modify: `backend/app/usecases/accounts.py`（`get_preferences`, `set_onboarding_interests`）
- Create: `backend/app/usecases/state_merge.py`（`PREFERENCE_KEYS`、`split_state(state: PlanState) -> tuple[dict, dict]`、`merge_state(snapshot_state: dict | None, prefs: dict | None) -> PlanState`）
- Modify: `backend/app/routers/accounts.py`（`PUT /auth/interests {tags: list[InterestTag]}` → 204）
- Test: `backend/tests/test_state_merge.py`, `tests/test_accounts.py` に追記

**Interfaces（Produces）:**

```python
PREFERENCE_KEYS = ("interests", "prompted_avoid")   # dismissed は reason=="visited" だけが preferences
def split_state(state) -> (prefs: dict, conv: dict)
def merge_state(snapshot_state, prefs) -> PlanState   # prefs が snapshot を上書き。両方 None → PlanState()
async def set_onboarding_interests(repos, user_id, tags: list[str], data) -> None
    # 各 tag に observe(state, tag, +2.0, W_CHIP, status="inferred") を適用（preferences.py の observe と W_CHIP を使う）し set_preferences
```

- [ ] **Step 1: テスト**
  - `split_state`：`interests` と visited の dismissed と `prompted_avoid` が prefs、他は conv。`merge_state(conv, prefs)` で prefs の interests が勝つ
  - 合成の E5 相当：prefs に `water: confirmed mean 2` → snapshot に `water: mean 0.5` → merge → mean 2（Review Focus 4）
  - `set_onboarding_interests(["water","onsen"])` → `interests["water"].n == 1.0`, `.mean == 2.0`, `.status == "inferred"`；未選択の `mountain` は無い
  - `PUT /auth/interests` 未ログイン 401、ログイン済み 204 → `get_preferences` に反映
- [ ] **Step 2: 失敗を確認**
- [ ] **Step 3: 実装**
- [ ] **Step 4: 合格を確認**
- [ ] **Step 5: Commit** `feat(prefs): 嗜好の保存と分割・合成、オンボーディングの関心`

### Task 6: 会話の保存と `/chat` `/plan` の切替

**Files:**
- Create: `backend/app/usecases/conversations.py`
- Modify: `backend/app/schemas/chat.py`（`ChatRequest` を `{conversation_id: int | None, message: str}` に。**旧形 `messages`+`plan_state` は `ChatRequestLegacy` として残し、eval ランナーとテストが使う**）
- Modify: `backend/app/routers/chat.py`（ログイン必須。`conversations.prepare_turn` → `stream_chat_turn(messages, plan_state=merged)` → イベントを**横取りして保存**（`plan` イベントで snapshot、`done` で assistant message）→ そのまま流す）
- Modify: `backend/app/routers/plan.py`（`PlanRequest` を `{conversation_id, action}` に。`conversations.apply_plan_action` を呼ぶ）
- Modify: `backend/app/schemas/plan.py`（`PlanRequest` 変更、`PlanResponse` に `snapshot_id: int`、`conversation_id: int`）
- Create: `backend/app/routers/conversations.py`（`POST /conversations` → 新規、`GET /conversations/latest`、`GET /conversations/{id}` → messages と最新 payload）
- Modify: `frontend/nginx.conf`, `frontend/vite.config.ts`（`/conversations`）
- Test: `backend/tests/test_conversations.py`, `backend/tests/test_api.py`（`/chat` の13件を新契約に書き換え、`plan_state` 貫通の5件は `ChatRequestLegacy` ではなく `conversations.prepare_turn` の単体へ）

**Interfaces（Produces）:**

```python
# usecases/conversations.py
HISTORY_MAX_TURNS = 20; HISTORY_MAX_CHARS = 30_000   # 今フロントの trimHistory と同じ値
@dataclass
class TurnPrep: conversation: ConversationRow; messages: list[ChatMessage]; plan_state: PlanState | None; user_message_id: int
async def prepare_turn(repos, user: UserRow, conversation_id: int | None, text: str, now) -> TurnPrep
    # 会話が無ければ create（title=text[:30]）。user message を保存。履歴を読み、切り詰め＋同ロール結合。
    # plan_state = merge_state(latest_snapshot.state, get_preferences)。最初の会話で snapshot 無しなら
    # merge_state(None, prefs)（prefs があれば嗜好つきの PlanState、無ければ None）
async def record_plan(repos, prep: TurnPrep, payload: PlanPayload, trigger: str, undo_of: int | None = None) -> SnapshotRow
    # split_state(payload.plan_state) → set_preferences(prefs) と add_snapshot(conv 側)
async def record_answer(repos, prep: TurnPrep, final_text: str, meta: dict) -> MessageRow
async def apply_plan_action(repos, user, conversation_id, action: PlanAction, now, settings) -> tuple[PlanPayload, SnapshotRow]
    # state = merge(latest_snapshot.state, prefs) → build_plan(state, action) → record_plan(trigger="plan")
    # → add_message(role="user", content=f"（プランを更新しました：{change_note}）", meta={"kind":"plan_note"})
```

`/chat` のストリーム：router は `stream_chat_turn` の各イベントを yield しながら、`event=="plan"` で `record_plan(trigger="chat")`、`event=="token"`/`answer_replace` で本文を積み、`done` 直前に `record_answer`。例外時は保存せず既存の error イベント。

- [ ] **Step 1: テスト**（fake LLM は `tests/test_chat_plan.py` の作り方を流用）
  - `prepare_turn` 新規：会話が作られ title が先頭30字、messages は `[user]` 1件、plan_state は prefs があれば嗜好つき
  - 履歴の切り詰め：21往復入れて 20 に、同ロール連続が結合される
  - `/chat` 未ログイン → 401（SSE を開く前）
  - `/chat` で `plan` イベントが出たターン → `latest_snapshot` が1行、`trigger=="chat"`、prefs が更新、assistant message が最終文（`answer_replace` 後）
  - `/plan` chip → `seq` が +1、`plan_note` の user message が1件
  - 合成（Review Focus 4）：会話A で `more:water` → 会話B の `/plan recompute` の state に `water` が反映
  - DB 停止の模擬（`set_repos` に例外を投げる実装）→ `/chat` が 503（Review Focus 5）
- [ ] **Step 2: 失敗を確認**
- [ ] **Step 3: 実装**。`eval/e2e_runner.py` は in-process で `stream_chat_turn` を呼ぶので**変更不要**だが、起動して動くことを `--limit 2` で確認
- [ ] **Step 4: 合格を確認**（全 backend テスト、layering）
- [ ] **Step 5: Commit** `feat(conv): 会話・プランの保存と /chat /plan の切替`

### Task 7: 会話の読み出し API とアクセス制御・フロントの切替

**Files:**
- Modify: `backend/app/routers/conversations.py`（他人の会話は 404）
- Modify: `frontend/src/app/lib/chat-stream.ts`（`sendChatStream(text, conversationId, handlers)` → body `{conversation_id, message}`。`trimHistory`/`mergeSameRole` を削除。`credentials: "include"`）
- Modify: `frontend/src/app/lib/plan.ts`（`postPlan(conversationId, action)`）
- Modify: `frontend/src/app/lib/usePlan.ts`（`undoStack` を削除。`undo` は Task 計画3 で action `undo` に。この計画では `canUndo=false` に固定）
- Modify: `frontend/src/app/components/ChatScreen.tsx`（履歴を送らない。起動時に `GET /conversations/latest` で復元。`conversation_id` を state に）
- Modify: `frontend/src/app/App.tsx`（`handleSend` の引数）
- Create: `frontend/src/app/lib/conversations.ts`（`getLatestConversation()`, `createConversation()`, `getConversation(id)`）
- Test: `backend/tests/test_conversations.py` 追記、`frontend/test/chat-stream.test.ts`・`chatscreen.test.tsx`・`plan.test.tsx` を新契約に

**Interfaces:**
- Consumes: Task 6 の API
- Produces: `GET /conversations/{id}` → `{id, title, messages:[{role,content,created_at,meta}], plan: PlanPayload | null}`

- [ ] **Step 1: テスト** 他人の会話 id → 404（Review Focus 1）。フロント：`sendChatStream` が `{conversation_id, message}` を送り `credentials: include`、履歴を送らない。起動時に latest を読んでメッセージとプランが復元される
- [ ] **Step 2: 失敗を確認**
- [ ] **Step 3: 実装**
- [ ] **Step 4: 合格を確認** backend 全件、frontend typecheck/lint/test/build。実機：`make up` → 登録 API を curl で叩いて Cookie を保存 → ブラウザは次の計画2まで無いので、curl で `/chat` を1ターン流し、`/conversations/latest` に残ることを確認
- [ ] **Step 5: Commit** `feat(conv): 会話の読み出しとアクセス制御、フロントをサーバ保存へ切替`

### Task 8: G1 記録の置き換えと文書

**Files:**
- Modify: `backend/app/usecases/planning/engine.py`（`_log` と `plan_log_path` を廃止）、`backend/app/core/settings.py`（`plan_log_path` 削除）
- Modify: `backend/app/usecases/conversations.py`（`record_plan` で `add_event(kind="plan", data={snapshot_id, trigger, action_kind})`、`apply_plan_action` で `kind=action.kind`）
- Modify: `docs/04_api.md`（`/auth/*`, `/conversations/*`, `/chat` `/plan` の新契約、Cookie）、`docs/21_stage2_design.md` §21 に「保存の導入」の節（§1.2・§6.1・§6.6・§6.7 を改訂と明記）
- Test: `backend/tests/test_conversations.py` に events の件数

- [ ] **Step 1: テスト** `/plan chip` 後に `events` に `kind=="chip"` が1件
- [ ] **Step 2〜4**
- [ ] **Step 5: Commit** `feat(conv): 操作の記録を events へ、文書の改訂`
