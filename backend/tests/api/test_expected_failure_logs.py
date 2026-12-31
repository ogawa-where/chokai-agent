"""想定内の失敗（LLM 不達・題の生成の失敗・DB 停止でのセッション取得）は 1 行だけ、想定外はスタックトレースつきでログに残す。"""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.errors import describe_failure
from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.usecases.accounts import accounts
from app.usecases.records import conversation_titles as titles
from tests.support.chat_fakes import ScriptedChatModel, collect, store
from tests.support.chat_turn_support import DeadModel

SECRET = "ひみつの本文"


def _records(caplog, text: str):
    return [r for r in caplog.records if text in r.getMessage()]


def test_describe_failure_has_type_names_only():
    exc = OperationalError("select secret", {}, ConnectionRefusedError("password=hunter2"))
    out = describe_failure(exc)
    assert "OperationalError" in out and "ConnectionRefusedError" in out
    assert "hunter2" not in out and "secret" not in out


@pytest.mark.asyncio
async def test_llm_unreachable_logs_one_line_without_traceback(store, caplog):
    with caplog.at_level(logging.DEBUG):
        events = await collect(
            messages=[{"role": "user", "content": SECRET}], llm=DeadModel(script=[{"content": "x"}]), store=store
        )
    assert [e["event"] for e in events] == ["error"]
    (rec,) = _records(caplog, "チャットターンが失敗した")
    assert rec.exc_info is None and rec.levelno == logging.WARNING
    assert "APIConnectionError" in rec.getMessage() and SECRET not in caplog.text


@pytest.mark.asyncio
async def test_unexpected_turn_failure_keeps_the_traceback(store, caplog):
    class Broken(ScriptedChatModel):
        async def _astream(self, *a, **kw):
            raise KeyError("bug")
            yield  # pragma: no cover

    with caplog.at_level(logging.DEBUG):
        await collect(messages=[{"role": "user", "content": "x"}], llm=Broken(script=[{"content": "x"}]), store=store)
    (rec,) = _records(caplog, "チャットターンが失敗した")
    assert rec.exc_info is not None and rec.levelno == logging.ERROR


def _title_conv(repos):
    import asyncio

    user, _ = asyncio.run(accounts.register(repos, "はるか", "ja", __import__("datetime").datetime(2026, 11, 1)))
    conv = asyncio.run(repos.create_conversation(user.id, "仮"))
    asyncio.run(repos.add_message(conv.id, "user", "丸池様について教えてください", {}))
    asyncio.run(repos.add_message(conv.id, "assistant", "湧水の池です。", {}))
    return user, conv


@pytest.mark.parametrize("error, expected_trace", [(TimeoutError(), False), (RuntimeError("bug"), True)])
def test_title_generation_failure_logs(error, expected_trace, monkeypatch, caplog):
    import asyncio

    from app.core.settings import get_settings

    repos = MemoryRepos()
    user, conv = _title_conv(repos)

    class FailedLLM:
        async def ainvoke(self, messages):
            raise error

    monkeypatch.setattr(titles, "build_title_llm", lambda settings: FailedLLM())
    with caplog.at_level(logging.DEBUG):
        assert asyncio.run(titles.retitle(repos, user, conv.id, get_settings()))  # 題は代わりの題になる
    (rec,) = _records(caplog, "conversation title generation failed")
    assert (rec.exc_info is not None) is expected_trace
    assert rec.levelno == (logging.ERROR if expected_trace else logging.WARNING)


def test_session_lookup_during_db_outage_logs_one_line(monkeypatch, caplog):
    set_repos(MemoryRepos())
    client = TestClient(create_app())

    async def down(*args, **kwargs):
        raise OperationalError("select secret_sql", {}, ConnectionRefusedError("hunter2"))

    monkeypatch.setattr(accounts, "resolve_session", down)
    try:
        with caplog.at_level(logging.DEBUG):
            res = client.get("/conversations", cookies={"session": "x"})
    finally:
        set_repos(None)
    assert res.status_code == 503
    recs = _records(caplog, "セッションを引けなかった")
    assert len(recs) == 1 and recs[0].exc_info is None and recs[0].levelno == logging.ERROR
    assert "OperationalError" in recs[0].getMessage()
    assert "hunter2" not in caplog.text and "secret_sql" not in caplog.text


def test_unreachable_is_narrow():
    """DB の接続リセットや、通信エラーの処理中に出た別の誤りまで「LLM に届かない」にしない。"""
    import httpx
    import openai

    from app.usecases.chat_turn.sse_events import error_code, looks_unreachable

    req = httpx.Request("POST", "http://llm/v1")
    assert looks_unreachable(openai.APIConnectionError(request=req))
    assert (
        looks_unreachable(openai.APITimeoutError(request=req))
        and error_code(openai.APITimeoutError(request=req)) == "llm_timeout"
    )
    wrapped = openai.APIConnectionError(request=req)
    wrapped.__cause__ = httpx.ConnectError("refused")
    assert looks_unreachable(wrapped) and error_code(wrapped) == "llm_unreachable"
    assert looks_unreachable(httpx.ConnectTimeout("t")) and error_code(httpx.ConnectTimeout("t")) == "llm_timeout"
    assert not looks_unreachable(ConnectionResetError())  # DB の接続リセットなど
    later = KeyError("bug")
    later.__context__ = openai.APIConnectionError(request=req)  # 接続エラーの処理中に出た別の誤り
    assert not looks_unreachable(later)


@pytest.mark.parametrize(
    "error_name, level",
    [("AuthenticationError", logging.ERROR), ("NotFoundError", logging.ERROR), ("RateLimitError", logging.WARNING)],
)
def test_title_llm_config_errors_log_at_error_without_traceback(error_name, level, monkeypatch, caplog):
    import asyncio

    import httpx
    import openai

    from app.core.settings import get_settings

    repos = MemoryRepos()
    user, conv = _title_conv(repos)
    resp = httpx.Response(401, request=httpx.Request("POST", "http://llm/v1"))
    error = getattr(openai, error_name)("x", response=resp, body=None)

    class FailedLLM:
        async def ainvoke(self, messages):
            raise error

    monkeypatch.setattr(titles, "build_title_llm", lambda settings: FailedLLM())
    with caplog.at_level(logging.DEBUG):
        asyncio.run(titles.retitle(repos, user, conv.id, get_settings()))
    (rec,) = _records(caplog, "conversation title generation failed")
    assert rec.exc_info is None and rec.levelno == level
