"""会話 API のテスト用の fixture（メモリ上のリポジトリー・TestClient・台本つきの LLM）と、SSE の読み取り。"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.catalog.activity_store import get_planning_data
from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import chat as chat_router
from app.schemas.plan import PlanPayload, PlanState
from app.usecases.accounts import accounts
from app.usecases.planning.apply.restore import attach_dismissed
from app.usecases.planning.run.engine import plan
from app.usecases.records import conversations, plan_action
from tests.support.clock import DAY
from tests.support.planning_fakes import NOW, fair, state

T0 = datetime(2026, 10, 17, 1, 0, tzinfo=UTC)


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


DONE = {
    "event": "done",
    "data": {
        "finish_reason": "stop",
        "citations": [{"doc": "a.md", "heading_path": ["x"]}],
        "tool_calls": 1,
        "context_chars_used": 100,
        "highlights": [{"start": 0, "end": 2, "kind": "plan", "text": "最終"}],
    },
}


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


def _failing_client(exc: Exception):
    """repos の全メソッドが exc を投げるクライアント（登録は fail を立てる前に済ませる）。"""

    class Boom(MemoryRepos):
        fail = False

        def __getattribute__(self, name):
            attr = super().__getattribute__(name)
            if not name.startswith("_") and callable(attr) and super().__getattribute__("fail"):
                if (
                    name == "transaction"
                ):  # transaction() は非同期のコンテキストマネージャ：入る時点で失敗する（接続できない）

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
