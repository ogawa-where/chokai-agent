"""PgRepos の往復テスト（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

tests/repo_contract.py の同じ関数を PostgreSQL で流す。DATABASE_URL_TEST が無いか接続できなければ skip
（tests/conftest.py）。各テストは1トランザクションで巻き戻す。
"""
from __future__ import annotations

import asyncio

import pytest

from app.crud.repos_pg import PgRepos
from tests.repo_contract import CONTRACT

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.mark.parametrize("case", CONTRACT, ids=lambda f: f.__name__)
async def test_contract(pg_repos: PgRepos, case):
    await case(pg_repos)


async def test_add_snapshot_concurrent_seq_has_no_gaps_or_duplicates(pg_repos_committing: PgRepos):
    r = pg_repos_committing
    u = await r.create_user("c01", "C", "ja")
    c = await r.create_conversation(u.id, "t")
    rows = await asyncio.gather(
        *(r.add_snapshot(c.id, {"i": i}, {}, None, "chat", None) for i in range(10))
    )
    assert sorted(s.seq for s in rows) == list(range(1, 11))
    assert [s.seq for s in await r.list_snapshots(c.id)] == list(range(1, 11))
