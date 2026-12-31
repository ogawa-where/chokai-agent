"""「保存先に接続できません」503 にする失敗の判定（core/errors.is_db_unavailable）。
asyncpg は接続切断・タイムアウト・デッドロックなどを素の DBAPIError で投げるので、型でなく connection_invalidated と SQLSTATE で判定する。
合成の例外は判定表、db マークは本物の例外"""

from __future__ import annotations

import asyncio
import socket

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, InterfaceError, InternalError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.core.errors import is_db_unavailable


class _PgError(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


def _dbapi(sqlstate: str | None, cls=DBAPIError, invalidated: bool = False):
    orig = _PgError(sqlstate) if sqlstate else Exception("x")
    exc = cls("select 1", {}, orig)
    exc.connection_invalidated = invalidated
    return exc


@pytest.mark.parametrize(
    "exc",
    [
        ConnectionRefusedError(),
        TimeoutError(),
        socket.gaierror(),
        PoolTimeoutError("pool"),
        OperationalError("s", {}, Exception()),
        InterfaceError("s", {}, Exception()),
        _dbapi("08003"),
        _dbapi("57P03"),
        _dbapi("53300"),
        _dbapi("57014"),
        _dbapi("55P03"),
        _dbapi("40P01"),
        _dbapi("40001"),
        _dbapi(None, invalidated=True),
        _dbapi(None, InternalError, invalidated=True),
    ],
)
def test_temporary_failures_are_db_unavailable(exc):
    assert is_db_unavailable(exc)


@pytest.mark.parametrize(
    "exc",
    [
        _dbapi("23505", IntegrityError),
        _dbapi("22003"),
        _dbapi("22012"),
        _dbapi("42P01"),
        _dbapi(None),
        OSError("file missing"),
        RuntimeError("bug"),
        ValueError(),
    ],
)
def test_bugs_and_data_errors_are_not(exc):
    assert not is_db_unavailable(exc)


@pytest.mark.db
@pytest.mark.asyncio
async def test_real_postgres_terminated_backend_is_db_unavailable(db_url):
    """処理中の接続を pg_terminate_backend で切られた（サーバーの再起動・停止と同じ）失敗。"""
    from app.crud.db import make_engine

    victim, killer = make_engine(db_url), make_engine(db_url)
    try:
        async with victim.connect() as conn:
            pid = (await conn.execute(text("select pg_backend_pid()"))).scalar_one()
            async with killer.connect() as k:
                await k.execute(text("select pg_terminate_backend(:p)"), {"p": pid})
            with pytest.raises(Exception) as caught:
                await conn.execute(text("select 1"))
        assert is_db_unavailable(caught.value), repr(caught.value)
    finally:
        await victim.dispose()
        await killer.dispose()


@pytest.mark.db
@pytest.mark.asyncio
async def test_real_postgres_lock_timeout_is_db_unavailable(db_url):
    """ロック待ちが lock_timeout を超えた失敗（55P03）。"""
    from app.crud.db import make_engine

    engine = make_engine(db_url)
    try:
        async with engine.connect() as holder, engine.connect() as waiter:
            await holder.execute(text("select pg_advisory_lock(4242)"))
            await waiter.execute(text("set lock_timeout = '100ms'"))
            with pytest.raises(Exception) as caught:
                await asyncio.wait_for(waiter.execute(text("select pg_advisory_lock(4242)")), 5)
            await holder.execute(text("select pg_advisory_unlock(4242)"))
        assert is_db_unavailable(caught.value), repr(caught.value)
    finally:
        await engine.dispose()


@pytest.mark.db
@pytest.mark.asyncio
async def test_real_postgres_data_errors_are_not_db_unavailable(db_url):
    """0 での割り算（22012）は保存先の停止ではない（500 のまま見せる）。"""
    from app.crud.db import make_engine

    engine = make_engine(db_url)
    try:
        async with engine.connect() as conn:
            with pytest.raises(Exception) as caught:
                await conn.execute(text("select 1/0"))
        assert not is_db_unavailable(caught.value), repr(caught.value)
    finally:
        await engine.dispose()


@pytest.mark.parametrize(
    "sqlstate,status", [("57P03", 503), ("53300", 503), ("40P01", 503), ("55P03", 503), ("23505", 500), ("22003", 500)]
)
def test_http_status_follows_the_sqlstate_of_a_bare_dbapi_error(sqlstate, status):
    """asyncpg の例外は素の DBAPIError で届く。ハンドラ・セッション解決・SSE 前の準備のどれでも SQLSTATE で 503 か 500 を決める。"""
    from app.core.startup import set_repos
    from tests.support.conversations_support import _failing_client, _register

    try:
        r, c = _failing_client(_dbapi(sqlstate))
        _register(c)
        r.fail = True
        assert c.get("/conversations").status_code == status  # 利用者を引く段階（current_user）の失敗は…
    finally:
        set_repos(None)
