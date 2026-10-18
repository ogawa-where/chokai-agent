# 計画8: 実験データの書き出しと事実の答えが消える経路の修正 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `make export-experiment` で参加者ごと・ターンごと・プランごと・操作ごとの CSV と要約を出し、事実の答えのあとに `plan_day` が聞き返しだけを返したターンで答えを消さない。

**Architecture:** 読み出しは `Repos` の追加メソッド（pg・memory の両方）、集計は `usecases/experiment_export.py` の純粋な関数（DB を知らない、memory Repos で試験）、入口は `app/cli/export_experiment.py`（引数・ファイル・終了コード。routers と同じ層の規則）。修正 B は `chat_turn.py` の `plan_mode` の分岐に3条件の例外を1つ足す（既存の `_fact_paragraph` を再利用）。

**Tech Stack:** Python 3.12、標準 `csv`／`argparse`／`zoneinfo`、SQLAlchemy Core（既存の `repos_pg.py` の流儀）、pytest（memory Repos・fake LLM）、docker compose（`exec -T`・`cp`）。

**Spec:** docs/superpowers/specs/2026-10-18-experiment-export-design.md

## Global Constraints

- 層構成（`tests/test_layering.py`）：`app/cli` は routers と同じ禁止（`langchain`・`langgraph`・`openai`・`app.crud` を import しない）。usecases は `fastapi` を知らない。crud は usecases を知らない
- 固定プロンプト＋ツール定義 6,393/6,400 のまま（`tests/test_prompt_budget.py`）。プロンプト・ツール定義・API の形は変えない
- `plan()` は純粋関数のまま。日本語の出力は変えない（既存テスト backend 2,235 件・frontend 317 件はそのまま通る）
- 書き出しは UTF-8（BOM 付き `utf-8-sig`）、時刻は JST `YYYY-MM-DD HH:MM:SS`、複数値は `;` 区切り、表示名は `--with-names` のときだけ
- `export/` は `.gitignore`。参加者の記録はリポジトリに入れない
- 既存の chat テスト `test_llm_text_after_plan_day_is_never_shown`・`test_preamble_before_plan_day_is_not_shown` は変えずに通す
- 日本語のコメント・docstring（設計書の節を引く）。コミットの末尾のトレーラーは統括が付ける

## Review Focus

1. 本文に改行・カンマ・引用符・`;` が入った発話が CSV で崩れない（Excel で1セルに収まる） → Task 3 のテスト
2. 会話の無い参加者、答えの無い発話だけの会話、削除済みの登録だけの参加者で落ちない・数が合う → Task 2 のテスト
3. `undo` で戻した snapshot と `restore` は操作として数え、却下の累計は減らない（`plans.csv` の最後の行の `dismissed` が「今」） → Task 2 のテスト
4. 修正 B：`plan_day` の前の本文がプランの語り（「組みますね」）だけなら段落を付けない。`need_time` でも同じ規則。英語でも同じ形 → Task 4 のテスト
5. 修正 B：`status = ok` のターン、検索の無いターンは今までどおり（説明文だけ） → Task 4 のテスト

---

### Task 1: Repos の読み出しメソッド（pg・memory）

**Files:**
- Modify: `backend/app/crud/repos.py`（`EventRow` と Protocol のメソッド）
- Modify: `backend/app/crud/repos_pg.py`
- Modify: `backend/app/crud/repos_memory.py`（`_events` に id を持たせる）
- Test: `backend/tests/repo_contract.py`（`CONTRACT` に1関数追加。memory・pg の両方で走る）

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class EventRow:
      id: int; user_id: int; conversation_id: int | None; kind: str; data: dict; created_at: datetime

  async def list_users(self, since: datetime | None, until: datetime | None, login_ids: list[str] | None) -> list[UserRow]  # created_at 昇順。since ≤ created_at < until
  async def list_events(self, user_id: int) -> list[EventRow]                 # id 昇順
  async def list_user_snapshots(self, user_id: int) -> list[SnapshotRow]      # 会話をまたぎ id 昇順
  async def list_user_saved(self, user_id: int) -> list[SavedPlanRow]         # 削除済みも含む、id 昇順
  ```
  `list_conversations(user_id)`・`list_messages(conversation_id)`・`get_preferences(user_id)` は既存のまま使う。

- [ ] **Step 1: 契約テストを書く**（`tests/repo_contract.py` に追加し `CONTRACT` に登録）

```python
async def export_listing(r: Repos) -> None:
    a = await r.create_user("EXPA0001", "A", "ja")
    b = await r.create_user("EXPB0002", "B", "en")
    conv = await r.create_conversation(a.id, "t")
    s1 = await r.add_snapshot(conv.id, {"status": "need_date"}, {}, None, "chat", None)
    s2 = await r.add_snapshot(conv.id, {"status": "ok"}, {}, {"kind": "remove", "reason": "too_hard"}, "plan", None)
    await r.add_event(a.id, conv.id, "plan", {"snapshot_id": s1.id})
    await r.add_event(a.id, conv.id, "remove", {"snapshot_id": s2.id})
    await r.add_event(b.id, None, "route", {})
    saved = await r.save_plan(a.id, conv.id, s2.id, "title", "h1")
    await r.delete_saved(saved.id, dt.datetime.now(dt.timezone.utc))

    users = await r.list_users(None, None, None)
    assert [u.login_id for u in users][-2:] == ["EXPA0001", "EXPB0002"]
    assert [u.login_id for u in await r.list_users(None, None, ["EXPB0002"])] == ["EXPB0002"]
    assert await r.list_users(b.created_at + dt.timedelta(seconds=1), None, None) == []
    ev = await r.list_events(a.id)
    assert [e.kind for e in ev] == ["plan", "remove"] and ev[0].id < ev[1].id and ev[0].data == {"snapshot_id": s1.id}
    assert [s.id for s in await r.list_user_snapshots(a.id)] == [s1.id, s2.id]
    (sv,) = await r.list_user_saved(a.id)
    assert sv.id == saved.id and sv.deleted_at is not None
    assert await r.list_user_saved(b.id) == []
```

- [ ] **Step 2: 失敗を確認** — `cd backend && .venv/bin/python -m pytest tests/test_repos_memory.py -q -k export_listing` → FAIL（`list_users` が無い）
- [ ] **Step 3: `EventRow` と4メソッドを `repos.py` の Protocol に足し、`repos_pg.py`（`select(...).where(...).order_by(...)`、`since`/`until` は `created_at` で比較、`login_ids` は `in_`）と `repos_memory.py`（`_events` を `EventRow` の list にし `_id("event")` で id を振る。`add_event` の既存の戻り値・挙動は変えない）に実装する**
- [ ] **Step 4: 通す** — `tests/test_repos_memory.py tests/test_repos_pg.py tests/test_layering.py -q` → PASS（pg は `DATABASE_URL_TEST` が無ければ skip）
- [ ] **Step 5: Commit** — `feat(export): 実験データの読み出し（Repos の一覧メソッド）`

---

### Task 2: 集計の純粋な関数

**Files:**
- Create: `backend/app/usecases/experiment_export.py`
- Create: `backend/tests/export_fixture.py`（memory Repos に参加者を入れる共通の種）
- Test: `backend/tests/test_experiment_export.py`

**Interfaces:**
- Consumes: Task 1 の `EventRow`・4メソッド、既存の `list_conversations`・`list_messages`・`get_preferences`、`conversations.PLAN_NOTE_KIND`（`"plan_note"`）、`SEARCH_TOOL_NAMES` は使わない（ツール名は meta から写す）。
- Produces:
  ```python
  JST = ZoneInfo("Asia/Tokyo")
  def fmt_jst(d: datetime | None) -> str            # "YYYY-MM-DD HH:MM:SS"、None は ""
  @dataclass(frozen=True)
  class ParticipantData:                             # 1人分の生データ（Repos から集めたもの）
      user: UserRow; conversations: list[ConversationRow]; messages: dict[int, list[MessageRow]]
      snapshots: list[SnapshotRow]; saved: list[SavedPlanRow]; events: list[EventRow]; preferences: dict | None
  async def load_participant(repos: Repos, user: UserRow) -> ParticipantData
  async def load_participants(repos: Repos, since, until, login_ids) -> list[ParticipantData]
  PARTICIPANT_COLUMNS, TURN_COLUMNS, PLAN_COLUMNS, EVENT_COLUMNS: tuple[str, ...]   # 設計書 §3.2 の順
  def participant_row(d: ParticipantData, with_names: bool = False) -> dict[str, object]
  def turn_rows(d: ParticipantData) -> list[dict[str, object]]
  def plan_rows(d: ParticipantData) -> list[dict[str, object]]
  def event_rows(d: ParticipantData) -> list[dict[str, object]]
  def summary_markdown(rows: list[dict], *, generated_at: datetime, filters: dict[str, str]) -> str
  ```
  列名は設計書 §3.2 の表のとおり（`participants.csv` に `unanswered_turns` を含む。`display_name` は `with_names` のときだけ `login_id` の次に入る）。

- [ ] **Step 1: 種を書く**（`tests/export_fixture.py`）。`monkeypatch` で `app.crud.repos_memory._now` を 2026-11-03 10:00 JST から呼ぶたびに 1 分進む時計に差し替え、次を入れて `dict(a=..., b=..., c=..., conv=..., snaps=[...])` を返す `async def seed(repos) -> dict`：
  - A `EXPA0001`（ja）：会話1。発話「明日、子どもと」→ assistant（meta `{"plan": True, "snapshot_id": s1, "tools": [{"tool": "plan_day"}], "citations": [], "replace_reasons": []}`）、snapshot s1（`chat`、payload `status=need_date, date=None, slots=[]`, state `interests={"waterfalls": {"mean": 2.0, "n": 1.0, "status": "inferred"}}`）、event `plan`；発話「11月3日」→ assistant（plan True、snapshot s2 `status=ok, date="2026-11-03", mode="fair", area="yuza"`, slots morning `ACT-1`・afternoon `ACT-2`、`dismissed_items=[]`）、event `plan`；`/plan` の操作：snapshot s3（`trigger="plan"`、action `{"kind": "remove", "activity_id": "ACT-2", "reason": "too_hard"}`、payload は s2 から afternoon を `ACT-3` にし `dismissed_items=[{"activity_id": "ACT-2", "reason": "too_hard"}]`）、user メッセージ `meta={"kind": "plan_note"}`、event `remove`（data `{"snapshot_id": s3, "trigger": "plan", "action_kind": "remove"}`）；発話「元滝の駐車場は？」→ assistant（plan False、tools `[{"tool": "search_knowledge"}]`、citations 1件）；`save_plan` を s3 に（event `save`）；event `route`（data `{"origin_mode": "station", "origin_id": "ORG-0001"}`）；発話「もう一つ」（答えなし）。嗜好 `{"interests": {"waterfalls": {"mean": 1.5, "n": 2.0, "status": "confirmed"}, "onsen": {"mean": 0.5, "n": 1.0, "status": "inferred"}}}`
  - B `EXPB0002`（en、A より後に登録）：会話1、発話 "Tomorrow" → assistant plan True、snapshot `status=ok` slots morning `ACT-1`、event `plan`；`save_plan` して `delete_saved`（event `save`・`unsave`）
  - C `EXPC0003`（ja）：会話なし、嗜好なし

- [ ] **Step 2: 失敗するテストを書く**（`tests/test_experiment_export.py`、`pytest.mark.asyncio`、`MemoryRepos()` と `seed`）

```python
async def test_participant_row_counts(repos, seeded):
    (a, b, c) = [participant_row(d) for d in await load_participants(repos, None, None, None)]
    assert a["login_id"] == "EXPA0001" and a["lang"] == "ja" and "display_name" not in a
    assert (a["conversations"], a["user_turns"], a["unanswered_turns"], a["plan_turns"], a["question_turns"]) == (1, 4, 1, 2, 1)
    assert a["turns_to_first_plan"] == 2 and a["snapshots"] == 3
    assert (a["ev_plan"], a["ev_remove"], a["ev_save"], a["ev_route"], a["ev_unsave"]) == (2, 1, 1, 1, 0)
    assert a["remove_too_hard"] == 1 and a["remove_not_interested"] == 0
    assert a["proposed_activities"] == 3 and a["proposed_ids"] == "ACT-1;ACT-2;ACT-3" and a["dismissed_ids"] == "ACT-2"
    assert a["saved_plans"] == 1 and a["saved_activity_ids"] == "ACT-1;ACT-3"
    assert (a["last_plan_status"], a["last_plan_date"]) == ("ok", "2026-11-03")
    assert a["interests_initial"] == "waterfalls" and a["interests_final"] == "waterfalls:1.50;onsen:0.50"
    assert a["registered_at"] == "2026-11-03 10:00:00" and a["active_minutes"] > 0
    assert b["saved_plans"] == 0 and b["ev_unsave"] == 1 and b["lang"] == "en"
    assert (c["conversations"], c["user_turns"], c["snapshots"], c["turns_to_first_plan"], c["interests_final"]) == (0, 0, 0, "", "")

async def test_with_names_adds_display_name(repos, seeded): ...   # 列が login_id の次、値 "A"
async def test_turn_rows(repos, seeded):
    rows = turn_rows(seeded_a)
    assert [r["turn_no"] for r in rows] == [1, 2, 3, 4] and rows[2]["tools"] == "search_knowledge" and rows[2]["citations"] == 1
    assert rows[3]["assistant_text"] == "" and rows[3]["answered_at"] == "" and rows[0]["plan"] is True and rows[0]["plan_status"] == "need_date"
    assert all(r["user_text"] != "" for r in rows) and not any("plan_note" in str(r) for r in rows)
async def test_plan_rows(repos, seeded):
    rows = plan_rows(seeded_a)
    assert [(r["seq"], r["trigger"], r["kind"], r["status"]) for r in rows] == [(1, "chat", "plan", "need_date"), (2, "chat", "plan", "ok"), (3, "plan", "remove", "ok")]
    assert rows[2]["afternoon"] == "ACT-3" and rows[2]["dismissed"] == 1 and rows[2]["saved"] is True and rows[1]["saved"] is False
async def test_event_rows(repos, seeded):
    rows = event_rows(seeded_a)
    assert [r["kind"] for r in rows] == ["plan", "plan", "remove", "save", "route"]
    assert (rows[2]["target"], rows[2]["reason"], rows[2]["action_kind"]) == ("ACT-2", "too_hard", "remove")
    assert '"origin_mode": "station"' in rows[4]["detail"] and rows[0]["target"] == ""
async def test_filters(repos, seeded):   # since = B の登録時刻 → [B, C]; login_ids=["EXPC0003"] → [C]; until = A の登録時刻の翌日 → 全員
async def test_undo_and_restore_count_as_operations(repos, seeded):  # A に snapshot s4 (trigger "undo", undo_of=s3, action {"kind":"undo"}) + event "undo" → ev_undo 1、remove_too_hard は 1 のまま、plan_rows の最後は undo_of == s3
def test_fmt_jst():  # datetime(2026,11,3,1,0,tzinfo=UTC) → "2026-11-03 10:00:00"、None → ""
def test_summary_markdown(...):  # 参加者数・会話数・発話数・snapshot 数・登録数の合計行と、login_id ごとの表の行が含まれる
```

- [ ] **Step 3: 失敗を確認** — `pytest tests/test_experiment_export.py -q` → FAIL（モジュールが無い）
- [ ] **Step 4: `experiment_export.py` を実装する**。決め事：
  - 発話＝`role == "user"` かつ `meta.get("kind") != PLAN_NOTE_KIND`。答え＝同じ会話でその発話の次の `assistant` 行（次の user 行より前）。`plan_turns` は答えの `meta["plan"]` が真、`question_turns` はそれ以外で答えがあるもの
  - `turns_to_first_plan`：全会話の発話を `created_at` 順に並べ、最初の `payload["status"] == "ok"` の snapshot の `created_at` 以前の発話数（無ければ `""`）
  - `ev_<kind>` は `events.kind` の件数（設計書の12種。それ以外の kind は数えない）。却下理由は `events.kind == "remove"` の `data["snapshot_id"]` で結んだ snapshot の `action["reason"]`（無ければ `none`）
  - `proposed_ids` は snapshot の `payload["slots"][*]["activity_id"]`（None を除く）の初出順、`dismissed_ids` は `remove` の `action["activity_id"]` の初出順、`saved_activity_ids` は削除されていない saved の snapshot の slots
  - `interests_initial`：最初の snapshot の `state["interests"]` で `n > 0` のタグ（初出順）。snapshot が無ければ `""`。`interests_final`：嗜好の `interests` を `tag:mean`（小数2桁）で
  - `first_seen`/`last_seen`：発話・assistant・event・snapshot の `created_at` の最小・最大。`active_minutes` は差（分、小数1桁）
  - `plans.csv` の `morning`/`afternoon` は `slot` が一致する `activity_id`、`slots_other` はそれ以外の枠（lunch）。`excluded` は `len(payload["excluded"])`、`dismissed` は `len(payload["dismissed_items"])`、`saved` は削除されていない saved に `snapshot_id` があるか
  - `events.csv` の `target` は `action` の `activity_id` または `name`/`condition`、`reason` は `action["reason"]`、`detail` は `data` から `snapshot_id`/`trigger`/`action_kind`/`undo_of` を除いた残りを `json.dumps(ensure_ascii=False)`（空なら `""`）
- [ ] **Step 5: 通す** — `pytest tests/test_experiment_export.py tests/test_layering.py -q` → PASS
- [ ] **Step 6: Commit** — `feat(export): 参加者・ターン・プラン・操作の集計（純粋な関数）`

---

### Task 3: CLI・Makefile・README

**Files:**
- Create: `backend/app/cli/__init__.py`, `backend/app/cli/export_experiment.py`
- Modify: `backend/tests/test_layering.py`（`cli` に routers と同じ禁止）
- Modify: `Makefile`（`export-experiment`）、`.gitignore`（`export/`）、`README.md:118-131`（「研究者が記録を読むとき」）
- Test: `backend/tests/test_export_cli.py`

**Interfaces:**
- Consumes: Task 2 の `load_participants`・`*_rows`・`*_COLUMNS`・`summary_markdown`；`app.core.startup.init_db`/`get_repos`、`app.core.settings.get_settings`。
- Produces:
  ```python
  def parse_args(argv: list[str]) -> argparse.Namespace   # --out (必須) --since --until --ids --with-names
  async def run(args: argparse.Namespace, repos: Repos, *, now: datetime | None = None) -> int   # 0 正常、2 DB に届かない
  def write_csv(path: Path, columns: Sequence[str], rows: Iterable[Mapping[str, object]]) -> None  # utf-8-sig、True/False は "true"/"false"
  def main(argv: list[str] | None = None) -> int   # init_db → get_repos → run。python -m app.cli.export_experiment
  ```

- [ ] **Step 1: 失敗するテストを書く**

```python
async def test_writes_five_files_with_bom_and_jst(tmp_path, repos, seeded):
    code = await run(parse_args(["--out", str(tmp_path)]), repos)
    assert code == 0 and sorted(p.name for p in tmp_path.iterdir()) == ["events.csv", "participants.csv", "plans.csv", "summary.md", "turns.csv"]
    raw = (tmp_path / "participants.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert [r["login_id"] for r in rows] == ["EXPA0001", "EXPB0002", "EXPC0003"] and rows[0]["registered_at"] == "2026-11-03 10:00:00"
    assert rows[0]["proposed_ids"] == "ACT-1;ACT-2;ACT-3" and rows[2]["turns_to_first_plan"] == ""

async def test_multiline_and_comma_text_survives_csv(tmp_path, repos):  # 発話 'a,b\n"c";d' を入れて turns.csv を DictReader で読み戻すと同じ文字列
async def test_empty_db_gives_headers_only(tmp_path):   # MemoryRepos() のまま → 0 行、ヘッダは PARTICIPANT_COLUMNS、summary.md に「参加者 0 人」、exit 0
async def test_with_names_and_filters(tmp_path, repos, seeded):   # --with-names → display_name 列が login_id の次; --ids EXPC0003 → 1 行; --since 2026-11-04 → 0 行
async def test_db_unreachable_exits_2(tmp_path, capsys):   # list_users が OSError を投げる Repos → 2、stderr に1行
def test_cli_layer_rules():  # tests/test_layering.py の _assert_layer("cli", FORBIDDEN_IN_ROUTERS)
```

- [ ] **Step 2: 失敗を確認** — `pytest tests/test_export_cli.py -q` → FAIL
- [ ] **Step 3: `export_experiment.py` を実装する**（`--since`/`--until` は JST の日付、`until` はその日の終わりまで；`summary.md` の `filters` に指定値を写す；DB の例外は `app.core.errors.DB_ERRORS` と `OSError` を捕まえて stderr 1行・終了 2）。`main` は `asyncio.run` で `init_db(settings)` → `get_repos()` → `run`。`test_layering.py` に `test_cli_goes_through_usecases` を足す
- [ ] **Step 4: Makefile・.gitignore・README**：
  ```make
  export-experiment: ## 実験の記録を CSV に書き出す（./export/<日時>/。SINCE=YYYY-MM-DD IDS=A,B で絞る）
  	@out=export/$$(date +%Y%m%d-%H%M%S); mkdir -p $$out; \
  	$(COMPOSE) exec -T backend python -m app.cli.export_experiment --out /tmp/export \
  	  $(if $(SINCE),--since $(SINCE),) $(if $(UNTIL),--until $(UNTIL),) $(if $(IDS),--ids $(IDS),) $(if $(WITH_NAMES),--with-names,) \
  	  && $(COMPOSE) cp backend:/tmp/export/. $$out && echo "書き出し: $$out"
  ```
  README の「研究者が記録を読むとき」を `make export-experiment` の説明（ファイルの一覧・絞り込み・「参加者が終わったあとに走らせる。その時点の記録」）に置き換え、SQL の例は「生で見たいとき」として残す
- [ ] **Step 5: 通す** — `pytest tests/test_export_cli.py tests/test_experiment_export.py tests/test_layering.py -q` → PASS。`make -n export-experiment` が展開できる
- [ ] **Step 6: Commit** — `feat(export): make export-experiment（CLI・README）`

---

### Task 4: 事実の答えが消えない（修正 B）

**Files:**
- Modify: `backend/app/usecases/chat_turn.py:1242-1275`（`plan_mode` の分岐）と 1133-1180 付近（`plan_day` の前に流れた本文・猶予窓の文を取れるようにする）
- Test: `backend/tests/test_chat_plan.py`

**Interfaces:**
- Consumes: 既存 `_fact_paragraph(text, tool_texts, user_text, messages, rewrite_llm, settings) -> str`、`FACT_NOT_GROUNDED`、`asks_fact_beyond_plan`、`tools_used`（順序つき）、`SEARCH_TOOL_NAMES`、`plan_answer_text`。
- Produces: `def keeps_fact_before_question(payload: PlanPayload, tools_used: Sequence[str], text_before_plan: str) -> bool`（設計書 §4.2 の3条件。`chat_turn.py` の module-level 関数、純粋）。

- [ ] **Step 1: 失敗するテストを書く**（`tests/test_chat_plan.py` の流儀。`SEARCH_STEP` → 本文 → `plan_day`（日付なし）の台本。`store` は `FakeStore` で `hit` を返す）

```python
FACT = "獅子ヶ鼻湿原は入山14時・下山16時までが目安です（出典: 09_獅子ヶ鼻.md > 2. 注意）。"
NEED_DATE_STEP = {"tool_calls": [{"name": "plan_day", "id": "c2", "args": {"interest_changes": [{"tag": "waterfalls", "direction": "like", "strength": "weak", "evidence": "散策"}]}}]}

async def test_fact_before_need_date_is_kept(store):
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"preamble": FACT, **NEED_DATE_STEP}, {"content": " "}])
    events = await collect(messages=[{"role": "user", "content": "獅子ヶ鼻湿原を一人で早朝に散策したいのですが"}], llm=llm, store=store, plan_turn=turn(), settings=Settings(answer_check_enabled=False))
    (p,) = only(events, "plan"); assert p["status"] == "need_date"
    (rep,) = only(events, "answer_replace")
    assert rep["text"].startswith(plan_answer_text(turn_obj.latest, ...)) and rep["text"].endswith(FACT) and "\n\n" in rep["text"]
    assert rep["reasons"] == ["plan_updated"]

async def test_fact_before_need_time_is_kept(store): ...        # date_text="明日" を渡す台本 → need_time、同じ形
async def test_no_search_before_plan_day_keeps_old_behaviour(store):   # SEARCH_STEP なし、preamble あり → 聞き返しだけ（既存 test_preamble_before_plan_day_is_not_shown と同じ）
async def test_narration_only_preamble_gives_question_only(store):     # preamble "それでは日程を決めてプランを組みますね。" → 聞き返しだけ
async def test_ok_plan_discards_llm_text_even_after_search(store):     # SEARCH_STEP → preamble FACT → PLAN_STEP（10月18日、ok）→ 説明文だけ
async def test_not_grounded_fact_is_dropped(store, monkeypatch):       # answer_check_enabled=True で repair_turn_answer を FACT_NOT_GROUNDED を返す偽物に → 聞き返しだけ
async def test_fact_before_need_date_english(store):                   # plan_turn=turn(lang="en")、英語の FACT → 英語の聞き返し + "\n\n" + FACT
def test_keeps_fact_before_question_rules():
    need = PlanPayload(status="need_date", ...); ok = ...
    assert keeps_fact_before_question(need, ["search_knowledge", "plan_day"], "x")
    assert not keeps_fact_before_question(need, ["plan_day", "search_knowledge"], "x")   # 検索が後
    assert not keeps_fact_before_question(need, ["plan_day"], "x")
    assert not keeps_fact_before_question(need, ["grep_knowledge", "plan_day"], "  ")
    assert not keeps_fact_before_question(ok, ["grep_knowledge", "plan_day"], "x")
```

- [ ] **Step 2: 失敗を確認** — `pytest tests/test_chat_plan.py -q -k "fact_before or narration_only or not_grounded or keeps_fact"` → FAIL
- [ ] **Step 3: 実装する**。`plan_day` の前に LLM が書いた本文を1つの文字列で持つ（流れた前置き＝`answer` に入った文、猶予窓に残っていた文＝`streamer.close` の戻り。`plan_mode` になる直前の生成のもの）。`plan_mode` の分岐で `fact = ""` の決め方を `asks_fact_beyond_plan(turn.user_text) or keeps_fact_before_question(payload, tools_used, text_before)` に広げ、後者のときは `_fact_paragraph(text_before, ...)` を使い、結果が `FACT_NOT_GROUNDED` と同じなら `fact = ""`。本文は `plan_text + "\n\n" + fact`（既存の順序）。`turn.question` の経路（1193 行）は触らない
- [ ] **Step 4: 通す** — `pytest tests/test_chat_plan.py tests/test_chat_turn.py tests/test_plan_day.py tests/test_layering.py tests/test_prompt_budget.py -q -s` → PASS、6393
- [ ] **Step 5: Commit** — `fix(chat): 事実の答えのあとの日付・時刻の聞き返しで答えを消さない`

---

### Task 5: 通しの確認・評価・文書

**Files:**
- Modify: `docs/21_stage2_design.md`（§21.8 新設、§21.7 の残る制限から S044 の行（:1579 付近）を外す）、`CHANGELOG.md`、`README.md`（必要なら）
- Test: 評価（コンテナ内）、実 DB への書き出し

- [ ] **Step 1: backend を作り直す** — `docker compose build -q backend && docker compose up -d --no-deps backend`、`docker compose logs backend --tail 20` が正常
- [ ] **Step 2: S044 を3回** — 計画7 Task 6 と同じ方法（compose のネットワーク上のコンテナで `eval/shishigahana_eval.py --ids S044 --run-name p8-s044-N`）→ 3/3 正解で、答えに入山・下山の時刻とクマの注意が残る
- [ ] **Step 3: 64問・46問を1回ずつ** — `p8-64`・`p8-46`。基準：64問 64/64（§21.7 の 63/64 から S044 が戻る）、46問 E1 ≥ 0.964（E01）・E3 ≥ 0.83・E4a/b 1.00・E4c 0・E5 1.00。外れた id をすべて記録、プロンプトは変えない
- [ ] **Step 4: 実 DB で書き出す** — `make export-experiment` → `export/<日時>/` に5ファイル。`participants.csv` を `python -c "import csv..."` で読み、Playwright で作った利用者（例 `T37CXSVD`・`9HBDMLKW`）の行の `plan_turns`・`saved_plans` が §21.7 の通し（英語の一連：登録1件）と合う。`summary.md` を目で確認
- [ ] **Step 5: 回帰** — `cd backend && .venv/bin/python -m pytest -q`、`-m slow`、`tests/test_prompt_budget.py -q -s`（6393）、`cd frontend && npm run typecheck && npm run lint && npm test -s && npm run build`
- [ ] **Step 6: 文書** — §21.8（作ったもの、列の定義（設計書 §3.2 の写し）、`interests_initial` の近似の注記、修正 B の規則と3条件、テスト数、S044 ×3・64問・46問の数、残る制限）、§21.7 の S044 の行を外す、CHANGELOG に1項目、README の記述を最終形に
- [ ] **Step 7: Commit** — `docs: 計画8（実験データの書き出しと事実の答えの保持）の記録と確認`
