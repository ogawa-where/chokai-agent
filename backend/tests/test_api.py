"""routers 層（04編 §2.1 バリデーション・§2.2 SSE・§4.5-5 ヘッダ）。LLM もモデルも起動しない。"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator

import pytest
from fastapi.testclient import TestClient

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import chat as chat_router
from app.routers import health as health_router

# TestClient をコンテキストマネージャで使わない＝lifespan（インデックス構築）を走らせない
client = TestClient(create_app())


@pytest.fixture
def fake_turn(monkeypatch):
    """usecases 層を差し替え、routers 層だけを見る。"""
    events = [
        {"event": "tool_start", "data": {"id": "r1", "tool": "search_knowledge",
                                         "label": "鳥海の情報を探しています: 鳥海山の標高",
                                         "queries": ["鳥海山の標高"]}},
        {"event": "tool_end", "data": {"id": "r1", "tool": "search_knowledge", "hit_count": 5,
                                       "no_hit": False, "elapsed_ms": 240}},
        {"event": "token", "data": {"text": "新山は2,236m"}},
        {"event": "done", "data": {"finish_reason": "stop", "citations": [], "tool_calls": 1,
                                   "context_chars_used": 3200}},
    ]

    async def fake_stream(messages, **kwargs) -> AsyncIterator[dict]:
        for event in events:
            yield event

    monkeypatch.setattr(chat_router, "stream_chat_turn", fake_stream)
    return events


def parse_sse(body: str) -> list[tuple[str, dict]]:
    out = []
    for block in body.strip().split("\n\n"):
        lines = block.splitlines()
        name = lines[0].removeprefix("event: ")
        out.append((name, json.loads(lines[1].removeprefix("data: "))))
    return out


@pytest.fixture
def chat_client():
    """MemoryRepos を差し、登録して Cookie を持ったクライアント（/chat はログイン必須：設計書 field-experiment-design §4.3）。"""
    set_repos(MemoryRepos())
    c = TestClient(create_app())
    assert c.post("/auth/register", json={"display_name": "はるか"}).status_code == 201
    yield c
    set_repos(None)


# --- 正常系 ------------------------------------------------------------------


def test_chat_streams_sse_with_required_headers(fake_turn, chat_client):
    res = chat_client.post("/chat", json={"message": "鳥海山の標高は？"})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    assert res.headers["cache-control"] == "no-cache"
    assert res.headers["x-accel-buffering"] == "no"
    assert res.headers["connection"] == "keep-alive"
    assert int(res.headers["x-conversation-id"]) > 0

    events = parse_sse(res.text)
    # 計画13 G5: 最初に turn（このターンの user message の id。停止時の cancel に使う）
    assert [name for name, _ in events] == ["turn", "tool_start", "tool_end", "token", "done"]
    assert int(events[0][1]["user_message_id"]) > 0
    events = events[1:]  # 以降は従来の並び
    assert events[0][1]["queries"] == ["鳥海山の標高"]
    assert events[-1][1]["finish_reason"] == "stop"


def test_history_is_read_from_the_conversation(fake_turn, chat_client, monkeypatch):
    """履歴はクライアントが送らず、サーバが会話から読んで usecases へ渡す。"""
    captured = {}

    async def capture(messages, **kwargs):
        captured["roles"] = [m.role for m in messages]
        captured["contents"] = [m.content for m in messages]
        captured["plan_state"] = kwargs.get("plan_state")
        for event in fake_turn:
            yield event

    monkeypatch.setattr(chat_router, "stream_chat_turn", capture)
    first = chat_client.post("/chat", json={"message": "丸池様は？"})
    conv_id = int(first.headers["x-conversation-id"])
    chat_client.post("/chat", json={"conversation_id": conv_id, "message": "そこって冬でも行ける？"})
    assert captured["roles"] == ["user", "assistant", "user"]
    assert captured["contents"] == ["丸池様は？", "新山は2,236m", "そこって冬でも行ける？"]
    assert captured.get("plan_state") is None  # 嗜好も snapshot も無い


def test_chat_requires_login(fake_turn):
    set_repos(MemoryRepos())
    try:
        res = TestClient(create_app()).post("/chat", json={"message": "x"})
        assert res.status_code == 401
    finally:
        set_repos(None)


def test_chat_with_unknown_or_missing_cookie_never_reaches_llm(fake_turn, monkeypatch):
    """無い・有効でない cookie の /chat は 401 で、LLM の生成枠にも生成にも届かない（nginx は cookie の値ごとに数えるため）。"""
    called: list[str] = []

    def _boom(*a, **k):
        called.append("llm")
        raise AssertionError("LLM に届いた")

    monkeypatch.setattr(chat_router, "stream_chat_turn", _boom)
    monkeypatch.setattr(chat_router, "get_chat_limiter", _boom)
    set_repos(MemoryRepos())
    try:
        client = TestClient(create_app())
        assert client.post("/chat", json={"message": "x"}).status_code == 401
        for value in ("x", "a" * 43, "0" * 200):
            client.cookies.set("session", value)
            res = client.post("/chat", json={"message": "x"})
            assert res.status_code == 401
            assert res.json()["code"] == "unauthenticated"
        assert called == []
    finally:
        set_repos(None)


# --- バリデーション（04編 §2.1）---------------------------------------------


def test_old_messages_body_is_rejected(chat_client):
    """旧形 {messages, plan_state} は受け付けない（message が無い → 422）。"""
    res = chat_client.post("/chat", json={"messages": [{"role": "user", "content": "x"}]})
    assert res.status_code == 422


def test_empty_message_is_rejected(chat_client):
    assert chat_client.post("/chat", json={"message": ""}).status_code == 422


def test_too_many_chars(chat_client):
    res = chat_client.post("/chat", json={"message": "あ" * 2001})
    assert res.status_code == 413
    assert "2000" in res.json()["detail"]
    assert res.headers["X-Error-Code"] == "too_long"  # 画面は code で利用者の言語の文を選ぶ（最終レビュー I3）


def test_at_the_limit_is_accepted(fake_turn, chat_client):
    assert chat_client.post("/chat", json={"message": "あ" * 2000}).status_code == 200


# --- /health -----------------------------------------------------------------


def test_health_reports_index_and_llm(monkeypatch):
    async def fake_probe(base_url, model, timeout=3.0):
        return {"reachable": True, "model": model, "served_models": [model],
                "model_available": True}

    monkeypatch.setattr(health_router, "probe_vllm", fake_probe)
    monkeypatch.setattr(health_router.startup, "is_knowledge_store_ready", lambda: False)
    res = client.get("/health")
    assert res.status_code == 503  # インデックス未ロード
    assert res.json()["index"]["ready"] is False
    assert res.json()["llm"]["reachable"] is True


def test_health_is_503_when_vllm_is_down(monkeypatch):
    async def dead_probe(base_url, model, timeout=3.0):
        return {"reachable": False, "model": model, "served_models": [],
                "error": "ConnectError"}

    monkeypatch.setattr(health_router, "probe_vllm", dead_probe)
    monkeypatch.setattr(health_router.startup, "is_knowledge_store_ready", lambda: False)
    res = client.get("/health")
    assert res.status_code == 503
    assert res.json()["status"] == "degraded"


def test_health_includes_data_freshness(monkeypatch):
    """data: 有効期限・年の期間が切れた／60日以内に切れる体験の ID。死活（status）には影響しない。"""
    from datetime import date

    from app.catalog import activity_store

    async def fake_probe(base_url, model, timeout=3.0):
        return {"reachable": True, "model": model, "served_models": [model], "model_available": True}

    monkeypatch.setattr(health_router, "probe_vllm", fake_probe)
    monkeypatch.setattr(health_router.startup, "is_knowledge_store_ready", lambda: False)
    real = activity_store.get_data_freshness
    monkeypatch.setattr(health_router.startup, "data_freshness", lambda: real(today=date(2026, 10, 12)))
    data = client.get("/health").json()["data"]
    assert data["checked_at"] == "2026-10-12"
    assert "ACT-0904" in data["expiring_soon"]
    assert "ACT-0307" in data["expired"]
    assert not set(data["expired"]) & set(data["expiring_soon"])
    assert set(data) == {"expiring_soon", "expired", "checked_at"}


def test_health_data_freshness_failure_does_not_break_health(monkeypatch):
    async def fake_probe(base_url, model, timeout=3.0):
        return {"reachable": True, "model": model, "served_models": [model], "model_available": True}

    def boom():
        raise RuntimeError("x")

    monkeypatch.setattr(health_router, "probe_vllm", fake_probe)
    monkeypatch.setattr(health_router.startup, "is_knowledge_store_ready", lambda: False)
    monkeypatch.setattr(health_router.startup, "data_freshness", boom)
    res = client.get("/health")
    assert res.json()["data"] == {"error": "RuntimeError"}


def test_cors_allows_the_frontend_origin():
    res = client.options("/chat", headers={
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "POST",
    })
    assert res.headers["access-control-allow-origin"] == "http://localhost:5173"
