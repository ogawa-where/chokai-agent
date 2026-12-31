"""/health の vLLM 確認は、数秒だけ使い回し、同時に来た確認は 1 本にまとめる（呼ぶたびに最大 3 秒かけない）。"""

from __future__ import annotations

import asyncio

import pytest

from app.routers import health as health_router

pytestmark = pytest.mark.asyncio


class Probe:
    def __init__(self, reachable: bool = True, delay: float = 0.0) -> None:
        self.calls = 0
        self.reachable = reachable
        self.delay = delay

    async def __call__(self, base_url, model, timeout=3.0):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        return {"reachable": self.reachable, "model": model, "served_models": []}


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(health_router, "_monotonic", lambda: now[0])
    return now


async def test_second_call_within_the_window_reuses_the_result(monkeypatch, clock):
    probe = Probe()
    monkeypatch.setattr(health_router, "probe_vllm", probe)
    a = await health_router.probe_cached("http://llm/v1", "m")
    clock[0] += health_router.PROBE_TTL_SECONDS - 0.1
    b = await health_router.probe_cached("http://llm/v1", "m")
    assert probe.calls == 1
    assert a == b


async def test_call_after_the_window_probes_again(monkeypatch, clock):
    probe = Probe()
    monkeypatch.setattr(health_router, "probe_vllm", probe)
    await health_router.probe_cached("http://llm/v1", "m")
    clock[0] += health_router.PROBE_TTL_SECONDS + 0.1
    await health_router.probe_cached("http://llm/v1", "m")
    assert probe.calls == 2


async def test_another_endpoint_or_model_is_not_shared(monkeypatch, clock):
    probe = Probe()
    monkeypatch.setattr(health_router, "probe_vllm", probe)
    await health_router.probe_cached("http://llm/v1", "m")
    await health_router.probe_cached("http://other/v1", "m")
    await health_router.probe_cached("http://llm/v1", "m2")
    assert probe.calls == 3


async def test_concurrent_calls_share_one_probe(monkeypatch, clock):
    probe = Probe(delay=0.05)
    monkeypatch.setattr(health_router, "probe_vllm", probe)
    results = await asyncio.gather(*(health_router.probe_cached("http://llm/v1", "m") for _ in range(8)))
    assert probe.calls == 1
    assert all(r == results[0] for r in results)


async def test_an_unreachable_result_is_also_reused_but_recovers_after_the_window(monkeypatch, clock):
    probe = Probe(reachable=False)
    monkeypatch.setattr(health_router, "probe_vllm", probe)
    assert (await health_router.probe_cached("http://llm/v1", "m"))["reachable"] is False
    probe.reachable = True
    assert (await health_router.probe_cached("http://llm/v1", "m"))["reachable"] is False
    clock[0] += health_router.PROBE_TTL_SECONDS + 0.1
    assert (await health_router.probe_cached("http://llm/v1", "m"))["reachable"] is True
    assert probe.calls == 2


async def test_a_cancelled_waiter_does_not_break_the_others(monkeypatch, clock):
    probe = Probe(delay=0.05)
    monkeypatch.setattr(health_router, "probe_vllm", probe)
    first = asyncio.create_task(health_router.probe_cached("http://llm/v1", "m"))
    second = asyncio.create_task(health_router.probe_cached("http://llm/v1", "m"))
    await asyncio.sleep(0.01)
    first.cancel()
    assert (await second)["reachable"] is True
    assert probe.calls == 1
