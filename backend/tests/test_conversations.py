"""会話・プランの保存と /chat /plan の切替（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.3）。

DB は使わない：MemoryRepos を set_repos で差す。TestClient をコンテキストマネージャで使わない＝lifespan
（DB 移行・インデックス構築）を走らせない。/chat の usecase（stream_chat_turn）は router のモジュールで
差し替え、/plan の build_plan は固定の現在時刻・晴れの気象で組む（ネットワークを使わない）。
"""
from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.startup import set_repos
from app.crud.activity_store import get_planning_data
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import chat as chat_router
from app.schemas.plan import PlanPayload, PlanState
from app.usecases import accounts, conversations
from app.usecases.planning.engine import attach_dismissed, plan
from app.usecases.state_merge import split_state
from tests.planning_fakes import NOW, fair, state

DAY = date(2026, 10, 18)
T0 = datetime(2026, 10, 17, 1, 0, tzinfo=timezone.utc)


# --- 道具 ----------------------------------------------------------------------


@pytest.fixture
def repos():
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
        return attach_dismissed(plan(st, NOW, fair(DAY), action, data=data), data)

    monkeypatch.setattr(conversations, "build_plan", fake_build_plan)


def _register(client, name: str = "はるか") -> dict:
    res = client.post("/auth/register", json={"display_name": name})
    assert res.status_code == 200, res.text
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
                                  "tool_calls": 1, "context_chars_used": 100}}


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
    prep = await conversations.prepare_turn(repos, user, None, text, T0)
    assert prep.conversation.user_id == user.id
    assert prep.conversation.title == text[:30]
    assert [(m.role, m.content) for m in prep.messages] == [("user", text)]
    assert prep.plan_state is None  # 嗜好も snapshot も無い
    rows = await repos.list_messages(prep.conversation.id)
    assert [(r.id, r.role, r.content) for r in rows] == [(prep.user_message_id, "user", text)]


@pytest.mark.asyncio
async def test_prepare_turn_plan_state_carries_preferences(repos):
    user = await _user(repos)
    await accounts.set_onboarding_interests(repos, user.id, ["water"])
    prep = await conversations.prepare_turn(repos, user, None, "どこがいい？", T0)
    assert prep.plan_state is not None
    assert "water" in prep.plan_state.interests


@pytest.mark.asyncio
async def test_prepare_turn_merges_latest_snapshot_and_preferences(repos):
    """旧 test_plan_state_is_passed_through の移し替え：会話の最新 snapshot の state が usecase へ渡る。"""
    user = await _user(repos)
    first = await conversations.prepare_turn(repos, user, None, "10月18日に", T0)
    await conversations.record_plan(repos, first, _payload(state(DAY, has_car=False)), trigger="chat")
    await accounts.set_onboarding_interests(repos, user.id, ["food"])
    prep = await conversations.prepare_turn(repos, user, first.conversation.id, "もっと楽にして", T0)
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
    prep = await conversations.prepare_turn(repos, user, conv.id, "新しい質問", T0)
    assert len(prep.messages) <= 2 * conversations.HISTORY_MAX_TURNS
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
    prep = await conversations.prepare_turn(repos, user, conv.id, "最後", T0)
    assert sum(len(m.content) for m in prep.messages) <= conversations.HISTORY_MAX_CHARS
    assert prep.messages[0].role == "user" and prep.messages[-1].content == "最後"


@pytest.mark.asyncio
async def test_prepare_turn_merges_consecutive_same_role(repos):
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "t")
    await repos.add_message(conv.id, "user", "10月18日に", {})
    await repos.add_message(conv.id, "assistant", "組みました", {})
    await repos.add_message(conv.id, "user", "（プランを更新しました：水辺を多めにしました）", {"kind": "plan_note"})
    prep = await conversations.prepare_turn(repos, user, conv.id, "駐車場は？", T0)
    assert [m.role for m in prep.messages] == ["user", "assistant", "user"]
    assert prep.messages[-1].content == "（プランを更新しました：水辺を多めにしました）\n駐車場は？"


@pytest.mark.asyncio
async def test_prepare_turn_rejects_another_users_conversation(repos):
    owner = await _user(repos, "A")
    other = await _user(repos, "B")
    conv = await repos.create_conversation(owner.id, "t")
    with pytest.raises(conversations.ConversationNotFound):
        await conversations.prepare_turn(repos, other, conv.id, "x", T0)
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
    from app.usecases.planning.preferences import W_CHIP, observe
    observe(st, "water", 2.0, W_CHIP)
    payload = _payload(st)
    script.append(_plan_turn_events(payload))

    res = client.post("/chat", json={"message": "10月18日に水辺へ"})
    assert res.status_code == 200
    events = parse_sse(res.text)
    # イベントはそのまま流す
    assert [n for n, _ in events] == ["tool_start", "plan", "tool_end", "token", "token", "answer_replace", "done"]
    # 流す plan には書いた snapshot の id が載る（登録で使う：§5.1 C）。それ以外は usecase のまま
    assert events[1][1] == {**payload.model_dump(mode="json"), "snapshot_id": events[1][1]["snapshot_id"]}
    assert events[1][1]["snapshot_id"] is not None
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
    assert meta["citations"] == DONE["data"]["citations"]
    assert meta["tools"] == [{"tool": "plan_day", "hit_count": 3}]

    # 2ターン目：同じ会話の履歴と、保存した state が usecase へ渡る（旧 test_history_is_passed_through）
    res2 = client.post("/chat", json={"conversation_id": conv_id, "message": "駐車場は？"})
    assert res2.status_code == 200
    second = calls[1]
    assert [(m.role, m.content) for m in second["messages"]] == [
        ("user", "10月18日に水辺へ"), ("assistant", "最終の文"), ("user", "駐車場は？")]
    assert second["plan_state"].conditions.visit_date.value == DAY
    assert "water" in second["plan_state"].interests
    # 表示中のプラン＝保存した snapshot の payload（§4.3）。1ターン目は snapshot が無いので None
    assert calls[0]["plan_payload"] is None
    # snapshot_id は保存した行には無く、読み込むときに今の snapshot の id を入れる（計画4 リベース R1）
    assert second["plan_payload"] == PlanPayload.model_validate(
        {**payload.model_dump(mode="json"), "snapshot_id": snap.id})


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
    assert [n for n, _ in parse_sse(res.text)] == ["token", "error"]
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
    assert names == ["tool_start", "error"]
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
    assert other.post("/chat", json={"conversation_id": 9999, "message": "x"}).status_code == 404


class FailingRepos(MemoryRepos):
    """DB 停止の模擬：fail を立てると、すべての読み書きが例外を投げる。"""

    fail = False

    def __getattribute__(self, name):
        attr = super().__getattribute__(name)
        if not name.startswith("_") and callable(attr) and super().__getattribute__("fail"):
            async def broken(*a, **kw):
                raise OSError("db down")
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
        raise OSError("db down")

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
                async def broken(*a, **kw):
                    raise exc
                return broken
            return attr

    r = Boom()
    set_repos(r)
    return r, TestClient(create_app(), raise_server_exceptions=False)


def test_plan_is_503_when_repos_fail(scripted):
    try:
        r, c = _failing_client(OSError("db down"))
        _register(c)
        r.fail = True
        res = c.post("/plan", json={"conversation_id": 1})
        assert res.status_code == 503
        assert res.json() == {"detail": "保存先に接続できません。しばらくしてからもう一度お試しください。"}
    finally:
        set_repos(None)


def test_register_is_503_when_repos_fail():
    try:
        r, c = _failing_client(OperationalError("select 1", {}, OSError("db down")))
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
    assert snaps[-1].action == {"kind": "chip", "chip_id": "more:water", "activity_id": None, "reason": None,
                                "slot": None, "key": None, "value": None}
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
    assert conversations.plan_note_text(None) is None
    assert conversations.plan_note_text("  \n") is None
    assert conversations.plan_note_text(" 水辺を増やしました ") == "（プランを更新しました：水辺を増やしました）"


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
    assert len(repos._events) == 1
    ev = repos._events[0]
    assert ev["kind"] == "plan"
    assert ev["user_id"] == next(iter(repos._users))
    assert ev["conversation_id"] == conv_id
    assert ev["data"] == {"snapshot_id": snap.id, "trigger": "chat", "action_kind": None, "undo_of": None}


def test_plan_chip_writes_one_chip_event(client, repos, scripted):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    repos._events.clear()
    res = client.post("/plan", json={"conversation_id": conv_id,
                                     "action": {"kind": "chip", "chip_id": "more:water"}})
    assert res.status_code == 200, res.text
    assert len(repos._events) == 1
    ev = repos._events[0]
    assert ev["kind"] == "chip"
    assert ev["conversation_id"] == conv_id
    assert ev["user_id"] == next(iter(repos._users))
    assert ev["data"] == {"snapshot_id": res.json()["snapshot_id"], "trigger": "plan", "action_kind": "chip",
                          "undo_of": None}


def test_plan_without_action_writes_plan_event(client, repos, scripted):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)
    repos._events.clear()
    res = client.post("/plan", json={"conversation_id": conv_id})
    assert res.status_code == 200
    assert [(e["kind"], e["data"]["action_kind"]) for e in repos._events] == [("plan", None)]


def test_event_write_failure_does_not_fail_the_turn(client, repos, scripted, monkeypatch):
    _register(client)
    conv_id = _chat_with_plan(client, scripted)

    async def boom(*a, **kw):
        raise OSError("db down")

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
    assert created.status_code == 200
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
    prep = await conversations.prepare_turn(repos, user, conv.id, "こんにちは", T0)
    assert prep.plan_payload is None
    assert prep.messages[-1].content == "こんにちは"
