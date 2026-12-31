"""snapshot_store を実 PostgreSQL で同時に流す。DATABASE_URL_TEST が無ければ skip。"""

from __future__ import annotations

import asyncio

import pytest

from app.crud.repos_pg import PgRepos
from app.schemas.plan import PlanPayload, PlanState
from app.usecases.records import conversations, snapshot_store
from tests.support.route_payloads import _slot

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


def _plan(aid: str) -> PlanPayload:
    return PlanPayload(status="ok", plan_state=PlanState(), slots=[_slot("morning", 1, aid=aid)])


async def test_concurrent_saves_to_one_conversation_get_distinct_proposal_numbers(pg_repos_committing: PgRepos):
    r = pg_repos_committing
    user = await r.create_user("b3", "B", "ja")
    conv = await r.create_conversation(user.id, "t")
    await snapshot_store.save_snapshot(r, user.id, conv.id, _plan("A0"), "chat", None, None)
    snaps = await asyncio.gather(
        *(snapshot_store.save_snapshot(r, user.id, conv.id, _plan(f"A{i}"), "plan", None, None) for i in range(1, 5))
    )
    numbers = sorted(s.proposal_no for s in snaps)
    assert numbers == [2, 3, 4, 5], numbers
    assert len(await conversations.list_proposals(r, user, conv.id)) == 5
