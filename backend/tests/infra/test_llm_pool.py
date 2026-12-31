import asyncio
import logging

import httpx
import pytest
from langchain_openai import ChatOpenAI
from openai import APIConnectionError

from app.core.settings import Settings
from app.usecases.backends import llm_pool as m
from app.usecases.backends import llm_profile


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    monkeypatch.setattr(m, "pool", m.EndpointPool())
    monkeypatch.setattr(llm_profile.state, "active", "detailed")


def settings(extra="http://qilin:8000/v1"):
    return Settings(vllm_base_url="http://vllm:8000/v1", vllm_extra_base_urls=extra)


def test_default():
    s = settings("")
    with m.pick_llm_endpoint(s) as turn:
        assert turn.url == s.vllm_base_url
    assert m.pool.running[turn.url] == 0


def test_load_and_same_turn():
    s = settings()
    with m.pick_llm_endpoint(s) as first:
        assert first.url == s.vllm_base_url
        # 別の同時ターン（ContextVar を継承しない要求）
        token = m.current.set(None)
        try:
            with m.pick_llm_endpoint(s) as second:
                assert second.url == "http://qilin:8000/v1"
        finally:
            m.current.reset(token)
        with m.pick_llm_endpoint(s) as nested:
            assert nested is first
    assert all(n == 0 for n in m.pool.running.values())


def test_unhealthy_and_fast(monkeypatch):
    s = settings()
    m.pool.healthy[s.vllm_base_url] = False
    assert m.pool.pick(s) == "http://qilin:8000/v1"
    monkeypatch.setattr(llm_profile.state, "active", "fast")
    assert m.pool.pick(s) == s.vllm_fast_base_url


@pytest.mark.asyncio
async def test_first_retry_and_pin(monkeypatch):
    urls = []

    async def generate(self, *args, **kwargs):
        urls.append(str(self.root_async_client.base_url).rstrip("/"))
        if len(urls) == 1:
            raise APIConnectionError(request=httpx.Request("POST", "http://vllm"))
        return "ok"

    monkeypatch.setattr(ChatOpenAI, "_agenerate", generate)
    model = m.PooledChatOpenAI(api_key="EMPTY", streaming=False)
    with m.pick_llm_endpoint(settings()):
        assert await model._agenerate([]) == "ok"
        assert await model._agenerate([]) == "ok"
    assert urls == ["http://vllm:8000/v1", "http://qilin:8000/v1", "http://qilin:8000/v1"]
    assert all(n == 0 for n in m.pool.running.values())


@pytest.mark.asyncio
async def test_second_call_never_retries(monkeypatch):
    calls = []

    async def generate(self, *args, **kwargs):
        calls.append(1)
        if len(calls) > 1:
            raise APIConnectionError(request=httpx.Request("POST", "http://vllm"))
        return "ok"

    monkeypatch.setattr(ChatOpenAI, "_agenerate", generate)
    model = m.PooledChatOpenAI(api_key="EMPTY", streaming=False)
    with m.pick_llm_endpoint(settings()):
        await model._agenerate([])
        with pytest.raises(APIConnectionError):
            await model._agenerate([])
    assert len(calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("emit", [True, False, "empty"])
async def test_stream_retry_only_before_output(monkeypatch, emit):
    calls = []

    async def stream(self, *args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            if emit:
                yield "" if emit == "empty" else "token"
            raise APIConnectionError(request=httpx.Request("POST", "http://vllm"))
        yield "ok"

    monkeypatch.setattr(ChatOpenAI, "_astream", stream)
    model = m.PooledChatOpenAI(api_key="EMPTY", streaming=True)
    with m.pick_llm_endpoint(settings()):
        if emit is True:
            with pytest.raises(APIConnectionError):
                _ = [c async for c in model._astream([])]
        else:
            assert [c async for c in model._astream([])] == (["", "ok"] if emit == "empty" else ["ok"])
    assert len(calls) == (1 if emit is True else 2)


@pytest.mark.asyncio
async def test_probe(monkeypatch):
    class Client:
        def __init__(self, **kwargs):
            assert kwargs["timeout"] == 3

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, url, **kwargs):
            return httpx.Response(503 if "qilin" in url else 200, request=httpx.Request("GET", url))

    monkeypatch.setattr(m.httpx, "AsyncClient", Client)
    await m.pool.probe(settings())
    assert m.pool.healthy["http://qilin:8000/v1"] is False
    assert m.pool.healthy["http://vllm:8000/v1"] is True


@pytest.mark.asyncio
async def test_probe_logs_only_health_transitions(monkeypatch, caplog):
    failing = True

    async def fake_get_models(url, timeout, headers=None):
        if failing and "qilin" in url:
            raise httpx.ConnectError("secret-body sk-secret-key")

    monkeypatch.setattr(m, "_get_models", fake_get_models)
    s = settings().model_copy(update={"vllm_api_key": "sk-secret-key"})
    caplog.set_level(logging.DEBUG, logger=m.logger.name)

    def records(level):
        return [r for r in caplog.records if r.name == m.logger.name and r.levelno == level]

    await m.pool.probe(s)
    warnings = records(logging.WARNING)
    assert len(warnings) == 1
    assert "http://qilin:8000/v1" in warnings[0].getMessage()
    assert "ConnectError" in warnings[0].getMessage()

    await m.pool.probe(s)
    assert len(records(logging.WARNING)) == 1
    assert records(logging.DEBUG)

    failing = False
    await m.pool.probe(s)
    infos = records(logging.INFO)
    assert len(infos) == 1
    assert "http://qilin:8000/v1" in infos[0].getMessage()
    assert m.pool.healthy["http://qilin:8000/v1"] is True

    assert "sk-secret-key" not in caplog.text
    assert "secret-body" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [500, 503, 400, 401, 429])
async def test_http_failure_policy(monkeypatch, status):
    from openai import APIStatusError

    calls = []

    async def generate(self, *args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            response = httpx.Response(status, request=httpx.Request("POST", "http://vllm"))
            raise APIStatusError("failure", response=response, body=None)
        return "ok"

    monkeypatch.setattr(ChatOpenAI, "_agenerate", generate)
    model = m.PooledChatOpenAI(api_key="EMPTY")
    with m.pick_llm_endpoint(settings()):
        if status >= 500:
            assert await model._agenerate([]) == "ok"
        else:
            with pytest.raises(APIStatusError):
                await model._agenerate([])
    assert len(calls) == (2 if status >= 500 else 1)


@pytest.mark.asyncio
async def test_cancel_releases_turn():
    entered = asyncio.Event()

    @m.endpoint_turn()
    async def run(*, settings):
        entered.set()
        await asyncio.Future()

    task = asyncio.create_task(run(settings=settings()))
    await entered.wait()
    assert sum(m.pool.running.values()) == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert sum(m.pool.running.values()) == 0


@pytest.mark.asyncio
async def test_langchain_bound_model_uses_selected_client(monkeypatch):
    from openai import AsyncOpenAI

    from app.usecases.backends.llm_pool import build_writer_llm
    from app.usecases.chat_turn import build_llm

    hosts = []

    def respond(request):
        hosts.append(request.url.host)
        if len(hosts) == 1:
            return httpx.Response(503, json={"error": {"message": "unavailable"}})
        return httpx.Response(
            200,
            json={
                "id": "test",
                "object": "chat.completion",
                "created": 1,
                "model": "test",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
            },
        )

    def client(**kwargs):
        return AsyncOpenAI(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)))

    monkeypatch.setattr(m, "AsyncOpenAI", client)
    s = settings()
    with m.pick_llm_endpoint(s):
        model = build_llm(s).model_copy(update={"streaming": False})
        bound = model.bind_tools(
            [{"type": "function", "function": {"name": "search", "parameters": {"type": "object", "properties": {}}}}]
        )
        assert (await bound.ainvoke("hello")).content == "ok"
        assert (await build_writer_llm(s).ainvoke("hello")).content == "ok"
    assert hosts == ["vllm", "qilin", "qilin"]


def many_ids(n=2000):
    return [f"00000000-0000-4000-8000-{i:012d}" for i in range(n)]


def test_affinity_is_stable_and_balanced():
    s = settings()
    picks = [m.pool.pick(s, conversation_id=c) for c in many_ids()]
    assert picks == [m.pool.pick(s, conversation_id=c) for c in many_ids()]
    share = picks.count(s.vllm_base_url) / len(picks)
    assert 0.45 < share < 0.55


def test_affinity_stable_across_new_pool():
    s = settings()
    first = [m.pool.pick(s, conversation_id=c) for c in many_ids(200)]
    m.pool = m.EndpointPool()
    assert first == [m.pool.pick(s, conversation_id=c) for c in many_ids(200)]


def test_affinity_unhealthy_and_spill(caplog):
    s = settings()
    cid = next(c for c in many_ids() if m.pool.pick(s, conversation_id=c) == s.vllm_base_url)
    m.pool.healthy[s.vllm_base_url] = False
    assert m.pool.pick(s, conversation_id=cid) == "http://qilin:8000/v1"
    m.pool.healthy.clear()
    m.pool.running[s.vllm_base_url] = 1
    assert m.pool.pick(s, conversation_id=cid) == s.vllm_base_url
    m.pool.running[s.vllm_base_url] = 2
    with caplog.at_level(logging.INFO):
        assert m.pool.pick(s, conversation_id=cid) == "http://qilin:8000/v1"
    assert "寄せを外す" in caplog.text


def test_affinity_off_single_and_no_id():
    s = settings()
    cid = next(c for c in many_ids() if m.pool.pick(s, conversation_id=c) == "http://qilin:8000/v1")
    off = Settings(
        vllm_base_url=s.vllm_base_url, vllm_extra_base_urls=s.vllm_extra_base_urls, vllm_affinity_enabled=False
    )
    assert m.pool.pick(off, conversation_id=cid) == off.vllm_base_url
    assert m.pool.pick(s) == s.vllm_base_url
    assert m.pool.pick(settings(""), conversation_id=cid) == s.vllm_base_url
