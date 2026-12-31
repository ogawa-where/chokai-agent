"""同じ会話への /plan が同時に 2 本来たときの扱い。build_plan に待ちを入れて、読みと書きの間に割り込ませる。"""

from __future__ import annotations

import asyncio

import pytest

from app.schemas.plan import PlanAction
from app.usecases.records import plan_action
from tests.api.test_saved_plans import (
    EASIER,
    UNDO,
    WATER,
    chat_plan,
    client,
    repos,
    weather,
)


@pytest.fixture
def slow_build(monkeypatch):
    real = plan_action.build_plan

    async def slow(*args, **kwargs):
        await asyncio.sleep(0.05)  # LLM・天気を待つ間に、もう 1 本が最新の snapshot を読む
        return await real(*args, **kwargs)

    monkeypatch.setattr(plan_action, "build_plan", slow)


@pytest.mark.asyncio
async def test_two_different_chips_at_once_both_end_up_in_the_state(repos, client, chat_plan, weather, slow_build):
    from datetime import UTC, datetime

    conv = await repos.get_conversation(chat_plan)
    user = await repos.get_user(conv.user_id)
    now = datetime.now(UTC)
    await asyncio.gather(
        plan_action.apply_plan_action(repos, user, conv.id, PlanAction(**WATER), now),
        plan_action.apply_plan_action(repos, user, conv.id, PlanAction(**EASIER), now),
    )
    final = (await repos.latest_snapshot(conv.id)).payload["plan_state"]
    first = (await repos.list_snapshots(conv.id))[0].payload["plan_state"]
    assert final["interests"] != first["interests"], "水辺のチップが上書きで消えた"
    assert final["conditions"]["effort"] != first["conditions"]["effort"], "楽なチップが上書きで消えた"


@pytest.mark.asyncio
async def test_two_undos_at_once_go_two_steps_back(repos, client, chat_plan, weather, slow_build):
    from datetime import UTC, datetime

    conv = await repos.get_conversation(chat_plan)
    user = await repos.get_user(conv.user_id)
    now = datetime.now(UTC)
    await plan_action.apply_plan_action(repos, user, conv.id, PlanAction(**WATER), now)
    await plan_action.apply_plan_action(repos, user, conv.id, PlanAction(**EASIER), now)
    first = (await repos.list_snapshots(conv.id))[0].payload["plan_state"]
    await asyncio.gather(
        plan_action.apply_plan_action(repos, user, conv.id, PlanAction(**UNDO), now),
        plan_action.apply_plan_action(repos, user, conv.id, PlanAction(**UNDO), now),
    )
    final = (await repos.latest_snapshot(conv.id)).payload["plan_state"]
    assert final["interests"] == first["interests"] and final["conditions"] == first["conditions"]
