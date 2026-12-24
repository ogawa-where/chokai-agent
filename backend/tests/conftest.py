from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest
import pytest_asyncio

from app.catalog.knowledge_store import KnowledgeStore
from app.core.settings import get_settings

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_SET = REPO_ROOT / "eval" / "retrieval_eval_set.jsonl"


@pytest.fixture(scope="session")
def settings():
    return get_settings()


@pytest.fixture(scope="session")
def store(settings) -> KnowledgeStore:
    """チャンク・行インデックスのみ（モデルは遅延ロードなので高速）。"""
    return KnowledgeStore(settings)


@pytest.fixture(scope="session")
def indexed_store(store) -> KnowledgeStore:
    """密＋疎インデックスまで用意したストア（初回はモデルロード＋構築が走る）。"""
    store.ensure_index()
    return store


@pytest.fixture(scope="session")
def eval_questions() -> list[dict]:
    return [
        json.loads(line)
        for line in EVAL_SET.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


# --- PostgreSQL の統合テスト（@pytest.mark.db。設計書 §4.4：DB が無ければ skip） ---

DB_URL_ENV = "DATABASE_URL_TEST"
_db_unreachable: str | None = None  # None=未確認、""=到達できる、それ以外=skip の理由


def _db_skip_reason() -> str:
    """DATABASE_URL_TEST が無いか接続できなければ skip の理由を返す（1プロセス1回だけ確かめる）。"""
    global _db_unreachable
    if _db_unreachable is not None:
        return _db_unreachable
    url = os.environ.get(DB_URL_ENV)
    if not url:
        _db_unreachable = f"{DB_URL_ENV} が未設定"
        return _db_unreachable

    async def probe() -> None:
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        engine = create_async_engine(url, connect_args={"timeout": 3})
        try:
            async with engine.connect() as conn:
                await conn.execute(text("select 1"))
        finally:
            await engine.dispose()

    try:
        asyncio.run(probe())
        _db_unreachable = ""
    except Exception as e:  # noqa: BLE001 - 接続できない理由は問わず skip
        _db_unreachable = f"{DB_URL_ENV} に接続できない: {e!r}"
    return _db_unreachable


def pytest_collection_modifyitems(config, items):
    db_items = [it for it in items if it.get_closest_marker("db")]
    if not db_items:
        return
    reason = _db_skip_reason()
    if reason:
        if os.environ.get("REQUIRE_DB") == "1":
            raise pytest.UsageError(reason)
        for it in db_items:
            it.add_marker(pytest.mark.skip(reason=reason))


@pytest.fixture(scope="session")
def db_url() -> str:
    """移行（alembic upgrade head）済みのテスト用 DB の URL。"""
    from sqlalchemy import make_url

    from app.core.startup import upgrade_head

    url = os.environ[DB_URL_ENV]
    # 全表を空にするテストがあるので、移行を流す前にテスト用 DB（_test で終わる名前）かを確かめる
    name = make_url(url).database or ""
    if not name.endswith("_test"):
        pytest.skip(f"{DB_URL_ENV} の DB 名 {name!r} が _test で終わらない（テスト用 DB 以外には移行も流さない）")
    upgrade_head(url)
    return url


@pytest_asyncio.fixture
async def pg_repos(db_url):
    """1テスト1トランザクションの PgRepos。終わったら巻き戻す（各メソッドの commit は savepoint になる）。"""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.crud.repos_pg import PgRepos

    engine = create_async_engine(db_url)
    try:
        async with engine.connect() as conn:
            trans = await conn.begin()
            sm = async_sessionmaker(
                bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
            )
            try:
                yield PgRepos(sm)
            finally:
                await trans.rollback()
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def pg_repos_committing(db_url):
    """本当に commit する PgRepos（同時実行のテスト用。1接続の巻き戻しでは並行トランザクションを作れない）。

    終わったら全表を空にする。消してよいのはテスト用 DB だけなので、DB 名が _test で終わらなければ skip。
    """
    from sqlalchemy import make_url, text
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.crud.db import make_engine
    from app.crud.models import Base
    from app.crud.repos_pg import PgRepos

    name = make_url(db_url).database or ""
    if not name.endswith("_test"):
        pytest.skip(f"{DB_URL_ENV} の DB 名 {name!r} が _test で終わらない（全表を TRUNCATE するため拒否）")
    engine = make_engine(db_url)
    try:
        yield PgRepos(async_sessionmaker(engine, expire_on_commit=False))
    finally:
        async with engine.begin() as conn:
            tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
            await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        await engine.dispose()


@pytest.fixture(autouse=True)
def disable_question_writer(monkeypatch):
    monkeypatch.setenv("QUESTION_WRITER", "false")
    monkeypatch.setenv("INTENT_LLM_ENABLED", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def title_llm_offline(monkeypatch):
    """題の背景生成も試験では外部 LLM を呼ばない（専用試験は差し替える）。"""
    from app.usecases import conversation_titles
    class OfflineTitle:
        async def ainvoke(self, messages):
            from types import SimpleNamespace
            return SimpleNamespace(content="")
    original = conversation_titles.build_title_llm
    monkeypatch.setattr(conversation_titles, "build_title_llm", lambda settings: OfflineTitle())
    return original


@pytest.fixture(autouse=True)
def intent_llm_offline(monkeypatch):
    """収集時に作られた Settings が有効でも、意図判定は外部へ接続しない。"""
    from types import SimpleNamespace

    from app.usecases import intent_router

    class OfflineIntent:
        async def ainvoke(self, messages):
            return SimpleNamespace(content='')

    monkeypatch.setattr(intent_router, 'build_intent_llm', lambda settings: OfflineIntent())


@pytest.fixture(autouse=True)
def health_probe_cache_clean():
    """/health の vLLM 確認の使い回し（数秒）が、試験の間で残らないようにする。"""
    from app.routers import health

    health.reset_probe_cache()
    yield
    health.reset_probe_cache()
