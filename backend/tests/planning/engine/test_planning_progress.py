"""Executed stages, streaming order, request isolation and cancellation."""

import asyncio
from contextlib import aclosing

import pytest

from app.schemas.plan import PlanState
from app.usecases.planning.core.progress import with_progress
from app.usecases.planning.run.engine import plan
from tests.planning.edit.test_planning_edit_engine import DAY, NOW, D, setup
from tests.support.planning_fakes import fair


@pytest.mark.asyncio
async def test_real_engine_stages_precede_result_in_execution_order():
    async def source():
        yield {"event": "tool_start", "data": {"tool": "plan_day"}}
        plan(setup(), NOW, fair(DAY, now=NOW), data=D)
        yield {"event": "plan", "data": {}}

    events = [event async for event in with_progress(source())]
    starts = [e["data"]["planKey"] for e in events if e["event"] == "tool_start" and "planKey" in e["data"]]
    assert starts[:3] == ["read", "weather", "availability"]
    assert "travel" in starts
    assert starts[-1] == "plan"
    assert "next_question" not in starts
    assert events[-1]["event"] == "plan"
    assert len(starts) == len(set(starts))  # repeated candidate trials are one stage


@pytest.mark.asyncio
async def test_missing_date_never_announces_travel_lunch_or_availability():
    async def source():
        plan(PlanState(), NOW, None, data=D)
        yield {"event": "done", "data": {}}

    results = await asyncio.gather(*[collect(with_progress(source())) for _ in range(2)])
    for events in results:
        assert [e["data"]["planKey"] for e in events if e["event"] == "tool_start"] == ["read", "next_question"]


async def collect(stream):
    return [event async for event in stream]


@pytest.mark.asyncio
async def test_disconnect_closes_producer_and_propagates_errors():
    closed = asyncio.Event()

    async def source():
        try:
            yield {"event": "token", "data": {}}
            await asyncio.Event().wait()
        finally:
            closed.set()

    async with aclosing(with_progress(source())) as stream:
        await anext(stream)
    assert closed.is_set()

    async def broken():
        raise ValueError("failed")
        yield

    with pytest.raises(ValueError, match="failed"):
        await collect(with_progress(broken()))

    async def cancelled():
        raise asyncio.CancelledError
        yield

    with pytest.raises(asyncio.CancelledError):
        await collect(with_progress(cancelled()))
