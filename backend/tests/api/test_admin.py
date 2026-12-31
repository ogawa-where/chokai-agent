"""管理 API の HTTP テスト。実行は統括側で行う。"""

import asyncio
from datetime import UTC, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.core.startup import get_repos, set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.usecases.accounts import accounts
from app.usecases.backends import llm_profile
from tests.support.admin_unit_support import FakeSwitcher


@pytest.fixture
def setup(monkeypatch):
    settings = Settings(admin_names="haruka,other", admin_passphrase="秘密", model_switcher_url="http://fake")
    monkeypatch.setattr(accounts, "get_settings", lambda: settings)
    monkeypatch.setattr("app.routers.admin.get_settings", lambda: settings)
    monkeypatch.setattr(accounts, "attempts", accounts.LoginAttempts())
    state = llm_profile.ProfileState()
    monkeypatch.setattr(llm_profile, "state", state)
    repos = MemoryRepos()
    set_repos(repos)
    client = TestClient(create_app())
    yield client, repos, settings, state
    set_repos(None)


def register(client, name="haruka"):
    """管理者の呼び名は合言葉が要る。/auth/register の API は合言葉を受けないので、管理者名は usecase で作ってセッションを引き継ぐ。"""
    if accounts.name_key(name) in accounts.admin_keys() and accounts.admin_enabled():
        user, token = asyncio.run(
            accounts.register(get_repos(), name, "ja", datetime.now(UTC), accounts.get_settings().admin_passphrase)
        )
        client.cookies.set("session", token)
        return {"login_id": user.login_id, "role": user.role}
    response = client.post("/auth/register", json={"display_name": name})
    assert response.status_code == 201
    return response.json()


def login(client, name="haruka", password="秘密", ip="one"):
    return client.post("/auth/login", json={"name": name, "password": password}, headers={"X-Real-IP": ip})


def test_permissions_password_and_demotion(setup):
    client, repos, settings, state = setup
    assert client.get("/admin/users").status_code == 401
    assert register(client)["role"] == "admin"
    # 合言葉つきで最初に登録した直後から、セッションは管理者として扱われる（次のログインを待たない）
    assert client.get("/auth/me").json()["is_admin"]
    assert client.get("/admin/users").status_code == 200
    assert login(client, password=None).json()["detail"]["code"] == "password_required"
    assert login(client, password="wrong").json()["detail"]["code"] == "password_wrong"
    assert login(client).json()["is_admin"]
    assert client.get("/auth/me").json()["is_admin"]
    response = client.get("/admin/users")
    assert response.status_code == 200
    me = response.json()["me"]
    assert client.put(f"/admin/users/{me}/role", json={"role": "member"}).status_code == 409
    register(client, "other")
    assert login(client).status_code == 200
    assert client.put(f"/admin/users/{me}/role", json={"role": "member"}).status_code == 200
    assert client.get("/admin/users").status_code == 403
    assert not client.get("/auth/me").json()["is_admin"]
    assert asyncio.run(repos.list_events(me))[-1].kind == "role_changed"


def test_member_and_disabled_admin(setup):
    client, repos, settings, state = setup
    register(client, "member")
    assert login(client, "member", None).status_code == 200
    assert client.get("/admin/users").status_code == 403
    settings.admin_passphrase = None
    register(client)
    assert login(client, password=None).json()["is_admin"] is False
    assert client.get("/admin/users").status_code == 403


def test_failures_by_ip_and_name(setup):
    client, repos, settings, state = setup
    register(client)
    register(client, "other")
    for _ in range(5):
        assert login(client, password="wrong").status_code == 401
    assert login(client).status_code == 429  # 同じ接続元は止まる
    assert login(client, "other").status_code == 429
    assert login(client, ip="different").status_code == 200  # 別の接続元からは、名前だけでは止められない
    assert login(client, "other", ip="different").status_code == 200
    assert login(client, "unknown", None).status_code == 404


def test_switching_chat_rejects_before_stream_and_disabled(setup):
    client, repos, settings, state = setup
    register(client)
    login(client)
    state.switching = True
    response = client.post("/chat", json={"message": "こんにちは"})
    assert response.status_code == 503
    assert response.json()["detail"] == "いまモデルを切り替えています。少し待ってからもう一度送ってください。"
    assert "text/event-stream" not in response.headers["content-type"]
    assert client.post("/admin/model", json={"target": "fast"}).status_code == 409
    state.switching = False
    settings.model_switcher_url = ""
    assert client.post("/admin/model", json={"target": "fast"}).status_code == 409
    assert client.get("/admin/model").json()["switch_enabled"] is False


@pytest.mark.asyncio
async def test_model_202_completion_and_saved_meta(setup):
    # ASGI とバックグラウンドタスクを同じループで動かす。
    import httpx

    from app.usecases.records import conversations, turn_prep

    client, repos, settings, state = setup
    user, _ = await accounts.register(repos, "haruka", "ja", datetime.now(UTC), settings.admin_passphrase)
    _, token = await accounts.login(repos, "haruka", datetime.now(UTC), "秘密")
    fake = FakeSwitcher()
    state.client_factory = fake.client
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test", cookies={"session": token}
    ) as http:
        response = await http.post("/admin/model", json={"target": "fast"})
        assert response.status_code == 202 and response.json()["switching"]
        await fake.entered.wait()
        assert (await http.post("/chat", json={"message": "こんにちは"})).status_code == 503
        fake.release.set()
        await state.task
        assert (await http.get("/admin/model")).json()["active"] == "fast"
        assert (await repos.get_setting("llm_profile"))["active"] == "fast"
        assert (await http.post("/admin/model", json={"target": "fast"})).status_code == 200
        prep = await turn_prep.prepare_turn(repos, user, None, "こんにちは", datetime.now(UTC))
        await turn_prep.record_answer(repos, prep, "回答", {})
        assert (await repos.list_messages(prep.conversation.id))[-1].meta["llm_model"] == settings.vllm_fast_model


def test_api_cannot_register_an_admin_name_without_the_passphrase(setup):
    client, repos, settings, state = setup
    response = client.post("/auth/register", json={"display_name": "haruka"})
    assert response.status_code == 401 and response.json()["detail"]["code"] == "password_required"
    assert asyncio.run(repos.get_user_by_login("haruka")) is None


def test_register_admin_name_over_http_needs_the_passphrase(setup):
    """管理者の呼び名は /auth/register でも合言葉（password）が要る。一般の利用者は password 無しで今までどおり。"""
    client, repos, settings, state = setup
    r = client.post("/auth/register", json={"display_name": "haruka"}, headers={"X-Real-IP": "one"})
    assert (r.status_code, r.json()["code"]) == (401, "password_required")
    r = client.post("/auth/register", json={"display_name": "haruka", "password": "違う"}, headers={"X-Real-IP": "one"})
    assert (r.status_code, r.json()["code"]) == (401, "password_wrong")
    r = client.post("/auth/register", json={"display_name": "haruka", "password": "秘密"}, headers={"X-Real-IP": "one"})
    assert (r.status_code, r.json()["role"]) == (201, "admin")
    other = TestClient(client.app)
    assert other.post("/auth/register", json={"display_name": "ふつう"}).status_code == 201


def test_huge_ids_are_422_not_a_db_error(setup):
    """bigint を超える id は DB に届く前に 422（DataError を起こさない）。"""
    client, repos, settings, state = setup
    register(client)
    assert login(client).status_code == 200
    assert client.put(f"/admin/users/{10**30}/role", json={"role": "member"}).status_code == 422
    assert client.post("/conversations/1/cancel", json={"message_id": 10**30}).status_code == 422
