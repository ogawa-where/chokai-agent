"""会話・プランの保存と /chat /plan の切替（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.3）。

DB は使わない：MemoryRepos を set_repos で差す。TestClient をコンテキストマネージャで使わない＝lifespan
（DB 移行・インデックス構築）を走らせない。/chat の usecase（stream_chat_turn）は router のモジュールで
差し替え、/plan の build_plan は固定の現在時刻・晴れの気象で組む（ネットワークを使わない）。
"""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DataError, IntegrityError, OperationalError

from app.catalog.activity_store import get_planning_data
from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import chat as chat_router
from app.schemas.plan import PlanPayload, PlanState
from app.usecases import accounts, conversations, plan_action, turn_prep, user_preferences
from app.usecases.planning.apply.restore import attach_dismissed
from app.usecases.planning.run.engine import plan
from app.usecases.state_merge import split_state
from tests.planning_fakes import NOW, fair, state

DAY = date(2026, 10, 18)
T0 = datetime(2026, 10, 17, 1, 0, tzinfo=UTC)


# --- 道具 ----------------------------------------------------------------------


@pytest.fixture
def repos():
    conversations._cancelled_turns.clear()
    conversations._completed_cancellations.clear()
    r = MemoryRepos()
    set_repos(r)
    yield r
    set_repos(None)


@pytest.fixture
def client(repos):
    return TestClient(create_app())


@pytest.fixture(autouse=True)
def fixed_build_plan(monkeypatch):
    """/plan の build_plan を、固定の現在時刻・晴れの気象で組む決定的なものに差し替える。"""
    data = get_planning_data()

    async def fake_build_plan(st, action=None, *, now=None, settings=None, lang="ja"):
        return attach_dismissed(plan(st, NOW, fair(DAY), action, data=data, lang=lang), data, lang)

    monkeypatch.setattr(plan_action, "build_plan", fake_build_plan)


def _register(client, name: str = "はるか") -> dict:
    res = client.post("/auth/register", json={"display_name": name})
    assert res.status_code == 201, res.text
    return res.json()


async def _user(repos, name: str = "はるか") -> accounts.UserRow:
    user, _ = await accounts.register(repos, name, "ja", T0)
    return user


def _payload(st: PlanState | None = None) -> PlanPayload:
    data = get_planning_data()
    return attach_dismissed(plan(st or state(DAY), NOW, fair(DAY), data=data), data)


def parse_sse(body: str) -> list[tuple[str, dict]]:
    out = []
    for block in body.strip().split("\n\n"):
        lines = block.splitlines()
        out.append((lines[0].removeprefix("event: "), json.loads(lines[1].removeprefix("data: "))))
    return out


DONE = {"event": "done", "data": {"finish_reason": "stop", "citations": [{"doc": "a.md", "heading_path": ["x"]}],
                                  "tool_calls": 1, "context_chars_used": 100,
                                  "highlights": [{"start": 0, "end": 2, "kind": "plan", "text": "最終"}]}}


@pytest.fixture
def scripted(monkeypatch):
    """router の stream_chat_turn を差し替える。script に events の列を積むと1ターンごとに1つ流す。"""
    calls: list[dict] = []
    script: list[list[dict]] = []

    async def fake_stream(messages, **kwargs):
        calls.append({"messages": list(messages), **kwargs})
        events = script.pop(0) if script else [{"event": "token", "data": {"text": "はい"}}, DONE]
        for ev in events:
            yield ev

    monkeypatch.setattr(chat_router, "stream_chat_turn", fake_stream)
    return calls, script


def _acts(repos):
    """計画33 で ok のプランごとに activity_count が1件増えた。操作の event だけを数える。"""
    return [e for e in repos._events if e.kind != "activity_count"]


def _plan_turn_events(payload: PlanPayload) -> list[dict]:
    return [
        {"event": "tool_start", "data": {"id": "r1", "tool": "plan_day", "label": "プランを組んでいます"}},
        {"event": "plan", "data": payload.model_dump(mode="json")},
        {"event": "tool_end", "data": {"id": "r1", "tool": "plan_day", "hit_count": 3}},
        {"event": "token", "data": {"text": "前置き"}},
        {"event": "token", "data": {"text": "の文"}},
        {"event": "answer_replace", "data": {"text": "最終の文", "reasons": ["plan_updated"]}},
        DONE,
    ]


# --- prepare_turn（単体） ---------------------------------------------------------


@pytest.mark.asyncio
async def test_prepare_turn_creates_a_conversation_with_title_and_one_user_message(repos):
    user = await _user(repos)
    text = "鳥海山の近くで子どもと楽しめるところを教えてください。できれば水辺がいいです"
    prep = await turn_prep.prepare_turn(repos, user, None, text, T0)
    assert prep.conversation.user_id == user.id
    assert prep.conversation.title == text[:30]
    assert [(m.role, m.content) for m in prep.messages] == [("user", text)]
    assert prep.plan_state is None  # 嗜好も snapshot も無い
    rows = await repos.list_messages(prep.conversation.id)
    assert [(r.id, r.role, r.content) for r in rows] == [(prep.user_message_id, "user", text)]
    assert rows[0].meta == {}


@pytest.mark.asyncio
async def test_prepare_turn_plan_state_carries_preferences(repos):
    user = await _user(repos)
    await user_preferences.set_onboarding_interests(repos, user.id, ["water"])
    prep = await turn_prep.prepare_turn(repos, user, None, "どこがいい？", T0)
    assert prep.plan_state is not None
    assert "water" in prep.plan_state.interests


@pytest.mark.asyncio
async def test_prepare_turn_merges_latest_snapshot_and_preferences(repos):
    """旧 test_plan_state_is_passed_through の移し替え：会話の最新 snapshot の state が usecase へ渡る。"""
    user = await _user(repos)
    first = await turn_prep.prepare_turn(repos, user, None, "10月18日に", T0)
    await turn_prep.record_plan(repos, first, _payload(state(DAY, has_car=False)), trigger="chat")
    await user_preferences.set_onboarding_interests(repos, user.id, ["food"])
    prep = await turn_prep.prepare_turn(repos, user, first.conversation.id, "もっと楽にして", T0)
    assert prep.conversation.id == first.conversation.id
    assert prep.plan_state.conditions.visit_date.value == DAY
    assert prep.plan_state.conditions.has_car.value is False
    assert "food" in prep.plan_state.interests  # 嗜好は会話の外から上書き


@pytest.mark.asyncio
async def test_prepare_turn_trims_to_20_turns_and_starts_with_user(repos):
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "t")
    for i in range(21):
        await repos.add_message(conv.id, "user", f"質問{i}", {})
        await repos.add_message(conv.id, "assistant", f"答え{i}", {})
    prep = await turn_prep.prepare_turn(repos, user, conv.id, "新しい質問", T0)
    assert len(prep.messages) <= 2 * turn_prep.HISTORY_MAX_TURNS
    assert prep.messages[0].role == "user"
    assert prep.messages[-1].content == "新しい質問"
    assert "質問0" not in [m.content for m in prep.messages]
    assert len(await repos.list_messages(conv.id)) == 43  # 保存は切り詰めない


@pytest.mark.asyncio
async def test_prepare_turn_trims_by_chars(repos):
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "t")
    for _ in range(3):
        await repos.add_message(conv.id, "user", "あ" * 10_000, {})
        await repos.add_message(conv.id, "assistant", "い" * 10_000, {})
    prep = await turn_prep.prepare_turn(repos, user, conv.id, "最後", T0)
    assert sum(len(m.content) for m in prep.messages) <= turn_prep.HISTORY_MAX_CHARS
    assert prep.messages[0].role == "user" and prep.messages[-1].content == "最後"


@pytest.mark.asyncio
async def test_prepare_turn_merges_consecutive_same_role(repos):
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "t")
    await repos.add_message(conv.id, "user", "10月18日に", {})
    await repos.add_message(conv.id, "assistant", "組みました", {})
    await repos.add_message(conv.id, "user", "（プランを更新しました：水辺を多めにしました）", {"kind": "plan_note"})
    prep = await turn_prep.prepare_turn(repos, user, conv.id, "駐車場は？", T0)
    assert [m.role for m in prep.messages] == ["user", "assistant", "user"]
    assert prep.messages[-1].content == "（プランを更新しました：水辺を多めにしました）\n駐車場は？"


@pytest.mark.asyncio
async def test_prepare_turn_rejects_another_users_conversation(repos):
    owner = await _user(repos, "A")
    other = await _user(repos, "B")
    conv = await repos.create_conversation(owner.id, "t")
    with pytest.raises(conversations.ConversationNotFound):
        await turn_prep.prepare_turn(repos, other, conv.id, "x", T0)
    assert await repos.list_messages(conv.id) == []


# --- /chat ----------------------------------------------------------------------


def test_chat_without_login_is_401_before_sse(client, scripted):
    calls, _ = scripted
    res = client.post("/chat", json={"message": "こんにちは"})
    assert res.status_code == 401
    assert res.headers["content-type"].startswith("application/json")
    assert calls == []


def test_chat_plan_turn_saves_snapshot_prefs_and_final_answer(client, repos, scripted):
    calls, script = scripted
    _register(client)
    st = state(DAY)
    st.interests = {}
    from app.usecases.planning.apply.preferences import W_CHIP, observe
    observe(st, "water", 2.0, W_CHIP)
    payload = _payload(st)
    script.append(_plan_turn_events(payload))

    res = client.post("/chat", json={"message": "10月18日に水辺へ"})
    assert res.status_code == 200
    events = parse_sse(res.text)
    # イベントはそのまま流す
    assert [n for n, _ in events] == ["turn", "tool_start", "plan", "tool_end", "token", "token", "answer_replace", "done"]
    # 流す plan には書いた snapshot の id が載る（登録で使う：§5.1 C）。それ以外は usecase のまま
    assert events[2][1] == {**payload.model_dump(mode="json"), "snapshot_id": events[2][1]["snapshot_id"]}
    assert events[2][1]["snapshot_id"] is not None
    conv_id = int(res.headers["x-conversation-id"])

    user_id = next(iter(repos._users))
    snap = asyncio_run(repos.latest_snapshot(conv_id))
    assert snap.seq == 1 and snap.trigger == "chat" and snap.action is None
    assert snap.payload == payload.model_dump(mode="json")
    prefs_part, conv_part = split_state(payload.plan_state)
    assert snap.state == conv_part
    assert asyncio_run(repos.get_preferences(user_id)) == prefs_part
    assert "water" in prefs_part["interests"]

    msgs = asyncio_run(repos.list_messages(conv_id))
    assert [(m.role, m.content) for m in msgs] == [("user", "10月18日に水辺へ"), ("assistant", "最終の文")]
    meta = msgs[1].meta
    assert meta["snapshot_id"] == snap.id
    assert meta["plan"] is True
    assert meta["replace_reasons"] == ["plan_updated"]
    assert meta["highlights"] == DONE["data"]["highlights"]
    assert meta["highlight_count"] == 1
    history = client.get(f"/conversations/{conv_id}").json()
    assert history["messages"][1]["meta"] == meta
    assert meta["citations"] == DONE["data"]["citations"]
    assert meta["tools"] == [{"tool": "plan_day", "hit_count": 3}]

    # 2ターン目：同じ会話の履歴と、保存した state が usecase へ渡る（旧 test_history_is_passed_through）
    res2 = client.post("/chat", json={"conversation_id": conv_id, "message": "駐車場は？"})
    assert res2.status_code == 200
    second = calls[1]
    assert [(m.role, m.content) for m in second["messages"]] == [
        # 計画30：保留中の問い（何人で行きますか？）は次の発話の前に assistant として残り、履歴では前の答えに合わさる
        ("user", "10月18日に水辺へ"), ("assistant", "［前のプラン：記録済み］最終の文\n何人で行きますか？"), ("user", "駐車場は？")]
    assert second["plan_state"].conditions.visit_date.value == DAY
    assert "water" in second["plan_state"].interests
    # 表示中のプラン＝保存した snapshot の payload（§4.3）。1ターン目は snapshot が無いので None
    assert calls[0]["plan_payload"] is None
    # snapshot_id は保存した行には無く、読み込むときに今の snapshot の id を入れる（計画4 リベース R1）
    # 計画80・81：読み込み時に付く案の比較用の材料（exclude=True）は比べない
    assert second["plan_payload"].model_dump() == PlanPayload.model_validate(
        {**payload.model_dump(mode="json"), "snapshot_id": snap.id}).model_dump()


def test_chat_streams_sse_with_required_headers_and_tokens_are_saved(client, repos, scripted):
    _register(client)
    res = client.post("/chat", json={"message": "鳥海山の標高は？"})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    conv_id = int(res.headers["x-conversation-id"])
    msgs = asyncio_run(repos.list_messages(conv_id))
    assert [(m.role, m.content) for m in msgs] == [("user", "鳥海山の標高は？"), ("assistant", "はい")]
    assert msgs[1].meta["plan"] is False and msgs[1].meta["snapshot_id"] is None
    assert asyncio_run(repos.latest_snapshot(conv_id)) is None


def test_chat_error_event_saves_no_answer(client, repos, scripted):
    _, script = scripted
    _register(client)
    script.append([{"event": "token", "data": {"text": "途中"}},
                   {"event": "error", "data": {"message": "失敗", "recoverable": True}}])
    res = client.post("/chat", json={"message": "質問"})
    assert [n for n, _ in parse_sse(res.text)] == ["turn", "token", "error"]
    msgs = asyncio_run(repos.list_messages(int(res.headers["x-conversation-id"])))
    assert [m.role for m in msgs] == ["user"]


def test_chat_mid_stream_save_failure_is_an_error_event_and_saves_nothing(client, repos, scripted, monkeypatch):
    _, script = scripted
    _register(client)
    script.append(_plan_turn_events(_payload()))

    async def boom(*a, **kw):
        raise RuntimeError("db down")

    monkeypatch.setattr(repos, "add_snapshot", boom)
    res = client.post("/chat", json={"message": "10月18日に"})
    assert res.status_code == 200
    names = [n for n, _ in parse_sse(res.text)]
    assert names == ["turn", "tool_start", "error"]
    conv_id = int(res.headers["x-conversation-id"])
    assert asyncio_run(repos.latest_snapshot(conv_id)) is None
    assert [m.role for m in asyncio_run(repos.list_messages(conv_id))] == ["user"]
    assert asyncio_run(repos.get_preferences(next(iter(repos._users)))) is None


def test_chat_with_another_users_conversation_is_404(client, repos, scripted):
    _register(client, "A")
    conv_id = client.post("/conversations").json()["conversation"]["id"]
    other = TestClient(client.app)
    _register(other, "B")
    assert other.post("/chat", json={"conversation_id": conv_id, "message": "x"}).status_code == 404
    res = other.post("/chat", json={"conversation_id": 9999, "message": "x"})
    assert res.status_code == 404 and res.json()["detail"] == "会話が見つかりません"
    assert res.headers["X-Error-Code"] == "conversation_not_found"  # 最終レビュー I3


class FailingRepos(MemoryRepos):
    """DB 停止の模擬：fail を立てると、すべての読み書きが例外を投げる。"""

    fail = False

    def __getattribute__(self, name):
        attr = super().__getattribute__(name)
        if not name.startswith("_") and callable(attr) and super().__getattribute__("fail"):
            async def broken(*a, **kw):
                raise ConnectionError("db down")
            return broken
        return attr


def test_chat_is_503_when_repos_fail(scripted):
    calls, _ = scripted
    repos = FailingRepos()
    set_repos(repos)
    try:
        c = TestClient(create_app())
        _register(c)
        repos.fail = True
        res = c.post("/chat", json={"message": "こんにちは"})
        assert res.status_code == 503
        assert "detail" in res.json()
        assert calls == []
    finally:
        set_repos(None)


def test_chat_is_503_when_only_conversation_store_fails(client, repos, scripted, monkeypatch):
    _register(client)

    async def boom(*a, **kw):
        raise ConnectionError("db down")

    monkeypatch.setattr(repos, "create_conversation", boom)
    res = client.post("/chat", json={"message": "こんにちは"})
    assert res.status_code == 503


def _failing_client(exc: Exception):
    """repos の全メソッドが exc を投げるクライアント（登録は fail を立てる前に済ませる）。"""
    class Boom(MemoryRepos):
        fail = False

        def __getattribute__(self, name):
            attr = super().__getattribute__(name)
            if not name.startswith("_") and callable(attr) and super().__getattribute__("fail"):
                if name == "transaction":  # transaction() は非同期のコンテキストマネージャ：入る時点で失敗する（接続できない）
                    @asynccontextmanager
                    async def broken_tx():
                        raise exc
                        yield
                    return broken_tx
                async def broken(*a, **kw):
                    raise exc
                return broken
            return attr

    r = Boom()
    set_repos(r)
    return r, TestClient(create_app(), raise_server_exceptions=False)


def test_plan_is_503_when_repos_fail(scripted):
    try:
        r, c = _failing_client(ConnectionError("db down"))
        _register(c)
        r.fail = True
        res = c.post("/plan", json={"conversation_id": 1})
        assert res.status_code == 503
        assert res.json() == {"detail": "保存先に接続できません。しばらくしてからもう一度お試しください。", "code": "db_unavailable"}
    finally:
        set_repos(None)


def test_register_is_503_when_repos_fail():
    try:
        r, c = _failing_client(OperationalError("select 1", {}, ConnectionError("db down")))
        r.fail = True
        res = c.post("/auth/register", json={"display_name": "はるか"})
        assert res.status_code == 503
        assert "detail" in res.json()
    finally:
        set_repos(None)


def test_plan_programming_error_is_500_not_masked_as_503(scripted):
    try:
        r, c = _failing_client(RuntimeError("bug"))
        _register(c)
        conv_id = c.post("/conversations").json()["conversation"]["id"]
        r.fail = True
        res = c.post("/plan", json={"conversation_id": conv_id})
        assert res.status_code == 500
    finally:
        set_repos(None)


# --- /plan ----------------------------------------------------------------------


def _chat_with_plan(client, scripted, payload: PlanPayload | None = None) -> int:
    _, script = scripted
    script.append(_plan_turn_events(payload or _payload()))
    res = client.post("/chat", json={"message": "10月18日に"})
    assert res.status_code == 200
    return int(res.headers["x-conversation-id"])


def test_plan_chip_adds_a_snapshot_and_one_plan_note(client, repos, scripted):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    res = client.post("/plan", json={"conversation_id": conv_id,
                                     "action": {"kind": "chip", "chip_id": "more:water"}})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["conversation_id"] == conv_id
    snaps = asyncio_run(repos.list_snapshots(conv_id))
    assert [s.seq for s in snaps] == [1, 2]
    assert snaps[-1].id == body["snapshot_id"]
    assert snaps[-1].trigger == "plan"
    assert snaps[-1].action == {"kind": "chip", "chip_id": "more:water"}
    # 保存した payload は応答と同じ（snapshot_id は書いた後に立てるので保存側には入らない）
    assert snaps[-1].payload == {**body["plan"], "snapshot_id": None}
    assert body["plan"]["snapshot_id"] == snaps[-1].id
    notes = [m for m in asyncio_run(repos.list_messages(conv_id)) if m.meta.get("kind") == "plan_note"]
    assert len(notes) == 1
    assert notes[0].role == "user"
    assert notes[0].content == f"（プランを更新しました：{body['plan']['change_note']}）"
    assert body["plan"]["change_note"]


def test_plan_note_without_change_note(client, repos, scripted):
    """変化の文が無ければ plan_note の行は保存しない（フロントも出さない）。"""
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    before = len(asyncio_run(repos.list_messages(conv_id)))
    body = client.post("/plan", json={"conversation_id": conv_id}).json()
    assert body["plan"]["change_note"] is None
    msgs = asyncio_run(repos.list_messages(conv_id))
    assert len(msgs) == before
    assert [m for m in msgs if m.meta.get("kind") == "plan_note"] == []


def test_plan_note_text_trims_and_skips_blank():
    assert plan_action.plan_note_text(None) is None
    assert plan_action.plan_note_text("  \n") is None
    assert plan_action.plan_note_text(" 水辺を増やしました ") == "（プランを更新しました：水辺を増やしました）"


def test_preferences_carry_over_to_another_conversation(client, repos, scripted):
    """会話A の「もっと水辺を」が、会話B の recompute に効く（§4.3 の合成）。"""
    _register(client)
    conv_a = _chat_with_plan(client, scripted)
    assert client.post("/plan", json={"conversation_id": conv_a,
                                      "action": {"kind": "chip", "chip_id": "more:water"}}).status_code == 200
    conv_b = client.post("/conversations").json()["conversation"]["id"]
    assert conv_b != conv_a
    res = client.post("/plan", json={"conversation_id": conv_b, "action": {"kind": "recompute"}})
    assert res.status_code == 200, res.text
    water = res.json()["plan"]["plan_state"]["interests"]["water"]
    assert water["mean"] > 0
    # B の snapshot に A の日付は持ち越さない（会話ごとの項目）
    assert res.json()["plan"]["plan_state"]["conditions"]["visit_date"]["value"] is None


def test_plan_requires_login_and_own_conversation(client, repos, scripted):
    assert client.post("/plan", json={"conversation_id": 1}).status_code == 401
    _register(client, "A")
    conv_id = client.post("/conversations").json()["conversation"]["id"]
    other = TestClient(client.app)
    _register(other, "B")
    assert other.post("/plan", json={"conversation_id": conv_id}).status_code == 404
    assert asyncio_run(repos.list_snapshots(conv_id)) == []


def test_plan_bad_action_is_422_and_saves_nothing(client, repos, scripted):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    res = client.post("/plan", json={"conversation_id": conv_id,
                                     "action": {"kind": "chip", "chip_id": "more:nope"}})
    assert res.status_code == 422
    assert len(asyncio_run(repos.list_snapshots(conv_id))) == 1


# --- events（G1：利用者をまたぐ記録。snapshot 1つにつき1件） -------------------------


def test_chat_plan_turn_writes_one_plan_event(client, repos, scripted):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    snap = asyncio_run(repos.latest_snapshot(conv_id))
    assert len(_acts(repos)) == 1
    ev = _acts(repos)[0]
    assert ev.kind == "plan"
    assert ev.user_id == next(iter(repos._users))
    assert ev.conversation_id == conv_id
    assert ev.data == {"snapshot_id": snap.id, "trigger": "chat", "action_kind": None, "undo_of": None}


def test_plan_chip_writes_one_chip_event(client, repos, scripted):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    repos._events.clear()
    res = client.post("/plan", json={"conversation_id": conv_id,
                                     "action": {"kind": "chip", "chip_id": "more:water"}})
    assert res.status_code == 200, res.text
    assert len(_acts(repos)) == 1
    ev = _acts(repos)[0]
    assert ev.kind == "chip"
    assert ev.conversation_id == conv_id
    assert ev.user_id == next(iter(repos._users))
    assert ev.data == {"snapshot_id": res.json()["snapshot_id"], "trigger": "plan", "action_kind": "chip",
                          "undo_of": None}


def test_plan_without_action_writes_plan_event(client, repos, scripted):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    repos._events.clear()
    res = client.post("/plan", json={"conversation_id": conv_id})
    assert res.status_code == 200
    assert [(e.kind, e.data["action_kind"]) for e in _acts(repos)] == [("plan", None)]


def test_event_write_failure_does_not_fail_the_turn(client, repos, scripted, monkeypatch):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)

    async def boom(*a, **kw):
        raise ConnectionError("db down")

    monkeypatch.setattr(repos, "add_event", boom)
    res = client.post("/plan", json={"conversation_id": conv_id,
                                     "action": {"kind": "chip", "chip_id": "more:water"}})
    assert res.status_code == 200, res.text
    assert asyncio_run(repos.latest_snapshot(conv_id)).id == res.json()["snapshot_id"]
    # /chat のプランのターンも止めない
    _, script = scripted
    script.append(_plan_turn_events(_payload()))
    res2 = client.post("/chat", json={"conversation_id": conv_id, "message": "もう一度"})
    assert [n for n, _ in parse_sse(res2.text)][-1] == "done"


# --- /conversations ----------------------------------------------------------------


def test_conversations_endpoints(client, repos, scripted):
    assert client.get("/conversations/latest").status_code == 401
    _register(client)
    assert client.get("/conversations/latest").status_code == 404
    created = client.post("/conversations")
    assert created.status_code == 201
    conv = created.json()["conversation"]
    assert conv["title"] == "新しい相談"
    assert created.json()["messages"] == [] and created.json()["plan"] is None
    assert created.json()["snapshot_id"] is None
    assert client.get("/conversations/latest").json()["conversation"]["id"] == conv["id"]

    conv_id = _chat_with_plan(client, scripted)
    latest = client.get("/conversations/latest").json()
    assert latest["conversation"]["id"] == conv_id
    detail = client.get(f"/conversations/{conv_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert [(m["role"], m["content"]) for m in body["messages"]] == [("user", "10月18日に"), ("assistant", "最終の文")]
    assert body["messages"][1]["meta"]["plan"] is True
    snap = asyncio_run(repos.latest_snapshot(conv_id))
    assert body["snapshot_id"] == snap.id
    # 送り出す payload はどれも snapshot_id を持つ（計画3 最終レビュー M1）。保存した行には入らない。
    assert body["plan"] == {**snap.payload, "snapshot_id": snap.id}
    assert body["plan"]["snapshot_id"] == body["snapshot_id"]
    assert snap.payload["snapshot_id"] is None

    other = TestClient(client.app)
    _register(other, "B")
    assert other.get(f"/conversations/{conv_id}").status_code == 404
    assert other.get("/conversations/9999").status_code == 404
    assert other.get("/conversations/latest").status_code == 404


def asyncio_run(coro):
    return asyncio.run(coro)


@pytest.mark.asyncio
async def test_prepare_turn_ignores_a_snapshot_payload_it_cannot_read(repos):
    """スキーマが変わって読めない snapshot でも、ターンは落とさずプランの要約なしで進む。"""
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "t")
    await repos.add_snapshot(conv.id, {"broken": True}, {}, None, "chat", None)
    prep = await turn_prep.prepare_turn(repos, user, conv.id, "こんにちは", T0)
    assert prep.plan_payload is None
    assert prep.messages[-1].content == "こんにちは"



# --- 利用者の言語（計画6 Task 4。設計書 2026-10-17 §7） -------------------------------------
# users.lang はプラン・注記・見出し・道順の誤り・登録名などコードが書く文の言語。LLM の答えは発話の言語のまま。

import re

from app.core.settings import Settings
from app.routers import route as route_router
from tests.chat_fakes import ANSWER, SEARCH_STEP, ScriptedChatModel, store
from tests.test_chat_plan import MSG, PLAN_STEP

JA_CHARS = re.compile(r"[ぁ-ゖァ-ヺ一-龯]")
EN_HEADERS = {"Accept-Language": "en-US,en;q=0.9"}


def _no_ja(s: str, titles=()) -> bool:
    for title in sorted(titles, key=len, reverse=True):
        s = s.replace(title, "")
    return not JA_CHARS.search(re.sub(r'"[^"]*"', "", s))


def _register_en(client, name: str = "Haruka") -> dict:
    res = client.post("/auth/register", json={"display_name": name}, headers=EN_HEADERS)
    assert res.status_code == 201, res.text
    return res.json()


@pytest.mark.parametrize("header,lang", [
    ("en-US,en;q=0.9", "en"), ("en", "en"), ("EN-gb", "en"), ("ja-JP", "ja"), ("ja,en;q=0.8", "ja"),
    # 最終レビュー I2：ja* だけが日本語。ほかの言語（中・韓・独・仏・でたらめな値）は英語。無い・空は日本語
    ("fr-FR,en;q=0.5", "en"), ("zh-CN,zh;q=0.9", "en"), ("ko-KR", "en"), ("de-DE,de;q=0.9", "en"),
    ("JA", "ja"), ("garbage!!", "en"), ("*", "en"), (None, "ja"), ("", "ja"), ("   ", "ja"),
])
def test_register_lang_follows_the_first_accept_language_tag(client, header, lang):
    headers = {"Accept-Language": header} if header is not None else {}
    assert client.post("/auth/register", json={"display_name": "x"}, headers=headers).status_code == 201
    assert client.get("/auth/me").json()["lang"] == lang


def test_put_lang_switches_and_validates(client, repos):
    assert client.put("/auth/lang", json={"lang": "en"}).status_code == 401
    _register(client)
    assert client.get("/auth/me").json()["lang"] == "ja"
    res = client.put("/auth/lang", json={"lang": "en"})
    assert res.status_code == 204 and res.content == b""
    assert client.get("/auth/me").json()["lang"] == "en"
    for bad in ("fr", "", "EN", None):
        assert client.put("/auth/lang", json={"lang": bad}).status_code == 422
    assert client.put("/auth/lang", json={}).status_code == 422
    assert client.get("/auth/me").json()["lang"] == "en"
    assert client.put("/auth/lang", json={"lang": "ja"}).status_code == 204
    assert client.get("/auth/me").json()["lang"] == "ja"


@pytest.mark.asyncio
async def test_set_lang_usecase(repos):
    user = await _user(repos)
    await accounts.set_lang(repos, user.id, "en")
    assert (await repos.get_user(user.id)).lang == "en"


def test_plan_payload_and_note_follow_user_lang(client, repos, scripted):
    """users.lang=en → /plan の前提・チップ・注記・変化の1行と、会話に残す1行が英語（Review Focus 1）。"""
    _register(client)
    assert client.put("/auth/lang", json={"lang": "en"}).status_code == 204
    conv_id = _chat_with_plan(client, scripted)
    res = client.post("/plan", json={"conversation_id": conv_id,
                                     "action": {"kind": "chip", "chip_id": "more:water"}})
    assert res.status_code == 200, res.text
    p = res.json()["plan"]
    titles = {s["title"] for s in p["slots"] if s["activity_id"]} | {e["title"] for e in p["excluded"]}
    by = {a["key"]: a for a in p["assumptions"]}
    assert by["visit_date"]["label"] == "Date" and by["visit_date"]["value_label"] == "Sun, Oct 18"
    assert by["weather"]["label"] == "Weather" and by["weather"]["value_label"] == "Sunny (rain 10%)"
    assert all(_no_ja(a["label"]) and _no_ja(a["value_label"]) for a in p["assumptions"])
    assert p["chips"] and all(_no_ja(c["label"]) for c in p["chips"])
    # 計画36：移動の注意は travel_note の1行（notes は安全・プランの事実だけで、空のこともある）
    assert all(_no_ja(n) for n in p["notes"]) and p["travel_note"] and _no_ja(p["travel_note"])
    assert p["change_note"] and _no_ja(p["change_note"])
    for s in p["slots"]:
        assert s["reason"] is None or _no_ja(s["reason"]["text"], titles)
    notes = [m for m in asyncio_run(repos.list_messages(conv_id)) if m.meta.get("kind") == "plan_note"]
    assert [n.content for n in notes] == [f"(Plan updated: {p['change_note']})"]


def test_plan_stays_japanese_for_a_japanese_user(client, repos, scripted):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    p = client.post("/plan", json={"conversation_id": conv_id,
                                   "action": {"kind": "chip", "chip_id": "more:water"}}).json()["plan"]
    by = {a["key"]: a for a in p["assumptions"]}
    assert by["visit_date"]["label"] == "日付" and by["weather"]["value_label"] == "晴れ（降水確率10%）"


@pytest.fixture
def real_chat(monkeypatch, store):
    """router から本物の stream_chat_turn を通す（LLM はフェイク、時刻・天気は固定）。router が渡す PlanTurn を見る。"""
    from app.usecases import chat_turn

    box: dict = {"llm": None, "turns": []}
    real = chat_turn.stream_chat_turn

    def wrapped(messages, **kw):
        turn = kw.pop("plan_turn", None)
        assert turn is not None, "router は利用者の言語を PlanTurn で渡す"
        turn.now, turn.weather = NOW, fair(DAY)
        box["turns"].append(turn)
        return real(messages, llm=box["llm"], store=store, plan_turn=turn, **kw)

    monkeypatch.setattr(chat_router, "stream_chat_turn", wrapped)
    return box


def _texts(events) -> str:
    out = ""
    for name, data in events:
        if name == "token":
            out += data["text"]
        elif name == "answer_replace":
            out = data["text"]
    return out


def test_chat_plan_text_follows_user_lang_but_llm_answer_follows_the_utterance(client, repos, real_chat, monkeypatch):
    """Review Focus 1：en の利用者が日本語で話すと、プランと説明文は英語、LLM の答え（と指示）は日本語。"""
    from app.core.settings import get_settings
    monkeypatch.setattr(get_settings(), "intake_questions", False)
    _register_en(client)
    # 1ターン目：プランのターン（説明文はコードが書く＝users.lang）
    llm = ScriptedChatModel(script=[PLAN_STEP, {"content": "カードの注意をご確認ください。"}])
    real_chat["llm"] = llm
    res = client.post("/chat", json={"message": MSG})
    assert res.status_code == 200, res.text
    conv_id = int(res.headers["x-conversation-id"])
    assert real_chat["turns"][-1].lang == "en"
    events = parse_sse(res.text)
    (p,) = [d for n, d in events if n == "plan"]
    titles = {s["title"] for s in p["slots"] if s["activity_id"]} | {e["title"] for e in p["excluded"]}
    assert {a["key"]: a["label"] for a in p["assumptions"]}["visit_date"] == "Date"
    text = _texts(events)
    assert text and _no_ja(text, titles), text
    # 答えの言語の指示は足さない（日本語の発話なので LLM は日本語で答える）
    assert "## Answer language" not in llm.seen_messages[0][0].content
    # 会話の題は利用者の言語で短く付け、最初のプランに合わせる。
    conv = asyncio_run(repos.get_conversation(conv_id))
    assert conv.title_source == "plan"
    assert len(conv.title) <= 40 and _no_ja(conv.title)
    # 2ターン目：検索のターン。LLM の日本語の答えがそのまま流れる
    llm2 = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    real_chat["llm"] = llm2
    res = client.post("/chat", json={"conversation_id": conv_id, "message": "丸池様はなぜ青いの？"})
    assert res.status_code == 200, res.text
    assert real_chat["turns"][-1].lang == "en"
    answer = _texts(parse_sse(res.text))
    assert "丸池様の水が青く見える" in answer
    assert "## Answer language" not in llm2.seen_messages[0][0].content


def test_en_user_writing_english_gets_the_answer_language_block(client, repos, real_chat):
    """Review Focus 1 の反対の場合：en の利用者が英語で話すと、答えの言語の指示が入る（発話の言語で決まる）。"""
    _register_en(client)
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": "Maruike-sama looks blue because of the spring water."}])
    real_chat["llm"] = llm
    res = client.post("/chat", json={"message": "Why is Maruike-sama blue?"})
    assert res.status_code == 200, res.text
    assert real_chat["turns"][-1].lang == "en"
    assert "## Answer language" in llm.seen_messages[0][0].content


def test_new_conversation_title_follows_user_lang(client, repos):
    _register_en(client)
    assert client.post("/conversations").json()["conversation"]["title"] == "New conversation"
    assert client.put("/auth/lang", json={"lang": "ja"}).status_code == 204
    assert client.post("/conversations").json()["conversation"]["title"] == "新しい相談"


def test_saved_plan_title_and_summary_follow_user_lang(client, repos, scripted):
    _register_en(client)
    conv_id = _chat_with_plan(client, scripted)
    snap = asyncio_run(repos.latest_snapshot(conv_id))
    res = client.post("/plans/saved", json={"conversation_id": conv_id, "snapshot_id": snap.id})
    assert res.status_code == 201, res.text
    (item,) = client.get("/plans/saved").json()
    assert item["title"].startswith("Sun, Oct 18") and _no_ja(item["title"]), item["title"]
    assert item["slots_summary"]
    assert all(s.split(" ", 1)[0] in ("Morning", "Lunch", "Afternoon") for s in item["slots_summary"])


def test_route_error_follows_user_lang(client, repos, scripted, monkeypatch):
    monkeypatch.setattr(route_router, "get_settings", lambda: Settings(osrm_enabled=False))
    _register_en(client)
    conv_id = _chat_with_plan(client, scripted)
    snap = asyncio_run(repos.latest_snapshot(conv_id))
    res = client.post("/route", json={"conversation_id": conv_id, "snapshot_id": snap.id})
    assert res.status_code == 200, res.text
    assert res.json()["error"] == "Route search is not available"


# 設計書 2026-10-20 計画11：1回の要求で保存・イベント・更新行を1つだけ増やす。
def test_plan_set_conditions_saves_once(client, repos, scripted):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    repos._events.clear()
    action = {"kind": "set_conditions", "items": [
        {"key": "party_size", "value": 4}, {"key": "youngest", "value": "preschool"}]}
    response = client.post("/plan", json={"conversation_id": conv_id, "action": action})
    assert response.status_code == 200, response.text
    payload = response.json()["plan"]
    assert payload["plan_state"]["conditions"]["party_size"]["value"] == 4
    assert payload["plan_state"]["conditions"]["youngest"]["value"] == "preschool"
    snaps = asyncio_run(repos.list_snapshots(conv_id))
    assert len(snaps) == 2 and snaps[-1].action == action
    assert len(_acts(repos)) == 1
    assert _acts(repos)[0].data["action_kind"] == "set_conditions"
    notes = [m for m in asyncio_run(repos.list_messages(conv_id)) if m.meta.get("kind") == "plan_note"]
    assert len(notes) == 1
    assert "人数を4人" in notes[0].content and "未就学" in notes[0].content
    assert notes[0].content == response.json()["request_message"]
    assert response.json()["reply_message"]
    assert notes[0].meta["request"] is True


@pytest.mark.parametrize("items,status", [
    ([{"key": "party_size", "value": 4}, {"key": "invalid", "value": True}], 400),
    ([], 422), ([{"key": "pets", "value": True}] * 9, 422)])
def test_plan_set_conditions_invalid_saves_nothing(client, repos, scripted, items, status):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    before = asyncio_run(repos.list_snapshots(conv_id))
    messages = asyncio_run(repos.list_messages(conv_id))
    prefs = asyncio_run(repos.get_preferences(next(iter(repos._users))))
    repos._events.clear()
    response = client.post("/plan", json={"conversation_id": conv_id,
        "action": {"kind": "set_conditions", "items": items}})
    assert response.status_code == status, response.text
    assert asyncio_run(repos.list_snapshots(conv_id)) == before
    assert asyncio_run(repos.list_messages(conv_id)) == messages
    assert asyncio_run(repos.get_preferences(next(iter(repos._users)))) == prefs
    assert repos._events == []


@pytest.mark.asyncio
async def test_set_conditions_usecase_atomic_save(repos, monkeypatch):
    """設計書 2026-10-20 計画11：TestClientなしでも組み直し・保存の回数を検証する。"""
    from app.schemas.plan import PlanAction
    from app.usecases.planning.apply.preferences import ActionError

    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "条件のテスト")
    from app.core.settings import Settings
    await plan_action.apply_plan_action(repos, user, conv.id, None, T0,
                                         settings=Settings(intake_questions=False))
    before = await repos.list_snapshots(conv.id)
    repos._events.clear()
    build = plan_action.build_plan
    calls = []

    async def counted(*args, **kwargs):
        calls.append(True)
        return await build(*args, **kwargs)

    monkeypatch.setattr(plan_action, "build_plan", counted)
    action = PlanAction(kind="set_conditions", items=[
        {"key": "party_size", "value": 4}, {"key": "youngest", "value": "preschool"}])
    payload, snap = await plan_action.apply_plan_action(repos, user, conv.id, action, T0)
    assert len(calls) == 1
    assert len(await repos.list_snapshots(conv.id)) == len(before) + 1
    assert len(repos._events) == 1
    assert snap.action == action.storage_fields()
    notes = [m for m in await repos.list_messages(conv.id) if m.meta.get("kind") == "plan_note"]
    assert len(notes) == 1
    assert notes[0].content == "人数を4人、同行者を「未就学」にして組み直して"
    assert notes[0].meta["answer"] == notes[0].content
    assert notes[0].meta["request"] is True
    assert "人数を4人" in notes[0].content and "未就学" in notes[0].content
    snapshots = await repos.list_snapshots(conv.id)
    prefs = await repos.get_preferences(user.id)
    events = list(repos._events)
    with pytest.raises(ActionError):
        await plan_action.apply_plan_action(repos, user, conv.id, PlanAction(kind="set_conditions", items=[
            {"key": "party_size", "value": 5}, {"key": "invalid", "value": True}]), T0)
    assert await repos.list_snapshots(conv.id) == snapshots
    assert await repos.get_preferences(user.id) == prefs
    assert repos._events == events
    assert [m for m in await repos.list_messages(conv.id) if m.meta.get("kind") == "plan_note"] == notes

@pytest.mark.asyncio
@pytest.mark.parametrize('ending', ['close', 'cancel'])
@pytest.mark.parametrize('text', ['', 'partial answer'])
async def test_cancelled_plan_stream_keeps_durable_anchor(repos, scripted, ending, text):
    from app.core.settings import get_settings
    from app.usecases.planning.write.answer_text import plan_answer_text
    user = await _user(repos)
    prep = await turn_prep.prepare_turn(repos, user, None, 'plan', T0)
    payload = _payload()

    async def events(*args, **kwargs):
        yield {'event': 'plan', 'data': payload.model_dump(mode='json')}
        if text:
            yield {'event': 'token', 'data': {'text': text}}
        if ending == 'cancel':
            raise asyncio.CancelledError

    from unittest.mock import patch
    with patch.object(chat_router, 'stream_chat_turn', events):
        stream = chat_router._sse_stream(repos, prep, get_settings())
        first = parse_sse(await anext(stream))
        assert first == [('turn', {'user_message_id': prep.user_message_id})]
        await anext(stream)  # snapshot saved and plan delivered
        if text:
            await anext(stream)
        if ending == 'cancel':
            with pytest.raises(asyncio.CancelledError):
                await anext(stream)
        else:
            await stream.aclose()
    messages = await repos.list_messages(prep.conversation.id)
    anchor = messages[-1]
    assert anchor.role == 'assistant'
    assert anchor.content == (text or plan_answer_text(payload, lang=prep.lang))
    assert anchor.meta['plan'] is True and anchor.meta['cancelled'] is True
    assert anchor.meta['snapshot_id'] == (await repos.latest_snapshot(prep.conversation.id)).id


@pytest.mark.asyncio
async def test_closed_stream_without_plan_saves_no_answer(repos, scripted):
    from app.core.settings import get_settings
    user = await _user(repos)
    prep = await turn_prep.prepare_turn(repos, user, None, 'hello', T0)
    stream = chat_router._sse_stream(repos, prep, get_settings())
    await anext(stream)
    await anext(stream)
    await stream.aclose()
    assert [m.role for m in await repos.list_messages(prep.conversation.id)] == ['user']


@pytest.mark.asyncio
async def test_cancel_endpoint_targets_message_and_checks_ownership(repos):

    from app.routers.conversations import cancel
    from app.schemas.conversations import CancelRequest
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, 'Trip')
    other = await _user(repos, 'Other')
    foreign = await repos.create_conversation(other.id, 'Other trip')
    msg = await repos.add_message(conv.id, 'user', 'hello', {})
    body = CancelRequest(message_id=msg.id)
    with pytest.raises(conversations.ConversationNotFound):  # 404 への対応は routers/_errors.py の表（tests/test_error_shape.py）
        await cancel(body, foreign.id, user)
    assert (await cancel(body, conv.id, user)).deleted is True
    assert (await cancel(body, conv.id, user)).deleted is False
    with pytest.raises(conversations.ConversationNotFound):
        await cancel(body, 999999, user)


CLIENT_TURN_ID = '12345678-1234-1234-1234-123456789abc'


@pytest.mark.asyncio
async def test_prepare_turn_stores_optional_client_turn_id(repos):
    user = await _user(repos)
    prep = await turn_prep.prepare_turn(repos, user, None, 'hello', T0,
                                            client_turn_id=CLIENT_TURN_ID)
    rows = await repos.list_messages(prep.conversation.id)
    assert rows[0].meta == {'client_turn_id': CLIENT_TURN_ID, 'turn_scope': str(user.id)}


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['unanswered', 'answered', 'plan_note', 'unknown', 'other_user', 'later_user', 'assistant'])
async def test_cancel_by_client_id_only_matching_unanswered_prompt(repos, case):
    from app.routers.conversations import cancel_by_client_turn
    from app.schemas.conversations import CancelByClientTurnRequest
    user = await _user(repos)
    owner = await _user(repos, 'Other') if case == 'other_user' else user
    conv = await repos.create_conversation(owner.id, 'Trip')
    meta = {'client_turn_id': CLIENT_TURN_ID}
    if case == 'plan_note':
        meta['kind'] = 'plan_note'
    await repos.add_message(conv.id, 'assistant' if case == 'assistant' else 'user', 'target', meta)
    if case in ('answered', 'later_user'):
        await repos.add_message(conv.id, 'assistant' if case == 'answered' else 'user', 'later', {})
    unrelated = await repos.create_conversation(user.id, 'Unrelated')
    untouched = await repos.add_message(unrelated.id, 'user', 'keep', {})
    before = await repos.list_messages(conv.id)
    body = CancelByClientTurnRequest(client_turn_id=(
        '00000000-0000-0000-0000-000000000000' if case == 'unknown' else CLIENT_TURN_ID))
    assert (await cancel_by_client_turn(body, user)).deleted is (case == 'unanswered')
    assert await repos.list_messages(conv.id) == ([] if case == 'unanswered' else before)
    assert await repos.list_messages(unrelated.id) == [untouched]
    assert (await cancel_by_client_turn(body, user)).deleted is False


@pytest.mark.asyncio
async def test_client_cancel_http_auth_and_idempotence(repos):
    from httpx import ASGITransport, AsyncClient
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as client:
        body = {'client_turn_id': CLIENT_TURN_ID}
        assert (await client.post('/conversations/cancel', json=body)).status_code == 401
        response = await client.post('/auth/register', json={'display_name': 'Test'})
        assert response.status_code == 201
        user = await repos.get_user_by_login(response.json()['login_id'])
        prep = await turn_prep.prepare_turn(repos, user, None, 'hello', T0,
                                                client_turn_id=CLIENT_TURN_ID)
        assert (await client.post('/conversations/cancel', json=body)).json() == {'deleted': True, 'pending': False}
        assert await repos.list_messages(prep.conversation.id) == []
        assert (await client.post('/conversations/cancel', json=body)).json() == {'deleted': False, 'pending': False}


@pytest.mark.asyncio
async def test_chat_client_turn_id_reaches_storage_and_turn_event(repos, scripted):
    from httpx import ASGITransport, AsyncClient
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as client:
        assert (await client.post('/auth/register', json={'display_name': 'Test'})).status_code == 201
        response = await client.post('/chat', json={'message': 'hello', 'client_turn_id': CLIENT_TURN_ID})
        assert response.status_code == 200
        events = parse_sse(response.text)
        turn = events[0]
        assert turn[0] == 'turn'
        rows = await repos.list_messages(int(response.headers['X-Conversation-Id']))
        assert rows[0].id == turn[1]['user_message_id']
        assert rows[0].meta['client_turn_id'] == CLIENT_TURN_ID


@pytest.mark.asyncio
async def test_chat_same_client_turn_id_twice_is_409_without_saving_or_calling_the_model(repos, scripted):
    from httpx import ASGITransport, AsyncClient
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as client:
        assert (await client.post('/auth/register', json={'display_name': 'Test'})).status_code == 201
        body = {'message': 'hello', 'client_turn_id': CLIENT_TURN_ID}
        first = await client.post('/chat', json=body)
        conv = int(first.headers['X-Conversation-Id'])
        calls = len(scripted[0])
        before = await repos.list_messages(conv)
        for conversation_id in (conv, None):  # 同じ会話へも、会話を指さない（新規扱い）送信でも止まる
            second = await client.post('/chat', json={**body, 'conversation_id': conversation_id})
            assert second.status_code == 409
            assert second.json()['code'] == 'turn_already_sent'
            assert second.headers['X-Error-Code'] == 'turn_already_sent'
        assert await repos.list_messages(conv) == before
        assert len(scripted[0]) == calls  # モデルは呼ばれない
        assert len(await repos.list_conversations((await repos.get_user_by_login(
            (await client.get('/auth/me')).json()['login_id'])).id)) == 1


@pytest.mark.asyncio
async def test_prepare_turn_concurrent_duplicate_is_turn_already_sent(repos, monkeypatch):
    """事前の確認をすり抜けた同時の 2 本目は、保存で DuplicateTurn になり、同じ TurnAlreadySent で止まる。"""
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, 'Trip')
    await turn_prep.prepare_turn(repos, user, conv.id, 'first', T0, client_turn_id=CLIENT_TURN_ID)

    async def not_found(turn_scope, client_turn_id):
        return None

    monkeypatch.setattr(repos, 'find_sent_turn', not_found)
    with pytest.raises(conversations.TurnAlreadySent):
        await turn_prep.prepare_turn(repos, user, conv.id, 'second', T0, client_turn_id=CLIENT_TURN_ID)
    assert [m.content for m in await repos.list_messages(conv.id)] == ['first']


@pytest.mark.asyncio
@pytest.mark.parametrize('existing', [True, False])
async def test_concurrent_duplicate_leaves_nothing_behind(repos, monkeypatch, existing):
    """事前の確認の後に先発が保存した場合、後発が作った会話・確認の問いは残らない（会話・発話・イベントの数が増えない）。"""
    user = await _user(repos)
    first_conv = await repos.create_conversation(user.id, 'Trip')
    if existing:  # 確認の問いが立つ会話（直前のプランが日付を聞いたまま）
        from app.schemas.plan import PlanPayload, PlanState
        from app.usecases import snapshot_store
        await snapshot_store.save_snapshot(repos, user.id, first_conv.id, PlanPayload(
            status='need_date', plan_state=PlanState(), notes=['行く日を教えてください']), 'chat', None, None)
    first = await turn_prep.prepare_turn(repos, user, first_conv.id, 'first', T0, client_turn_id=CLIENT_TURN_ID)
    real_find = repos.find_sent_turn

    async def blind(turn_scope, client_turn_id):
        return None

    monkeypatch.setattr(repos, 'find_sent_turn', blind)
    def counts():
        return len(repos._convs), len(repos._messages), len(repos._events)

    before = counts()
    with pytest.raises(conversations.TurnAlreadySent):
        await turn_prep.prepare_turn(repos, user, first_conv.id if existing else None, 'second', T0,
                                     client_turn_id=CLIENT_TURN_ID)
    assert counts() == before
    assert [m.content for m in await repos.list_messages(first.conversation.id) if m.role == 'user'] == ['first']
    assert await real_find(str(user.id), CLIENT_TURN_ID) is not None


@pytest.mark.asyncio
async def test_prepare_turn_without_client_turn_id_is_never_a_duplicate(repos):
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, 'Trip')
    for _ in range(2):
        await turn_prep.prepare_turn(repos, user, conv.id, 'same', T0)
    rows = await repos.list_messages(conv.id)
    assert [m.meta for m in rows if m.role == 'user'] == [{}, {}]


@pytest.mark.parametrize('invalid', ['', 'not a uuid', 'a' * 65])
def test_client_turn_id_validation(invalid):
    from pydantic import ValidationError

    from app.schemas.chat import ChatRequest
    from app.schemas.conversations import CancelByClientTurnRequest
    with pytest.raises(ValidationError):
        ChatRequest(message='hello', client_turn_id=invalid)
    with pytest.raises(ValidationError):
        CancelByClientTurnRequest(client_turn_id=invalid)


@pytest.mark.asyncio
async def test_cancel_before_insert_aborts_chat(repos, scripted, monkeypatch):
    from httpx import ASGITransport, AsyncClient
    inserted = asyncio.Event()
    release = asyncio.Event()
    original = repos.add_message

    async def paused(*args, **kwargs):
        inserted.set()
        await release.wait()
        return await original(*args, **kwargs)

    monkeypatch.setattr(repos, 'add_message', paused)
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url='http://test') as client:
        await client.post('/auth/register', json={'display_name': 'Test'})
        conv = (await client.post('/conversations')).json()['conversation']['id']
        task = asyncio.create_task(client.post('/chat', json={
            'message': 'original', 'conversation_id': conv, 'client_turn_id': CLIENT_TURN_ID}))
        await inserted.wait()
        body = {'client_turn_id': CLIENT_TURN_ID}
        assert (await client.post('/conversations/cancel', json=body)).json() == {
            'deleted': False, 'pending': True}
        assert (await client.get(f'/conversations/{conv}')).json()['messages'] == []
        release.set()
        response = await task
        assert response.status_code == 409
        assert response.json() == {'detail': {'code': 'cancelled'}, 'code': 'cancelled'}
        assert await repos.list_messages(conv) == []
        assert scripted[0] == []
        assert not conversations._cancelled_turns
        assert (await client.post('/conversations/cancel', json=body)).json() == {
            'deleted': False, 'pending': False}


@pytest.mark.asyncio
async def test_cancel_that_consumes_the_marker_after_insert_still_aborts_chat(repos, scripted, monkeypatch):
    """保存の直後に cancel が発話を見つけて消し、予約を消費する順序でも、prepare_turn は取消済みの記録を見て中止する
    （再レビュー 2026-10-21：見逃すとモデルを呼んで宙に浮いた assistant を保存する）。"""
    from httpx import ASGITransport, AsyncClient
    inserted = asyncio.Event()
    release = asyncio.Event()
    original = repos.add_message

    async def paused_after(*args, **kwargs):
        row = await original(*args, **kwargs)
        inserted.set()
        await release.wait()  # 保存は済んだが prepare_turn にはまだ戻っていない
        return row

    monkeypatch.setattr(repos, 'add_message', paused_after)
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url='http://test') as client:
        await client.post('/auth/register', json={'display_name': 'Test'})
        conv = (await client.post('/conversations')).json()['conversation']['id']
        task = asyncio.create_task(client.post('/chat', json={
            'message': 'original', 'conversation_id': conv, 'client_turn_id': CLIENT_TURN_ID}))
        await inserted.wait()
        body = {'client_turn_id': CLIENT_TURN_ID}
        # cancel は保存済みの発話を見つけて消す（予約ではなく削除）
        assert (await client.post('/conversations/cancel', json=body)).json() == {
            'deleted': True, 'pending': False}
        release.set()
        response = await task
        assert response.status_code == 409
        assert response.json() == {'detail': {'code': 'cancelled'}, 'code': 'cancelled'}
        assert await repos.list_messages(conv) == []
        assert scripted[0] == []  # モデルは呼ばれない


@pytest.mark.asyncio
async def test_pending_cancel_expiry_and_user_scope(repos, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(conversations, 'monotonic', lambda: clock[0])
    user = await _user(repos)
    other = await _user(repos, 'Other')
    assert await conversations.cancel_client_turn(repos, user, CLIENT_TURN_ID) == (False, True)
    prep = await turn_prep.prepare_turn(repos, other, None, 'other', T0,
                                            client_turn_id=CLIENT_TURN_ID)
    assert len(await repos.list_messages(prep.conversation.id)) == 1
    clock[0] += 600
    prep = await turn_prep.prepare_turn(repos, user, None, 'normal', T0,
                                            client_turn_id=CLIENT_TURN_ID)
    assert len(await repos.list_messages(prep.conversation.id)) == 1
    assert not conversations._cancelled_turns


@pytest.mark.asyncio
async def test_prepare_turn_consumes_early_cancel(repos):
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, 'Trip')
    assert await conversations.cancel_client_turn(repos, user, CLIENT_TURN_ID) == (False, True)
    with pytest.raises(conversations.TurnCancelled):
        await turn_prep.prepare_turn(repos, user, conv.id, 'original', T0,
                                         client_turn_id=CLIENT_TURN_ID)
    assert await repos.list_messages(conv.id) == []
    assert not conversations._cancelled_turns
    assert await conversations.cancel_client_turn(repos, user, CLIENT_TURN_ID) == (False, False)


def _cancel_events(repos):
    return [e for e in repos._events if e.kind == 'turn_cancelled']


@pytest.mark.asyncio
async def test_cancel_records_turn_cancelled_without_the_text(repos):
    """取り消しは発話を消し、本文を持たない turn_cancelled を 1 件残す（会話 id・利用者 id・client_turn_id・消せたか）。"""
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, 'Trip')
    msg = await repos.add_message(conv.id, 'user', '秘密の本文', {'client_turn_id': CLIENT_TURN_ID, 'turn_scope': str(user.id)})
    assert await conversations.cancel_turn(repos, user, conv.id, msg.id)
    (event,) = _cancel_events(repos)
    assert (event.user_id, event.conversation_id) == (user.id, conv.id)
    assert event.data == {'client_turn_id': CLIENT_TURN_ID, 'deleted': True}
    assert '秘密の本文' not in repr(event) and user.display_name not in repr(event.data)
    # もう無い（存在しない）発話の取消は何も記録しない（対象が特定できないため。イベントを無制限に作らせない）
    assert not await conversations.cancel_turn(repos, user, conv.id, msg.id)
    assert not await conversations.cancel_turn(repos, user, conv.id, 10**9)
    assert [e.data['deleted'] for e in _cancel_events(repos)] == [True]


@pytest.mark.asyncio
async def test_cancel_of_an_existing_but_answered_message_is_still_recorded(repos):
    """対象の発話が特定できて消せなかった取消（答え済み）は deleted=False で残る。"""
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, 'Trip')
    msg = await repos.add_message(conv.id, 'user', '本文', {})
    await repos.add_message(conv.id, 'assistant', '答え', {})
    assert not await conversations.cancel_turn(repos, user, conv.id, msg.id)
    assert [e.data for e in _cancel_events(repos)] == [{'client_turn_id': None, 'deleted': False}]


@pytest.mark.asyncio
async def test_cancel_client_turn_records_turn_cancelled(repos):
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, 'Trip')
    await repos.add_message(conv.id, 'user', '本文', {'client_turn_id': CLIENT_TURN_ID, 'turn_scope': str(user.id)})
    assert await conversations.cancel_client_turn(repos, user, CLIENT_TURN_ID) == (True, False)
    (event,) = _cancel_events(repos)
    assert event.data == {'client_turn_id': CLIENT_TURN_ID, 'deleted': True}
    assert event.conversation_id == conv.id


@pytest.mark.asyncio
async def test_early_cancel_consumed_by_prepare_turn_records_turn_cancelled(repos):
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, 'Trip')
    assert await conversations.cancel_client_turn(repos, user, CLIENT_TURN_ID) == (False, True)
    assert _cancel_events(repos) == []  # 発話がまだ無いので、この時点では何も消えていない
    with pytest.raises(conversations.TurnCancelled):
        await turn_prep.prepare_turn(repos, user, conv.id, '本文', T0, client_turn_id=CLIENT_TURN_ID)
    (event,) = _cancel_events(repos)
    assert event.data == {'client_turn_id': CLIENT_TURN_ID, 'deleted': True}


@pytest.mark.asyncio
async def test_turn_cancelled_event_does_not_break_the_export(repos):
    from app.usecases.experiment_export import event_rows, load_participants, participant_row
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, 'Trip')
    msg = await repos.add_message(conv.id, 'user', '本文', {})
    await conversations.cancel_turn(repos, user, conv.id, msg.id)
    (data,) = await load_participants(repos, None, None, None)
    assert participant_row(data)['login_id'] == user.login_id
    (row,) = event_rows(data)
    assert row['kind'] == 'turn_cancelled' and '本文' not in str(row)
    assert '"deleted": true' in row['detail']


# --- GET /conversations ---------------------------------------------------------


def test_list_conversations_orders_by_last_at_and_hides_empty_and_others(client, repos):
    user = _register(client)

    async def seed():
        owner = await repos.get_user_by_login(user["login_id"])
        first = await repos.create_conversation(owner.id, "最初の相談")
        second = await repos.create_conversation(owner.id, "次の相談")
        await repos.create_conversation(owner.id, "空の相談")
        other = await _user(repos, "別の利用者")
        foreign = await repos.create_conversation(other.id, "他人の相談")
        for conv in (first, second, foreign):
            await repos.add_message(conv.id, "user", "相談", {})
        await repos.add_snapshot(first.id, {"status": "ok"}, {}, None, "chat", None)
        # 最新 snapshot が need_date でも、過去に ok があればプランあり。
        await repos.add_snapshot(first.id, {"status": "need_date"}, {}, None, "chat", None)
        await repos.touch_conversation(first.id, T0)
        await repos.touch_conversation(second.id, T0 + timedelta(days=1))
        return first, second

    first, second = asyncio.run(seed())
    response = client.get("/conversations")
    assert response.status_code == 200
    rows = response.json()
    assert [row["id"] for row in rows] == [second.id, first.id]
    assert rows[0]["has_plan"] is False
    assert rows[1]["has_plan"] is True
    assert set(rows[1]) == {"id", "title", "started_at", "last_at", "has_plan", "pinned"}
    assert rows[1]["title"] == first.title
    assert datetime.fromisoformat(rows[1]["started_at"]) == first.started_at
    assert datetime.fromisoformat(rows[1]["last_at"]) == T0


def test_list_conversations_need_date_snapshot_is_not_a_plan(client, repos):
    user = _register(client)

    async def seed():
        owner = await repos.get_user_by_login(user["login_id"])
        conv = await repos.create_conversation(owner.id, "日付待ち")
        await repos.add_message(conv.id, "user", "相談", {})
        await repos.add_snapshot(conv.id, {"status": "need_date"}, {}, None, "chat", None)
        return conv

    conv = asyncio.run(seed())
    response = client.get("/conversations")
    assert response.status_code == 200
    assert [(row["id"], row["has_plan"]) for row in response.json()] == [(conv.id, False)]


def test_list_conversations_requires_login(client):
    assert client.get("/conversations").status_code == 401


def test_list_conversations_limit_200(client, repos):
    user = _register(client)
    assert client.get("/conversations").json() == []

    async def seed():
        owner = await repos.get_user_by_login(user["login_id"])
        ids = []
        for _ in range(201):
            conv = await repos.create_conversation(owner.id, "相談")
            await repos.add_message(conv.id, "user", "相談", {})
            await repos.touch_conversation(conv.id, T0)
            ids.append(conv.id)
        return ids

    ids = asyncio.run(seed())
    response = client.get("/conversations")
    assert response.status_code == 200
    # 同じ last_at は id 降順。
    assert [row["id"] for row in response.json()] == list(reversed(ids))[:200]


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["ja", "en"])
async def test_precreated_conversation_title_uses_first_chat(repos, scripted, lang):
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as client:
        response = await client.post("/auth/register", json={"display_name": "Title"},
                                     headers={"Accept-Language": lang})
        assert response.status_code == 201
        conv = (await client.post("/conversations")).json()["conversation"]
        assert conv["title"] == ("新しい相談" if lang == "ja" else "New conversation")
        text = "最初の相談として鳥海山周辺の観光について詳しく教えてください。"
        response = await client.post("/chat", json={"conversation_id": conv["id"], "message": text})
        assert response.status_code == 200
        from app.usecases.conversation_titles import fallback_title
        assert (await client.get("/conversations")).json()[0]["title"] == fallback_title(text, None, lang)
        response = await client.post("/chat", json={"conversation_id": conv["id"], "message": "次の相談"})
        assert response.status_code == 200
        assert (await client.get("/conversations")).json()[0]["title"] == fallback_title(text, None, lang)


@pytest.mark.asyncio
async def test_prepare_precreated_title_only_changes_before_first_user_message(repos):
    user = await _user(repos)
    conv = await conversations.create_conversation(repos, user)
    # assistant だけの履歴でも、最初の利用者の発話を題にする。
    await repos.add_message(conv.id, "assistant", "こんにちは", {})
    text = "鳥海山の近くで子どもと楽しめるところを教えてください。水辺がいいです"
    prep = await turn_prep.prepare_turn(repos, user, conv.id, text, T0)
    assert prep.conversation.title == text[:30]
    prep = await turn_prep.prepare_turn(repos, user, conv.id, "次の質問", T0)
    assert prep.conversation.title == text[:30]
    assert (await repos.get_conversation(conv.id)).title == text[:30]


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_plan_history_compression_preserves_storage(lang):
    from types import SimpleNamespace
    # 計画54：240字を超える長いプランの説明だけを印＋最初の1文に圧縮する（短い直しの返事はそのまま残す）
    content = ('午後の温泉を外しました。長い行程の説明。' + 'あ' * 240 if lang == 'ja'
               else 'Removed the afternoon hot spring. A long itinerary narrative. ' + 'x' * 240)
    row = SimpleNamespace(role='assistant', content=content, meta={'plan':True, 'change_note':content})
    result = turn_prep.history_message(row, lang)
    assert ('［前のプラン：' if lang == 'ja' else '[Previous plan:') in result.content
    assert ('午後の温泉を外しました。' if lang == 'ja' else 'Removed the afternoon hot spring.') in result.content
    assert ('長い行程' if lang == 'ja' else 'long itinerary') not in result.content
    assert row.content == content


@pytest.mark.parametrize('role,meta', [('user', {'plan':True}), ('assistant', {}), ('assistant', {'kind':'plan_question'})])
def test_non_plan_history_unchanged(role, meta):
    from types import SimpleNamespace
    row = SimpleNamespace(role=role, content='料金の説明です。', meta=meta)
    assert turn_prep.history_message(row, 'ja').content == row.content


def test_edit_events_persist_without_internal_log_leaking(client, repos, scripted):
    from app.usecases.question_writer import plan_event_data
    _, script = scripted
    _register(client)
    payload = _payload()
    payload.change_note = '午後の行き先を減らしました。'
    log = {'request': {'source':'llm', 'ops':[{'op':'fewer'}]},
           'result': {'status':'applied', 'applied':['fewer'], 'not_applied':[]}}
    payload.__pydantic_private__ = {'_edit_tool_log':log}
    events = _plan_turn_events(payload)
    events[1]['data'] = plan_event_data(payload)
    script.append(events)
    res = client.post('/chat', json={'message':'行き先を減らして'})
    assert res.status_code == 200
    assert '_edit_tool_log' not in res.text
    requested = [e for e in repos._events if e.kind == 'edit_requested']
    results = [e for e in repos._events if e.kind == 'edit_result']
    assert len(requested) == len(results) == 1
    assert requested[0].data == log['request']
    assert results[0].data == log['result']
    conv_id = int(res.headers['x-conversation-id'])
    snap = asyncio_run(repos.latest_snapshot(conv_id))
    assert '_edit_tool_log' not in snap.payload


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_short_plan_reply_kept_whole_in_history(lang):
    from types import SimpleNamespace
    content = ('今のプランでは昼食の長さが固定のため、昼食だけは延ばせません。午後の立ち寄りを減らして食事に余裕を作る案があります。'
               if lang == 'ja' else 'Lunch duration is fixed. You could reduce an afternoon stop to leave more time for your meal.')
    row = SimpleNamespace(role='assistant', content=content, meta={'plan': True})
    out = turn_prep.history_message(row, lang).content
    assert content in out and out.startswith('［前のプラン：' if lang == 'ja' else '[Previous plan:')

@pytest.mark.parametrize("lang", ["ja", "en"])
def test_home_start_plan_saves_only_assistant_and_operation(client, repos, monkeypatch, lang):
    from app.core.settings import get_settings
    monkeypatch.setattr(get_settings(), "question_writer", False)
    _register(client)
    if lang == "en":
        client.put("/auth/lang", json={"lang": "en"})
    conv_id = client.post("/conversations").json()["conversation"]["id"]
    res = client.post("/plan", json={"conversation_id": conv_id, "action": {"kind": "chip", "key": "start_plan"}})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["request_message"] is None
    assert body["reply_message"]
    messages = asyncio.run(repos.list_messages(conv_id))
    assert messages and all(m.role == "assistant" for m in messages)
    assert messages[-1].content == body["reply_message"]
    events = repos._events
    assert any(e.kind == "start_plan" and e.conversation_id == conv_id and e.data == {"kind": "chip", "key": "start_plan"} for e in events)


def test_home_start_plan_with_areas(client, repos, monkeypatch):
    from app.core.settings import get_settings
    monkeypatch.setattr(get_settings(), "question_writer", False)
    _register(client)
    conv_id = client.post("/conversations").json()["conversation"]["id"]
    action = {"kind": "chip", "key": "start_plan", "areas": ["yuza", "tobishima"]}
    response = client.post("/plan", json={"conversation_id": conv_id, "action": action})
    assert response.status_code == 200, response.text
    assert response.json()["plan"]["plan_state"]["conditions"]["areas"] == {"value": action["areas"], "status": "confirmed"}
    assert response.json()["plan"]["question"]
    assert any(e.kind == "start_plan" and e.data == action for e in repos._events)
    action["areas"] = ["unknown"]
    assert client.post("/plan", json={"conversation_id": conv_id, "action": action}).status_code == 422


@pytest.mark.parametrize("error", [
    IntegrityError("insert", {}, Exception("duplicate key")),
    DataError("insert", {}, Exception("value out of range")),
    OSError("file missing"),
])
def test_non_connection_db_errors_are_500_not_503(scripted, error):
    """制約違反・データの誤り・一般の OSError はバグ。「保存先に接続できません」503 にせず 500 にする（内部情報は出さない）。"""
    try:
        r, c = _failing_client(error)
        _register(c)
        r.fail = True
        res = c.post("/plan", json={"conversation_id": 1})
        assert res.status_code == 500
        assert res.json() == {"detail": "Internal Server Error", "code": "internal_error"}
    finally:
        set_repos(None)


@pytest.mark.parametrize("day", ["9999-12-31", "0001-01-01", "2200-01-01"])
def test_plan_visit_date_out_of_range_is_422_and_saves_nothing(client, repos, scripted, day):
    """遠すぎる日付（9999-12-31 など）は 422。以前は保存されて、以後その会話の /plan が 500 になった。"""
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    before = asyncio_run(repos.list_snapshots(conv_id))
    action = {"kind": "set_condition", "key": "visit_date", "value": day}
    assert client.post("/plan", json={"conversation_id": conv_id, "action": action}).status_code == 422
    items = {"kind": "set_conditions", "items": [{"key": "visit_date", "value": day}]}
    assert client.post("/plan", json={"conversation_id": conv_id, "action": items}).status_code in (400, 422)
    assert len(asyncio_run(repos.list_snapshots(conv_id))) == len(before)
    assert client.post("/plan", json={"conversation_id": conv_id, "action": {"kind": "recompute"}}).status_code == 200


def test_plan_survives_an_already_stored_out_of_range_visit_date(client, repos, scripted):
    """既に壊れた日付（9999-12-31）が最新 snapshot に保存されている会話でも、読めて /plan が落ちない（検査が入る前に保存された値）。"""
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    snap = asyncio_run(repos.latest_snapshot(conv_id))
    broken = {"value": "9999-12-31", "status": "confirmed"}
    payload, state = snap.payload, snap.state
    payload["plan_state"]["conditions"]["visit_date"] = broken
    state["conditions"]["visit_date"] = broken
    asyncio_run(repos.add_snapshot(conv_id, payload, state, None, "plan", None))
    assert client.get(f"/conversations/{conv_id}").status_code == 200
    res = client.post("/plan", json={"conversation_id": conv_id, "action": {"kind": "recompute"}})
    assert res.status_code == 200, res.text


@pytest.mark.parametrize("days", [-400, -367, 400])
def test_old_or_far_but_usable_visit_date_is_kept_when_reading(client, repos, scripted, days):
    """1 年以上前（先）の日付でも扱える日付は読み替えない。壊れた値（扱えない日付）だけ未定にする（監査 B9 の読む側）。"""
    from datetime import date, timedelta
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    snap = asyncio_run(repos.latest_snapshot(conv_id))
    day = (date.today() + timedelta(days=days)).isoformat()
    payload, state = snap.payload, snap.state
    for d in (payload["plan_state"], state):
        d["conditions"]["visit_date"] = {"value": day, "status": "confirmed"}
    asyncio_run(repos.add_snapshot(conv_id, payload, state, None, "plan", None))
    res = client.post("/plan", json={"conversation_id": conv_id, "action": {"kind": "recompute"}})
    assert res.status_code == 200, res.text
    assert res.json()["plan"]["plan_state"]["conditions"]["visit_date"]["value"] == day


def test_undo_survives_an_unusable_visit_date_in_history(client, repos, scripted):
    """履歴（1 つ前の snapshot）に壊れた日付があっても、元に戻すが落ちない。"""
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    snap = asyncio_run(repos.latest_snapshot(conv_id))
    payload, state = snap.payload, snap.state
    for d in (payload["plan_state"], state):
        d["conditions"]["visit_date"] = {"value": "9999-12-31", "status": "confirmed"}
    asyncio_run(repos.add_snapshot(conv_id, payload, state, None, "plan", None))
    assert client.post("/plan", json={"conversation_id": conv_id, "action": {"kind": "chip", "chip_id": "more:water"}}).status_code == 200
    before = asyncio_run(repos.latest_snapshot(conv_id)).id
    res = client.post("/plan", json={"conversation_id": conv_id, "action": {"kind": "undo"}})
    # 戻り先の日付が使えず、前の案を組み直すと空（日付の聞き返し）になる：落ちずに、取り消さず今のプランのままにする（fix11）
    assert res.status_code == 422 and res.json()["code"] == "invalid_action", res.text
    assert asyncio_run(repos.latest_snapshot(conv_id)).id == before


def test_conversation_detail_reports_whether_the_user_is_generating(client, repos):
    from app.usecases.chat_limit import get_chat_limiter
    _register(client)
    user_id = next(iter(repos._users))
    conv = client.post("/conversations").json()["conversation"]["id"]
    other = client.post("/conversations").json()["conversation"]["id"]
    assert client.get(f"/conversations/{conv}").json()["generating"] is False
    lease = get_chat_limiter(0).reserve(user_id)
    try:
        assert client.get(f"/conversations/{conv}").json()["generating"] is True  # 生成中の会話が不明（/plan・準備中）なら、どの会話も true
        lease.conversation_id = conv
        assert client.get(f"/conversations/{conv}").json()["generating"] is True
        assert client.get(f"/conversations/{other}").json()["generating"] is False  # 別の会話を生成中
    finally:
        lease.release()
    assert client.get(f"/conversations/{conv}").json()["generating"] is False


def test_nul_in_llm_output_is_stripped_before_save_and_stream(client, repos, scripted):
    """B2: PostgreSQL の text は NUL（U+0000）を持てない。LLM の出力に混じっても、保存でターンが落ちない。"""
    _calls, script = scripted
    script.append([{"event": "token", "data": {"text": "あ\x00い"}}, {"event": "token", "data": {"text": "う\x00"}}, DONE])
    _register(client)
    res = client.post("/chat", json={"message": "こんにちは"})
    assert "\\u0000" not in res.text and "\x00" not in res.text
    conv_id = int(res.headers["x-conversation-id"])
    msgs = asyncio_run(repos.list_messages(conv_id))
    assert msgs[-1].content == "あいう"


def test_nul_in_user_message_is_422(client, repos, scripted):
    _register(client)
    assert client.post("/chat", json={"message": "こん\x00にちは"}).status_code == 422


def test_utf8str_rejects_nul_so_free_text_inputs_are_422(client, repos):
    _register(client)
    conv = client.post("/conversations").json()["conversation"]["id"]
    assert client.patch(f"/conversations/{conv}", json={"title": "あ\x00い"}).status_code == 422
