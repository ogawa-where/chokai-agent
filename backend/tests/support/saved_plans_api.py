"""保存したプラン API のテスト用の fixture（リポジトリー・TestClient・天気・プラン作成の差し替え）。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.catalog.activity_store import get_planning_data
from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import chat as chat_router
from app.usecases.planning.apply.restore import attach_dismissed
from app.usecases.planning.run.engine import plan
from app.usecases.records import plan_action
from tests.support.clock import DAY
from tests.support.planning_fakes import NOW, fair, state

UNDO = {"kind": "undo"}


WATER = {"kind": "chip", "chip_id": "more:water"}


EASIER = {"kind": "chip", "chip_id": "easier"}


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
    """build_plan を、固定の現在時刻・差し替えられる気象（既定は晴れ）で組む本物の plan にする。"""
    data = get_planning_data()
    box = {"w": fair(DAY)}

    async def fake_build_plan(st, action=None, *, now=None, settings=None, lang="ja"):
        return attach_dismissed(plan(st, NOW, box["w"], action, data=data), data)

    monkeypatch.setattr(plan_action, "build_plan", fake_build_plan)
    return box


@pytest.fixture
def chat_plan(monkeypatch, client, weather):
    """ログインして、/chat のプランのターンを1回通した会話の id を返す（snapshot 1つ目、trigger="chat"）。"""
    data = get_planning_data()

    async def fake_stream(messages, **kwargs):
        payload = attach_dismissed(plan(state(DAY), NOW, weather["w"], data=data), data)
        yield {"event": "plan", "data": payload.model_dump(mode="json")}
        yield {"event": "token", "data": {"text": "はい"}}
        yield {
            "event": "done",
            "data": {"finish_reason": "stop", "citations": [], "tool_calls": 1, "context_chars_used": 0},
        }

    monkeypatch.setattr(chat_router, "stream_chat_turn", fake_stream)
    assert client.post("/auth/register", json={"display_name": "はるか"}).status_code == 201
    res = client.post("/chat", json={"message": "10月18日に"})
    assert res.status_code == 200
    return int(res.headers["x-conversation-id"])
