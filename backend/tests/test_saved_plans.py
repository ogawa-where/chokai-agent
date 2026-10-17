"""「元に戻す」をサーバの記録（snapshot）で動かす（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.3）。

undo は PlanAction.kind="undo"。会話の snapshot 列の「1つ前」の state から組み直し、新しい snapshot
（trigger="undo", undo_of=戻す前の最新）を書く。trigger="undo" の行は「1つ前」の数え上げで飛ばす
（2回押すと2つ前）。DB は使わない（MemoryRepos）。build_plan は固定の現在時刻で、気象だけ差し替えられる
本物の plan() に置き換える（入力の state をそのまま反映する）。
"""
from __future__ import annotations

import asyncio
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.core.startup import set_repos
from app.crud.activity_store import get_planning_data
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import chat as chat_router
from app.schemas.plan import PlanAction, PlanPayload
from app.usecases import conversations
from app.usecases.planning.engine import attach_dismissed, plan
from app.usecases.planning.preferences import ActionError, apply_action
from tests.planning_fakes import NOW, fair, rain, state

DAY = date(2026, 10, 18)
UNDO = {"kind": "undo"}
WATER = {"kind": "chip", "chip_id": "more:water"}
EASIER = {"kind": "chip", "chip_id": "easier"}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def repos():
    r = MemoryRepos()
    set_repos(r)
    yield r
    set_repos(None)


@pytest.fixture
def client(repos):
    return TestClient(create_app())


@pytest.fixture
def weather(monkeypatch):
    """build_plan を、固定の現在時刻・差し替えられる気象（既定は晴れ）で組む本物の plan() にする。"""
    data = get_planning_data()
    box = {"w": fair(DAY)}

    async def fake_build_plan(st, action=None, *, now=None, settings=None):
        return attach_dismissed(plan(st, NOW, box["w"], action, data=data), data)

    monkeypatch.setattr(conversations, "build_plan", fake_build_plan)
    return box


@pytest.fixture
def chat_plan(monkeypatch, client, weather):
    """ログインして、/chat のプランのターンを1回通した会話の id を返す（snapshot 1つ目、trigger="chat"）。"""
    data = get_planning_data()

    async def fake_stream(messages, **kwargs):
        payload = attach_dismissed(plan(state(DAY), NOW, weather["w"], data=data), data)
        yield {"event": "plan", "data": payload.model_dump(mode="json")}
        yield {"event": "token", "data": {"text": "はい"}}
        yield {"event": "done", "data": {"finish_reason": "stop", "citations": [], "tool_calls": 1,
                                         "context_chars_used": 0}}

    monkeypatch.setattr(chat_router, "stream_chat_turn", fake_stream)
    assert client.post("/auth/register", json={"display_name": "はるか"}).status_code == 200
    res = client.post("/chat", json={"message": "10月18日に"})
    assert res.status_code == 200
    return int(res.headers["x-conversation-id"])


def _post(client, conv_id, action):
    return client.post("/plan", json={"conversation_id": conv_id, "action": action})


def _ok(client, conv_id, action) -> dict:
    res = _post(client, conv_id, action)
    assert res.status_code == 200, res.text
    return res.json()


def _snaps(repos, conv_id):
    return run(repos.list_snapshots(conv_id))


# --- chip → undo ------------------------------------------------------------------


def test_undo_after_chip_restores_the_state_before_the_chip(client, repos, chat_plan):
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]
    chip = _ok(client, conv_id, WATER)
    assert chip["plan"]["plan_state"]["interests"] != first.payload["plan_state"]["interests"]

    body = _ok(client, conv_id, UNDO)
    s1, s2, s3 = _snaps(repos, conv_id)
    assert s3.id == body["snapshot_id"]
    assert s3.trigger == "undo"
    assert s3.undo_of == chip["snapshot_id"] == s2.id
    assert s3.action["kind"] == "undo"
    # 会話の state も嗜好（interests）も chip の前に戻る
    assert s3.state == s1.state
    assert body["plan"]["plan_state"] == s1.payload["plan_state"]
    assert body["plan"]["slots"] == s1.payload["slots"]
    assert body["plan"]["change_note"] == "1つ前のプランに戻しました"
    notes = [m.content for m in run(repos.list_messages(conv_id)) if m.meta.get("kind") == "plan_note"]
    assert notes[-1] == "（プランを更新しました：1つ前のプランに戻しました）"
    assert repos._events[-1]["kind"] == "undo"
    assert repos._events[-1]["data"]["undo_of"] == s2.id


def test_chip_after_undo_applies_to_the_undone_state(client, repos, chat_plan):
    """Review Focus 1：undo の後の chip は undo 後の状態に当たる（undo 前の state に戻らない）。"""
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0].payload["plan_state"]
    water = _ok(client, conv_id, WATER)["plan"]["plan_state"]
    _ok(client, conv_id, UNDO)
    after = _ok(client, conv_id, EASIER)["plan"]["plan_state"]
    # 水辺のチップは消えたまま、新しいチップだけが効く
    assert after["interests"] == first["interests"]
    assert after["interests"] != water["interests"]
    assert after["conditions"]["effort"] != first["conditions"]["effort"]
    # この chip の1つ前は undo 後（＝最初）の状態
    back = _ok(client, conv_id, UNDO)["plan"]["plan_state"]
    assert back["interests"] == first["interests"]
    assert back["conditions"] == first["conditions"]


def test_undo_twice_goes_two_steps_back(client, repos, chat_plan):
    conv_id = chat_plan
    _ok(client, conv_id, WATER)
    _ok(client, conv_id, EASIER)
    s1, s2, s3 = _snaps(repos, conv_id)
    u1 = _ok(client, conv_id, UNDO)
    assert u1["plan"]["plan_state"] == s2.payload["plan_state"]
    u2 = _ok(client, conv_id, UNDO)
    assert u2["plan"]["plan_state"] == s1.payload["plan_state"]
    rows = _snaps(repos, conv_id)
    assert rows[-1].undo_of == u1["snapshot_id"]
    assert rows[-1].state == s1.state
    # 最初より前には戻れない
    assert _post(client, conv_id, UNDO).status_code == 422
    assert len(_snaps(repos, conv_id)) == 5


# --- 戻せないとき（Review Focus 2） ----------------------------------------------------


def test_undo_on_the_first_snapshot_is_422_and_changes_nothing(client, repos, chat_plan):
    conv_id = chat_plan
    before = run(repos.latest_snapshot(conv_id))
    msgs = len(run(repos.list_messages(conv_id)))
    events = len(repos._events)
    res = _post(client, conv_id, UNDO)
    assert res.status_code == 422
    assert res.json()["detail"] == "戻せるプランがありません"
    assert run(repos.latest_snapshot(conv_id)) == before
    assert len(_snaps(repos, conv_id)) == 1
    assert len(run(repos.list_messages(conv_id))) == msgs
    assert len(repos._events) == events


def test_undo_without_any_snapshot_is_422(client, repos, weather):
    assert client.post("/auth/register", json={"display_name": "はるか"}).status_code == 200
    conv_id = client.post("/conversations").json()["conversation"]["id"]
    assert _post(client, conv_id, UNDO).status_code == 422
    assert _snaps(repos, conv_id) == []


def test_apply_action_rejects_undo():
    """undo は usecase（conversations.apply_plan_action）で先に捌く。apply_action まで来たら不正。"""
    with pytest.raises(ActionError):
        apply_action(state(DAY), PlanAction(kind="undo"), today=DAY, data=get_planning_data(),
                     current_area=None, current_slots={})


# --- can_undo ----------------------------------------------------------------------


def test_can_undo_follows_the_history(client, repos, chat_plan):
    conv_id = chat_plan
    assert _snaps(repos, conv_id)[0].payload["can_undo"] is False
    chip = _ok(client, conv_id, WATER)
    assert chip["plan"]["can_undo"] is True
    assert _snaps(repos, conv_id)[-1].payload["can_undo"] is True
    back = _ok(client, conv_id, UNDO)
    assert back["plan"]["can_undo"] is False
    assert _snaps(repos, conv_id)[-1].payload["can_undo"] is False
    # 2つ積んで1つ戻すと、まだ戻せる
    _ok(client, conv_id, WATER)
    _ok(client, conv_id, EASIER)
    assert _ok(client, conv_id, UNDO)["plan"]["can_undo"] is True


def test_chat_plan_event_carries_can_undo(client, repos, chat_plan, monkeypatch, weather):
    """/chat のプランも can_undo を付けて流す（2つ目のプランなら戻せる）。"""
    conv_id = chat_plan
    res = client.post("/chat", json={"conversation_id": conv_id, "message": "もう一度"})
    assert res.status_code == 200
    block = next(b for b in res.text.split("\n\n") if b.startswith("event: plan"))
    assert '"can_undo": true' in block or '"can_undo":true' in block
    assert _snaps(repos, conv_id)[-1].payload["can_undo"] is True


# --- 天気 ---------------------------------------------------------------------------


def test_undo_notes_a_weather_update(client, repos, chat_plan, weather):
    conv_id = chat_plan
    _ok(client, conv_id, WATER)
    weather["w"] = rain(DAY)
    body = _ok(client, conv_id, UNDO)
    assert body["plan"]["change_note"] == "1つ前のプランに戻しました。天気の情報が更新されました"


def test_previous_state_skips_undo_rows(repos):
    """previous_state は (state, snapshot_id)。undo の行は undo_of の1つ前と同じものとして数える。"""
    async def go():
        conv = await repos.create_conversation(1, "t")
        p = PlanPayload(status="need_date", plan_state=state(DAY))
        d = p.model_dump(mode="json")
        a = await repos.add_snapshot(conv.id, d, {"tag": "a"}, None, "chat", None)
        assert await conversations.previous_state(repos, conv.id) is None
        b = await repos.add_snapshot(conv.id, d, {"tag": "b"}, None, "plan", None)
        got = await conversations.previous_state(repos, conv.id)
        assert got is not None and got[1] == a.id
        u = await repos.add_snapshot(conv.id, d, {"tag": "a"}, None, "undo", b.id)
        assert await conversations.previous_state(repos, conv.id) is None
        c = await repos.add_snapshot(conv.id, d, {"tag": "c"}, None, "plan", None)
        got = await conversations.previous_state(repos, conv.id)
        assert got is not None and got[1] == a.id  # u は a と同じもの（b を戻した）
        assert c.seq == 4
    run(go())
