"""LLM の呼び出しごとの使用量の記録（トークン・キャッシュ命中・最初の応答までの時間）。実サーバーは使わない。"""

from __future__ import annotations

import json

import httpx
import pytest
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from app.core.settings import Settings
from app.usecases.backends import llm_pool, llm_usage
from app.usecases.records.turn_record import TurnRecord


@tool
def search_knowledge(query: str) -> str:
    """検索する。"""
    return query


def sse(cached) -> bytes:
    details = {} if cached is None else {"prompt_tokens_details": {"cached_tokens": cached}}
    chunks = [
        {"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}}]},
        {"choices": [{"index": 0, "delta": {"content": "こんにちは"}}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": {"prompt_tokens": 900, "completion_tokens": 7, "total_tokens": 907, **details}},
    ]
    return b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks) + b"data: [DONE]\n\n"


def model(handler, *, streaming, settings=None, purpose="agent"):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    extra = llm_usage.usage_kwargs(settings or Settings(), purpose)
    return ChatOpenAI(
        api_key="EMPTY",
        base_url="http://vllm.test:8000/v1",
        model="m",
        http_async_client=client,
        streaming=streaming,
        **extra,
    )


@pytest.mark.asyncio
async def test_stream_records_usage_cached_ttft_and_host():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, content=sse(784), headers={"content-type": "text/event-stream"})

    settings = Settings(vllm_base_url="http://vllm.test:8000/v1")
    with llm_pool.pick_llm_endpoint(settings, "c1") as turn:
        llm = model(handler, streaming=True).bind_tools([search_knowledge])
        reply = await llm.ainvoke([HumanMessage(content="質問")])
    assert reply.content == "こんにちは"
    assert bodies[0]["stream_options"] == {"include_usage": True}
    (call,) = turn.llm_calls
    assert call["purpose"] == "agent" and call["tools"] == ["search_knowledge"]
    assert (call["prompt_tokens"], call["completion_tokens"], call["cached_tokens"]) == (900, 7, 784)
    assert call["host"] == "vllm.test"
    assert isinstance(call["ttft_ms"], int) and call["total_ms"] >= call["ttft_ms"]
    assert "質問" not in json.dumps(call, ensure_ascii=False)


@pytest.mark.asyncio
async def test_cached_tokens_is_none_when_server_does_not_report_it():
    def handler(request):
        return httpx.Response(200, content=sse(None), headers={"content-type": "text/event-stream"})

    with llm_pool.pick_llm_endpoint(Settings(), "c1") as turn:
        await model(handler, streaming=True).ainvoke([HumanMessage(content="x")])
    assert turn.llm_calls[0]["cached_tokens"] is None and turn.llm_calls[0]["prompt_tokens"] == 900


@pytest.mark.asyncio
async def test_non_stream_has_no_ttft():
    def handler(request):
        body = {
            "id": "1",
            "object": "chat.completion",
            "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "はい"}, "finish_reason": "stop"}],
            "usage": {
                "prompt_tokens": 50,
                "completion_tokens": 2,
                "total_tokens": 52,
                "prompt_tokens_details": {"cached_tokens": 0},
            },
        }
        return httpx.Response(200, json=body)

    with llm_pool.pick_llm_endpoint(Settings(), None) as turn:
        await model(handler, streaming=False, purpose="rewrite").ainvoke([HumanMessage(content="x")])
    (call,) = turn.llm_calls
    assert call["purpose"] == "rewrite" and call["tools"] == [] and call["ttft_ms"] is None
    assert (call["prompt_tokens"], call["cached_tokens"]) == (50, 0)


@pytest.mark.asyncio
async def test_error_is_recorded_without_breaking_the_call():
    def handler(request):
        return httpx.Response(400, json={"error": {"message": "too long"}})

    with llm_pool.pick_llm_endpoint(Settings(), None) as turn:
        with pytest.raises(Exception):  # noqa: B017 - SDK の例外の型は問わない
            await model(handler, streaming=False).ainvoke([HumanMessage(content="x")])
    assert turn.llm_calls[0]["error"] and turn.llm_calls[0]["prompt_tokens"] is None


@pytest.mark.asyncio
async def test_call_outside_a_turn_is_harmless():
    def handler(request):
        return httpx.Response(200, content=sse(0), headers={"content-type": "text/event-stream"})

    reply = await model(handler, streaming=True).ainvoke([HumanMessage(content="x")])
    assert reply.content == "こんにちは" and llm_usage.turn_llm_calls() == []


def test_disabled_setting_adds_nothing():
    assert llm_usage.usage_kwargs(Settings(llm_usage_log_enabled=False), "agent") == {}
    assert llm_usage.usage_kwargs(Settings(), "agent")["stream_usage"] is True


def test_build_endpoint_model_tags_purpose():
    built = llm_pool.build_endpoint_model(Settings(), purpose="intent")
    assert built.tags == ["llm_purpose:intent"] and built.stream_usage is True
    off = llm_pool.build_endpoint_model(Settings(llm_usage_log_enabled=False), purpose="intent")
    assert not off.tags and not off.callbacks


def test_turn_record_meta_carries_llm_calls_only_when_present():
    calls = [{"purpose": "agent", "tools": [], "prompt_tokens": 1}]
    assert TurnRecord().meta({}, calls)["llm_calls"] == calls
    assert "llm_calls" not in TurnRecord().meta({})
