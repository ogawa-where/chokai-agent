"""40a の HTTP 契約（TestClient を使うため、制約のある環境では実行しない）。"""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from planning_fakes import fair
from test_planning_edit_engine import DAY, NOW, D, run, setup

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import chat as chat_router
from app.routers._deps import current_user
from app.schemas.plan import Chip, PlanAction
from app.usecases import conversations, plan_action
from app.usecases.planning.core.turn_args import EditSpec
from app.usecases.planning.run.engine import plan


@pytest.fixture
def api(monkeypatch):
    repos = MemoryRepos()
    user = asyncio.run(repos.create_user("test40", "試験", "ja"))
    conv = asyncio.run(repos.create_conversation(user.id, "試験"))
    set_repos(repos)
    app = create_app()
    app.dependency_overrides[current_user] = lambda: user

    async def weather(**kwargs):
        return fair(DAY, now=NOW)

    async def build(st, action=None, **kwargs):
        return plan(st, NOW, fair(DAY, now=NOW), action, data=D, lang=kwargs.get("lang", "ja"))

    monkeypatch.setattr("app.clients.jma_client.fetch_weather_context", weather)
    monkeypatch.setattr(plan_action, "build_plan", build)
    monkeypatch.setattr(chat_router, "utcnow", lambda: NOW)
    monkeypatch.setattr("app.routers.plan.utcnow", lambda: NOW)
    yield TestClient(app), repos, user, conv
    set_repos(None)


def test_event_auth():
    set_repos(MemoryRepos())
    try:
        response = TestClient(create_app()).post(
            "/events", json={"kind": "timeline_tap", "data": {"kind": "pin", "no": 1}}
        )
        assert response.status_code == 401
    finally:
        set_repos(None)


def test_events_ownership_and_storage(api):
    client, repos, user, conv = api
    request = {"conversation_id": conv.id, "kind": "timeline_tap", "data": {"kind": "leg", "from_no": 0, "to_no": 50}}
    assert client.post("/events", json=request).status_code == 204
    event = repos._events[-1]
    assert event.user_id == user.id and event.conversation_id == conv.id
    assert event.kind == "timeline_tap"
    assert event.data == {**request["data"], "no": None}
    other = asyncio.run(repos.create_user("other40", "別の人", "ja"))
    foreign = asyncio.run(repos.create_conversation(other.id, "別の会話"))
    count = len(repos._events)
    assert client.post("/events", json={**request, "conversation_id": foreign.id}).status_code == 404
    assert len(repos._events) == count
    assert client.post("/events", json={**request, "conversation_id": None}).status_code == 204


@pytest.mark.parametrize(
    "data",
    [
        {"kind": "pin", "no": -1},
        {"kind": "pin", "no": 101},
        {"kind": "leg", "from_no": 101},
        {"kind": "leg", "to_no": -1},
        {"kind": "pin", "no": True},
        {"kind": "other"},
        {"kind": "pin", "extra": 1},
        {"kind": "activity", "no": 1.5},
    ],
)
def test_event_rejects_invalid_data(api, data):
    client, repos, _, _ = api
    assert client.post("/events", json={"kind": "timeline_tap", "data": data}).status_code == 422
    assert not repos._events


def test_event_rejects_extra_top_level(api):
    client, _, _, _ = api
    assert client.post("/events", json={"kind": "timeline_tap", "data": {"kind": "pin"}, "extra": 1}).status_code == 422


def test_done_contains_thought_before_persistence(api, monkeypatch):
    client, repos, _, conv = api

    async def stream(*args, **kwargs):
        yield {"event": "tool_start", "data": {"id": "s", "tool": "search_knowledge", "queries": ["丸池様 営業時間"]}}
        yield {"event": "tool_end", "data": {"id": "s", "tool": "search_knowledge", "hit_count": 1}}
        yield {"event": "token", "data": {"text": "資料を確認しました。"}}
        yield {"event": "done", "data": {"finish_reason": "stop", "tool_calls": 1}}

    monkeypatch.setattr(chat_router, "stream_chat_turn", stream)
    response = client.post("/chat", json={"conversation_id": conv.id, "message": "営業時間は？"})
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    done = events[-1]
    assert done["thought"] and done["elapsed_ms"] >= 0
    rows = asyncio.run(repos.list_messages(conv.id))
    assert rows[-1].meta["thought"] == done["thought"]
    assert rows[-1].meta["elapsed_ms"] == done["elapsed_ms"]
