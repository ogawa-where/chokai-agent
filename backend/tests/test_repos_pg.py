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


async def test_outer_repos_inside_transaction_is_outside_the_transaction(pg_repos_committing: PgRepos):
    """transaction() のブロックの中で外側の repos に書くと、ブロックが失敗しても残る（MemoryRepos は検出して失敗させる）。"""
    r = pg_repos_committing
    u = await r.create_user("o01", "O", "ja")
    with pytest.raises(RuntimeError):
        async with r.transaction() as tx:
            await tx.set_preferences(u.id, {"x": 1})
            await r.set_user_lang(u.id, "en")  # 誤用: 外側
            raise RuntimeError("失敗")
    assert await r.get_preferences(u.id) is None
    assert (await r.get_user(u.id)).lang == "en"


async def test_prepare_turn_concurrent_same_client_turn_id_keeps_one_turn(pg_repos_committing: PgRepos):
    """同じ client_turn_id の prepare_turn を同時に 2 本（新しい会話）：1 本だけ通り、もう 1 本は TurnAlreadySent で何も残さない。"""
    from datetime import UTC, datetime

    from app.usecases import conversations, turn_prep

    r = pg_repos_committing
    u = await r.create_user("dup01", "D", "ja")
    turn_id = "12345678-1234-1234-1234-123456789abc"
    results = await asyncio.gather(
        *(turn_prep.prepare_turn(r, u, None, "hello", datetime.now(UTC), client_turn_id=turn_id) for _ in range(2)),
        return_exceptions=True,
    )
    assert sorted(type(x).__name__ for x in results) == ["TurnAlreadySent", "TurnPrep"], results
    assert isinstance(next(x for x in results if isinstance(x, Exception)), conversations.TurnAlreadySent)
    assert len(await r.list_conversations(u.id)) == 1
