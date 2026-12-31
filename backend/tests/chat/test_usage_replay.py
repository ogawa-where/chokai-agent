"""使用量の再生の道具（eval/usage_replay.py）の集計・整形・差分の取り方。LLM も実サーバーも使わない。"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import httpx
import pytest
from eval import usage_replay as replay
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from app.core.settings import Settings
from app.usecases.backends import llm_pool, llm_usage

METRICS = """# HELP vllm:prefix_cache_queries_total Prefix cache queries
# TYPE vllm:prefix_cache_queries_total counter
vllm:prefix_cache_queries_total{engine="0",model_name="m"} 1200.0
vllm:prefix_cache_hits_total{engine="0",model_name="m"} 784.0
vllm:external_prefix_cache_hits_total{engine="0"} 5.0
vllm:num_requests_running{engine="0"} 1.0
"""


def call(**kw):
    base = dict(
        purpose="agent", tools=["search_knowledge"], prompt_tokens=1000, completion_tokens=10, cached_tokens=500
    )
    return {**base, "ttft_ms": 200, "total_ms": 900, "host": "mafu", "case": "C1", "turn": 1, **kw}


def test_parse_prefix_metrics_sums_only_prefix_counters():
    assert replay.parse_prefix_metrics(METRICS) == {"queries": 1200.0, "hits": 784.0}
    assert replay.parse_prefix_metrics("vllm:num_requests_running 1\n") is None


def test_metrics_url_drops_v1():
    assert replay.metrics_url("http://h:8000/v1/") == "http://h:8000/metrics"


def test_aggregate_hit_rate_uses_only_calls_that_report_cached_tokens():
    total = replay.aggregate(
        [call(), call(cached_tokens=None, ttft_ms=400), call(prompt_tokens=3000, cached_tokens=1500, ttft_ms=600)]
    )
    assert total["calls"] == 3 and total["calls_with_cached_tokens"] == 2
    assert total["hit_rate_usage"] == pytest.approx(0.5)
    assert total["ttft_ms_median"] == 400 and total["hit_rate_metrics"] is None


def test_aggregate_hit_rate_from_metrics_deltas():
    total = replay.aggregate([call(metrics_queries=1000, metrics_hits=784), call(metrics_queries=1000, metrics_hits=0)])
    assert total["hit_rate_metrics"] == pytest.approx(0.392)


def test_markdown_and_hosts_do_not_contain_texts():
    calls = [call(), call(turn=2, host="qilin"), call(case="C2", purpose="intent", tools=[], cached_tokens=None)]
    result = replay.build_result("r", ["C1", "C2"], calls, metrics_reachable=False)
    assert result["hosts"] == {"C1": [["mafu"], ["qilin"]], "C2": [["mafu"]]}
    text = replay.to_markdown(result)
    assert "台が変わった" in text and "同じ台" in text and "届かない" in text
    assert "|intent|(なし)|" in text
    json.dumps(result, ensure_ascii=False)


@pytest.mark.asyncio
async def test_probe_adds_case_turn_and_metrics_delta(monkeypatch):
    readings = iter([{"queries": 10.0, "hits": 0.0}, {"queries": 1010.0, "hits": 784.0}])
    monkeypatch.setattr(replay, "read_prefix_metrics", lambda url, timeout=2.0: next(readings))
    monkeypatch.setattr(llm_usage, "handler", llm_usage.handler)
    ref = {"case": "C9", "turn": 3}
    rows = replay.install_probe(ref)

    def reply(request):
        body = {
            "id": "1",
            "object": "chat.completion",
            "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "はい"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 2, "total_tokens": 1002},
        }
        return httpx.Response(200, json=body)

    client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
    model = ChatOpenAI(
        api_key="EMPTY",
        base_url="http://vllm.test/v1",
        model="m",
        http_async_client=client,
        streaming=False,
        **llm_usage.usage_kwargs(Settings(), "agent"),
    )
    with llm_pool.pick_llm_endpoint(Settings(vllm_base_url="http://vllm.test/v1"), "c"):
        await model.ainvoke([HumanMessage(content="x")])
    (row,) = rows
    assert (row["case"], row["turn"]) == ("C9", 3)
    assert (row["metrics_queries"], row["metrics_hits"]) == (1000.0, 784.0)
