"""FIFO、待機通知、期限、切断、プールに合わせた枠"""

import asyncio

import pytest

from app.core.settings import Settings
from app.usecases.backends.chat_limit import ChatBusy, ChatCapacity, ChatLimiter, chat_capacity


@pytest.mark.asyncio
async def test_fifo_and_cancelled_waiter():
    limiter = ChatLimiter(1)
    first = await limiter.acquire(1)
    entered = []
    release = asyncio.Event()

    async def run(user):
        lease = await limiter.acquire(user)
        entered.append(user)
        try:
            await release.wait()
        finally:
            lease.release()

    tasks = []
    for user in (2, 3, 4):
        tasks.append(asyncio.create_task(run(user)))
        await asyncio.sleep(0)
    assert len(limiter.waiters) == 3
    with pytest.raises(ChatBusy):
        await limiter.acquire(2)
    tasks[1].cancel()
    with pytest.raises(asyncio.CancelledError):
        await tasks[1]
    assert 3 not in limiter.users
    first.release()
    await asyncio.sleep(0.01)
    assert entered == [2]
    release.set()
    await asyncio.gather(tasks[0], tasks[2])
    assert entered == [2, 4]
    assert not limiter.users and limiter.running == 0


@pytest.mark.asyncio
async def test_timeout_default_and_cleanup():
    assert ChatLimiter(1).timeout == 180
    limiter = ChatLimiter(1, timeout=0.01)
    first = await limiter.acquire(1)
    with pytest.raises(ChatCapacity):
        await limiter.acquire(2)
    assert limiter.users == {1} and not limiter.waiters
    first.release()


@pytest.mark.asyncio
async def test_queue_events_update_and_close(monkeypatch):
    from app.routers import chat

    limiter = ChatLimiter(1)
    first = await limiter.acquire(1)
    second = limiter.reserve(2)
    third = limiter.reserve(3)
    stream = chat._queued_stream(third, None, None, None, None)
    assert '"position": 2' in await anext(stream)
    second.release()
    assert '"position": 1' in await anext(stream)
    await stream.aclose()
    assert limiter.users == {1} and not limiter.waiters
    first.release()


def test_pool_capacity(monkeypatch):
    from app.usecases.backends import llm_profile
    from app.usecases.backends.llm_pool import pool

    monkeypatch.setattr(llm_profile.state, "active", "detailed", raising=False)
    monkeypatch.setattr(
        "app.usecases.backends.llm_pool.active_profile", lambda s: ("detailed", s.vllm_base_url, s.vllm_model)
    )
    monkeypatch.setattr(pool, "healthy", {})
    settings = Settings(
        chat_max_concurrent=None, vllm_base_url="http://mafu/v1", vllm_extra_base_urls="http://qilin/v1"
    )
    assert chat_capacity(settings) == 8
    pool.healthy["http://qilin/v1"] = False
    assert chat_capacity(settings) == 4
    pool.healthy.clear()
    monkeypatch.setattr(
        "app.usecases.backends.llm_pool.active_profile", lambda s: ("fast", s.vllm_fast_base_url, s.vllm_fast_model)
    )
    assert chat_capacity(settings) == 4
    assert chat_capacity(settings.model_copy(update={"chat_max_concurrent": 6})) == 6


@pytest.mark.asyncio
async def test_plan_admits_only_at_llm_boundary(monkeypatch):
    from types import SimpleNamespace

    from app.routers import plan
    from app.schemas.plan import PlanRequest
    from app.usecases.backends.chat_limit import llm_slot

    limiter = ChatLimiter(1)
    first = await limiter.acquire(1)
    monkeypatch.setattr(plan, "configured_limiter", lambda s: limiter)
    user = SimpleNamespace(id=2)
    request = SimpleNamespace(headers={})  # Accept が無い要求（JSON の応答）
    payload = PlanRequest(conversation_id=1, action={"kind": "recompute"})

    async def without_llm(*args):
        return "ok"

    monkeypatch.setattr(plan, "_post_plan", without_llm)
    assert await plan.post_plan(payload, None, user, request) == "ok"

    async def with_llm(*args):
        async with llm_slot():
            return "llm"

    monkeypatch.setattr(plan, "_post_plan", with_llm)
    task = asyncio.create_task(plan.post_plan(payload, None, user, request))
    await asyncio.sleep(0.01)
    assert not task.done() and len(limiter.waiters) == 1
    first.release()
    assert await task == "llm"
    assert not limiter.users


@pytest.mark.asyncio
async def test_plan_sse_queue_and_disconnect(monkeypatch):
    from types import SimpleNamespace

    from app.routers import plan
    from app.usecases.backends.chat_limit import llm_slot

    limiter = ChatLimiter(1)
    first = await limiter.acquire(1)
    monkeypatch.setattr(plan, "configured_limiter", lambda s: limiter)

    async def operation(*args):
        async with llm_slot():
            return SimpleNamespace(model_dump=lambda **kw: {"plan": {}})

    monkeypatch.setattr(plan, "_post_plan", operation)
    stream = plan._plan_stream(None, None, SimpleNamespace(id=2))
    assert '"position": 1' in await anext(stream)
    await stream.aclose()
    assert limiter.users == {1} and not limiter.waiters
    stream = plan._plan_stream(None, None, SimpleNamespace(id=2))
    assert "event: queue" in await anext(stream)
    first.release()
    frames = [frame async for frame in stream]
    assert '"position": null' in frames[0]
    assert "event: result" in frames[1]
    assert not limiter.users


@pytest.mark.asyncio
async def test_chat_queue_handoff(monkeypatch):
    from types import SimpleNamespace

    from app.routers import chat

    limiter = ChatLimiter(1)
    first = await limiter.acquire(1)
    waiting = limiter.reserve(2)
    called = []

    async def generate(*args, **kwargs):
        called.append(True)
        yield "generated"

    monkeypatch.setattr(chat, "_sse_stream", generate)
    stream = chat._queued_stream(waiting, None, None, None, SimpleNamespace(ask_only=False, message="q"))
    assert "event: queue" in await anext(stream)
    assert not called
    first.release()
    assert '"position": null' in await anext(stream)
    assert await anext(stream) == "generated"
    await stream.aclose()
    assert not limiter.users


@pytest.mark.asyncio
async def test_queue_positions_follow_the_line_and_stop_when_admitted():
    """/chat と /plan が共有する待ち方：位置が変わるたびに返し、枠が取れたら終わる（枠は解放しない）。"""
    limiter = ChatLimiter(1)
    first = await limiter.acquire(1)
    second = limiter.reserve(2)
    third = limiter.reserve(3)
    positions = []

    async def watch():
        async for position in third.queue_positions():
            positions.append(position)

    task = asyncio.create_task(watch())
    await asyncio.sleep(0)
    assert positions == [2]
    second.release()
    await asyncio.sleep(0)
    assert positions == [2, 1]
    first.release()
    await task
    assert positions == [2, 1] and third.active and not third.released
    third.release()


@pytest.mark.asyncio
async def test_queue_positions_raise_capacity_after_the_deadline():
    limiter = ChatLimiter(1, timeout=0.01)
    first = await limiter.acquire(1)
    lease = limiter.reserve(2)
    with pytest.raises(ChatCapacity):
        async for _ in lease.queue_positions():
            pass
    lease.release()
    first.release()
    assert not limiter.users
