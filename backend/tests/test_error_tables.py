"""エラーの対応表・code の型・500 とログの扱いの固定（routers/_errors.py、schemas/errors.py）。"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import get_args

import pytest
from fastapi.testclient import TestClient
from starlette.responses import StreamingResponse

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import _errors
from app.routers._sse import sse_error_for
from app.schemas.chat import ErrorEvent
from app.schemas.errors import SSE_ERROR_CODES, ErrorCode, SseErrorCode
from app.usecases.accounts import accounts, admin
from app.usecases.backends import llm_profile, voice
from app.usecases.backends.chat_limit import ChatBusy
from app.usecases.planning.apply.preferences import ActionError
from app.usecases.records import conversations, plan_action

APP = Path(__file__).resolve().parents[1] / "app"


def test_keyed_tables_cover_every_key_of_their_exception():
    """例外側の Literal の全値が表にある（足し忘れが実行時の KeyError＝500 にならない）。"""
    for table, keys in (
        (_errors._LOGIN_PROBLEMS, accounts.LoginCode),
        (_errors._ROLE_PROBLEMS, admin.RoleCode),
        (_errors.VOICE_PROBLEMS, voice.VoiceKey),
    ):
        assert set(table) == set(get_args(keys))
        assert all(code in get_args(ErrorCode) for _, code in table.values())
    for code in get_args(accounts.LoginCode):
        problem = _errors.problem_of(accounts.LoginFailure(code, "ja"))
        assert problem is not None and problem.code == code
    for code in get_args(admin.RoleCode):
        problem = _errors.problem_of(admin.RoleError(code, "x"))
        assert problem is not None and problem.code == code


def test_sse_codes_are_a_subset_of_error_codes_and_cover_what_is_emitted():
    assert set(get_args(SseErrorCode)) <= set(get_args(ErrorCode))
    emitted = set()
    # usecases/chat_turn/（読むだけ）が流す code、chat・plan が直接作る code
    chat_turn = "\n".join(f.read_text(encoding="utf-8") for f in sorted((APP / "usecases" / "chat_turn").glob("*.py")))
    assert re.search(r'code="\w+"', chat_turn), "chat_turn パッケージから code を 1 件も拾えていない"
    emitted |= set(re.findall(r'code="(\w+)"', chat_turn))
    emitted |= set(re.findall(r'"(llm_\w+)"', chat_turn))
    for name in ("chat.py", "plan.py"):
        emitted |= set(re.findall(r'sse_error\(\s*"(\w+)"', (APP / "routers" / name).read_text(encoding="utf-8")))
    assert {"generic", "llm_unreachable", "llm_timeout", "chat_capacity"} <= emitted
    assert emitted <= set(SSE_ERROR_CODES), emitted - set(SSE_ERROR_CODES)
    # /plan の流れに出うる、HTTP の表の例外（ほかは generic にする）
    for exc, code in [(ChatBusy(), "chat_busy"), (conversations.ConversationNotFound(1), "conversation_not_found")]:
        event = sse_error_for(exc)
        assert event is not None and event["data"]["code"] == code
    assert sse_error_for(llm_profile.ProfileConflict("x")) is None  # 表にはあるが SSE には流さない
    with pytest.raises(ValueError):
        ErrorEvent(message="x", code="unauthenticated")  # type: ignore[arg-type]  # HTTP だけの code は SSE に載せられない


@pytest.fixture
def repos():
    r = MemoryRepos()
    set_repos(r)
    yield r
    set_repos(None)


def test_unexpected_exception_gets_a_json_500_and_is_reraised_for_the_server_to_log(repos):
    """想定外の例外は JSON の 500 にしたうえで再送出する（traceback はサーバー＝uvicorn が出す。握りつぶさない）。"""
    app = create_app()

    @app.get("/boom")
    async def boom():
        raise RuntimeError("boom")

    assert TestClient(app, raise_server_exceptions=False).get("/boom").json() == {
        "detail": "Internal Server Error",
        "code": "internal_error",
    }
    with pytest.raises(RuntimeError, match="boom"):
        TestClient(app, raise_server_exceptions=True).get("/boom")


def test_table_exception_after_the_response_started_is_not_swallowed(repos):
    """応答が始まった後に表の例外が飛んでも、握りつぶさず再送出する（サーバーのログに残る）。"""
    app = create_app()

    @app.get("/late")
    async def late():
        async def body():
            yield b"data: 1\n\n"
            raise ChatBusy

        return StreamingResponse(body(), media_type="text/event-stream")

    with pytest.raises(RuntimeError):  # 「handler があるのに response started」。元の ChatBusy は原因として残る
        TestClient(app, raise_server_exceptions=True).get("/late")


def _login(client: TestClient) -> None:
    assert client.post("/auth/register", json={"display_name": "はるか"}).status_code == 201


def test_plan_stream_logs_an_unexpected_exception_and_sends_generic(repos, monkeypatch, caplog):
    async def apply(*args, **kwargs):
        raise RuntimeError("想定外")

    monkeypatch.setattr(plan_action, "apply_plan_action", apply)
    client = TestClient(create_app(), raise_server_exceptions=False)
    _login(client)
    with caplog.at_level(logging.ERROR):
        res = client.post("/plan", json={"conversation_id": 1}, headers={"accept": "text/event-stream"})
    assert '"code": "generic"' in res.text
    records = [r for r in caplog.records if "プランのストリーム処理に失敗した" in r.getMessage()]
    assert records and records[0].exc_info and records[0].exc_info[0] is RuntimeError


def test_plan_stream_sends_an_action_error_as_invalid_action(repos, monkeypatch):
    async def apply(*args, **kwargs):
        raise ActionError("x")  # ルートが ApiError(invalid_action) にする（HTTP と同じ code）

    monkeypatch.setattr(plan_action, "apply_plan_action", apply)
    client = TestClient(create_app(), raise_server_exceptions=False)
    _login(client)
    res = client.post("/plan", json={"conversation_id": 1}, headers={"accept": "text/event-stream"})
    assert '"code": "invalid_action"' in res.text
