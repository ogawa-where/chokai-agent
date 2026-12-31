"""Public model endpoint authenticates members and exposes only presentation data."""

from datetime import UTC, datetime, timezone

import httpx
import pytest

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.usecases.accounts import accounts
from app.usecases.backends import llm_profile


@pytest.mark.asyncio
async def test_public_model(monkeypatch):
    repos = MemoryRepos()
    set_repos(repos)
    state = llm_profile.ProfileState()
    state.last_error = "private host and repository"
    monkeypatch.setattr(llm_profile, "state", state)
    try:
        _, token = await accounts.register(repos, "reader", "ja", datetime.now(UTC))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://test") as client:
            assert (await client.get("/model")).status_code == 401
            client.cookies.set("session", token)
            assert (await client.get("/admin/model")).status_code == 403
            response = await client.get("/model")
            assert response.status_code == 200
            body = response.json()
            assert set(body) == {"active", "switching", "models"}
            assert body["active"] == "detailed" and body["switching"] is False
            assert [m["id"] for m in body["models"]] == ["detailed", "fast"]
            assert [m["display_name"] for m in body["models"]] == ["Qwen3.8 27B", "Qwen3.5 9B"]
            for model in body["models"]:
                assert set(model) == {"id", "display_name", "label_ja", "label_en", "description_ja", "description_en"}
            state.switching, state.active = True, "fast"
            body = (await client.get("/model")).json()
            assert body["switching"] is True and body["active"] == "fast"
    finally:
        set_repos(None)


@pytest.mark.asyncio
async def test_configured_display_names_are_shared_with_admin(monkeypatch):
    from app.core.settings import Settings
    from app.routers import model as model_router

    settings = Settings(
        vllm_model="example/custom-model",
        model_display_names={"example/custom-model": "Custom model", "cyankiwi/Qwen3.5-9B-AWQ-4bit": "Quick model"},
        model_switcher_url="",
    )
    monkeypatch.setattr(model_router, "get_settings", lambda: settings)
    public = await model_router.model(user=None)
    admin = await llm_profile.ProfileState().status(settings)
    assert [m["display_name"] for m in public["models"]] == ["Custom model", "Quick model"]
    assert [m["display_name"] for m in admin["profiles"]] == ["Custom model", "Quick model"]
