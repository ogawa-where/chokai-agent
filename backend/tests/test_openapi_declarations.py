"""OpenAPI の宣言（operationId・summary・タグ・応答モデル）と、応答モデルを足したルートの JSON の形を固定する。"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import health as health_router
from app.usecases import accounts, llm_profile


def _operations(spec: dict):
    for path, item in spec["paths"].items():
        for method, op in item.items():
            yield method.upper(), path, op


def test_every_operation_has_a_readable_unique_id_a_summary_and_a_tag():
    ops = list(_operations(create_app().openapi()))
    ids = [op["operationId"] for _, _, op in ops]
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"[a-z]+(_[a-z]+)*", i) for i in ids), ids
    for method, path, op in ops:
        assert op.get("summary", "").strip(), (method, path)
        assert op.get("tags"), (method, path)


def test_alias_route_is_hidden_from_the_docs():
    assert (
        "/saved-plans/{saved_id}" not in create_app().openapi()["paths"]
    )  # ルート自体は残る（test_error_openapi.py が応答を見る）


def test_json_routes_declare_a_response_model():
    spec = create_app().openapi()
    no_body = {("GET", "/areas/boundaries"), ("POST", "/chat")}  # GeoJSON の直返し・SSE
    for method, path, op in _operations(spec):
        ok = {c: r for c, r in op["responses"].items() if c.startswith("2")}
        if (method, path) in no_body or all(c == "204" for c in ok):
            continue
        assert any(r.get("content", {}).get("application/json", {}).get("schema") for r in ok.values()), (method, path)


@pytest.fixture
def env(monkeypatch):
    settings = Settings(admin_names="boss", admin_passphrase="pw", model_switcher_url="")
    monkeypatch.setattr(accounts, "get_settings", lambda: settings)
    monkeypatch.setattr("app.routers.admin.get_settings", lambda: settings)
    monkeypatch.setattr(accounts, "attempts", accounts.LoginAttempts())
    monkeypatch.setattr(llm_profile, "state", llm_profile.ProfileState())
    repos = MemoryRepos()
    set_repos(repos)
    yield TestClient(create_app()), repos
    set_repos(None)


def test_admin_times_keep_their_offset_form(env):
    import asyncio

    client, repos = env
    _, token = asyncio.run(accounts.register(repos, "boss", "ja", datetime.now(UTC), "pw"))
    client.cookies.set("session", token)
    user = client.get("/admin/users").json()["users"][0]
    assert list(user) == [
        "id",
        "login_id",
        "display_name",
        "role",
        "created_at",
        "last_active_at",
        "conversation_count",
    ]
    assert user["created_at"].endswith("+00:00")  # 「Z」でなく isoformat のまま


def test_health_503_has_the_same_keys_and_only_the_keys_present(env, monkeypatch):
    client, _ = env

    async def dead(base_url, model, timeout=3.0):
        return {"reachable": False, "model": model, "served_models": [], "error": "ConnectError"}

    monkeypatch.setattr(health_router, "probe_vllm", dead)
    monkeypatch.setattr(health_router.startup, "is_knowledge_store_ready", lambda: False)
    health_router.reset_probe_cache()
    res = client.get("/health")
    body = res.json()
    assert res.status_code == 503 and list(body) == ["status", "index", "llm", "data"]
    assert body["index"] == {"ready": False}
    assert list(body["llm"]) == ["reachable", "model", "served_models", "error"]


def test_route_places_returns_candidates_or_out_of_area(env):
    client, _ = env
    assert client.post("/auth/register", json={"display_name": "x"}).status_code == 201
    assert client.get("/route/places", params={"q": "東京"}).json() == {"out_of_area": "東京"}
    rows = client.get("/route/places", params={"q": "象潟", "limit": 2}).json()
    assert rows and list(rows[0]) == ["id", "label", "kind", "lat", "lon", "category", "municipality", "name_en"]
