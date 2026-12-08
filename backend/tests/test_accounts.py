"""登録・ログイン・セッション（docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1）。

DB は使わない：MemoryRepos を set_repos で差す。TestClient をコンテキストマネージャで使わない＝lifespan
（DB 移行・インデックス構築）を走らせない（tests/test_api.py と同じ）。
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import _deps
from app.usecases import accounts, user_preferences


@pytest.fixture
def repos():
    r = MemoryRepos()
    set_repos(r)
    yield r
    set_repos(None)


@pytest.fixture
def client(repos):
    return TestClient(create_app())


def _session_cookie_header(res) -> str:
    headers = [h for h in res.headers.get_list("set-cookie") if h.startswith("session=")]
    assert len(headers) == 1, res.headers.get_list("set-cookie")
    return headers[0]


def _register(client, name: str = "はるか") -> dict:
    res = client.post("/auth/register", json={"display_name": name})
    assert res.status_code == 201, res.text
    return res.json()


@pytest.mark.asyncio
@pytest.mark.parametrize("variant", ["ｔａｒｏ", "TARO", "  taro  "])
async def test_duplicate_name_key(repos, variant):
    now = datetime.now(UTC)
    await accounts.register(repos, "Taro", "ja", now)
    with pytest.raises(ValueError):
        await accounts.register(repos, variant, "ja", now)


@pytest.mark.asyncio
async def test_name_login_normalization_and_legacy_fallback(repos):
    now = datetime.now(UTC)
    user, _ = await accounts.register(repos, "  Taro   山田  ", "ja", now)
    assert user.login_id == "taro 山田"
    assert user.display_name == "Taro   山田"
    assert (await accounts.login(repos, "ｔＡＲＯ　 山田", now))[0] == user
    with pytest.raises(ValueError):
        await accounts.register(repos, "taro 山田", "ja", now)
    old = await repos.create_user("K7M2P9QX", "旧利用者", "ja")
    assert (await accounts.login(repos, " ｋ７ｍ２ p9qx ", now))[0] == old
    assert await accounts.login(repos, "unknown", now) is None
    # 名前を優先する（旧IDとの衝突時も）。
    named, _ = await accounts.register(repos, "K7M2P9QX", "ja", now)
    assert (await accounts.login(repos, "K7M2P9QX", now))[0] == named


def test_register_returns_login_id_and_httponly_cookie(client, repos):
    res = client.post("/auth/register", json={"display_name": "はるか"})
    assert res.status_code == 201
    body = res.json()
    assert body["display_name"] == "はるか"
    assert body["login_id"] == "はるか"
    cookie = _session_cookie_header(res)
    attrs = [a.strip().lower() for a in cookie.split(";")]
    assert "httponly" in attrs
    assert "samesite=lax" in attrs
    assert "path=/" in attrs
    assert "max-age=604800" in attrs
    assert "secure" not in attrs  # 既定 cookie_secure=False


@pytest.mark.parametrize("name", ["", "あ" * 41])
def test_register_rejects_bad_display_name(client, name):
    res = client.post("/auth/register", json={"display_name": name})
    assert res.status_code == 422


def test_login_with_known_id_sets_cookie(client):
    login_id = _register(client)["login_id"]
    fresh = TestClient(client.app)
    res = fresh.post("/auth/login", json={"login_id": login_id})
    assert res.status_code == 200
    assert "httponly" in _session_cookie_header(res).lower()
    assert fresh.get("/auth/me").json()["login_id"] == login_id


def test_login_with_unknown_id_is_404(client):
    res = client.post("/auth/login", json={"name": "未登録の名前"})
    assert res.status_code == 404
    assert res.json()["detail"] == "その名前は見つかりませんでした"
    assert "session=" not in res.headers.get("set-cookie", "")


def test_me_without_cookie_is_401(client):
    assert client.get("/auth/me").status_code == 401


def test_me_with_cookie_returns_user(client):
    body = _register(client, "鳥海")
    res = client.get("/auth/me")
    assert res.status_code == 200
    assert res.json() == {"login_id": body["login_id"], "display_name": "鳥海", "lang": "ja", "role": "member", "is_admin": False}


def test_logout_revokes_the_same_cookie(client, repos):
    _register(client)
    token = client.cookies.get("session")
    assert client.post("/auth/logout").status_code == 204
    # ブラウザが Cookie を消さなくても、同じトークンは使えない（サーバ側で revoked_at を立てる）
    other = TestClient(client.app, cookies={"session": token})
    assert other.get("/auth/me").status_code == 401


@pytest.mark.asyncio
async def test_logout_sets_revoked_at(repos):
    now = datetime.now(UTC)
    _, token = await accounts.register(repos, "はるか", "ja", now)
    await accounts.logout(repos, token, now)
    assert (await repos.get_session(token)).revoked_at is not None
    assert await accounts.resolve_session(repos, token, now) is None


def test_expired_session_is_401(client, monkeypatch):
    _register(client)
    assert client.get("/auth/me").status_code == 200
    later = datetime.now(UTC) + timedelta(days=8)
    monkeypatch.setattr(_deps, "utcnow", lambda: later)
    assert client.get("/auth/me").status_code == 401


@pytest.mark.asyncio
async def test_resolve_session_boundaries(repos):
    now = datetime.now(UTC)
    user, token = await accounts.register(repos, "はるか", "ja", now)
    assert (await accounts.resolve_session(repos, token, now)).id == user.id
    edge = now + accounts.SESSION_TTL
    assert await accounts.resolve_session(repos, token, edge - timedelta(seconds=1)) is not None
    assert await accounts.resolve_session(repos, token, edge) is None
    assert await accounts.resolve_session(repos, None, now) is None
    assert await accounts.resolve_session(repos, "nope", now) is None


def test_cookie_is_secure_when_cookie_secure(client, monkeypatch):
    from app.core.settings import Settings
    from app.routers import accounts as accounts_router

    monkeypatch.setattr(accounts_router, "get_settings", lambda: Settings(cookie_secure=True))
    res = client.post("/auth/register", json={"display_name": "はるか"})
    attrs = [a.strip().lower() for a in _session_cookie_header(res).split(";")]
    assert "secure" in attrs


# ---------------------------------------------------------------------------
# 嗜好の保存とオンボーディングの関心（§3.2・§4.3）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_set_onboarding_interests_observes_selected_tags(repos):
    user = await repos.create_user("AAAAAAAA", "はるか", "ja")
    assert await user_preferences.get_preferences(repos, user.id) == {}
    await user_preferences.set_onboarding_interests(repos, user.id, ["water", "onsen"])
    prefs = await user_preferences.get_preferences(repos, user.id)
    for tag in ("water", "onsen"):
        assert prefs["interests"][tag]["n"] == 1.0
        assert prefs["interests"][tag]["mean"] == 2.0
        assert prefs["interests"][tag]["status"] == "inferred"
    assert "mountain" not in prefs["interests"]
    assert prefs["dismissed"] == []
    assert prefs["prompted_avoid"] == []


@pytest.mark.asyncio
async def test_set_onboarding_interests_keeps_existing_preferences(repos):
    user = await repos.create_user("AAAAAAAA", "はるか", "ja")
    await repos.set_preferences(user.id, {
        "interests": {"mountain": {"mean": -1.0, "n": 1.0, "status": "confirmed", "avoid": True}},
        "dismissed": [{"id": "a1", "reason": "visited"}], "prompted_avoid": ["snow"]})
    await user_preferences.set_onboarding_interests(repos, user.id, ["water"])
    prefs = await user_preferences.get_preferences(repos, user.id)
    assert prefs["interests"]["mountain"] == {"mean": -1.0, "n": 1.0, "status": "confirmed", "avoid": True, "evidence": None}  # evidence は計画15で足した項目
    assert prefs["interests"]["water"]["mean"] == 2.0
    assert prefs["dismissed"] == [{"id": "a1", "reason": "visited"}]
    assert prefs["prompted_avoid"] == ["snow"]


def test_put_interests_without_login_is_401(client, repos):
    res = client.put("/auth/interests", json={"tags": ["water"]})
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_put_interests_with_login_is_204_and_saved(client, repos):
    login_id = _register(client)["login_id"]
    res = client.put("/auth/interests", json={"tags": ["water", "onsen"]})
    assert res.status_code == 204
    assert res.content == b""
    user = await repos.get_user_by_login(login_id)
    prefs = await user_preferences.get_preferences(repos, user.id)
    assert set(prefs["interests"]) == {"water", "onsen"}
    assert prefs["interests"]["water"] == {"mean": 2.0, "n": 1.0, "status": "inferred", "avoid": False, "evidence": None, "registered": True}


def test_put_interests_rejects_unknown_tag(client):
    _register(client)
    assert client.put("/auth/interests", json={"tags": ["karaoke"]}).status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,taken,missing", [
    ("ja", "その名前はもう使われています。ほかの名前にしてください", "その名前は見つかりませんでした"),
    ("en", "That name is already in use. Please choose another.", "No one is registered with that name."),
])
async def test_name_auth_router_direct(repos, lang, taken, missing):
    """HTTPの境界を直接呼ぶ。TestClientやASGIスレッドは使わない。"""
    from fastapi import HTTPException, Request, Response

    from app.routers import accounts as router
    from app.schemas.accounts import LoginRequest, RegisterRequest

    request = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)})
    response = Response()
    registered = await router.register(RegisterRequest(display_name=" Taro  山田 "), response, request, lang)
    assert registered.login_id == "taro 山田"
    assert registered.display_name == "Taro  山田"
    assert "HttpOnly" in response.headers["set-cookie"]
    for name in ("ｔａｒｏ　山田", " TARO   山田 "):
        response = Response()
        with pytest.raises(HTTPException) as exc:
            await router.register(RegisterRequest(display_name=name), response, request, lang)
        assert exc.value.status_code == 409
        assert exc.value.detail == taken
        assert "set-cookie" not in response.headers
    for body in ({"name": "ＴＡＲＯ 山田"}, {"login_id": "ＴＡＲＯ 山田"}):
        logged_in = await router.login(LoginRequest(**body), Response(), request, lang)
        assert logged_in.login_id == registered.login_id
    await repos.create_user("K7M2P9QX", "旧利用者", "ja")
    for field in ("name", "login_id"):
        logged_in = await router.login(LoginRequest(**{field: " ｋ７ｍ２ p9qx "}), Response(), request, lang)
        assert logged_in.display_name == "旧利用者"
    with pytest.raises(HTTPException) as exc:
        await router.login(LoginRequest(name="未登録"), Response(), request, lang)
    assert exc.value.status_code == 404
    assert exc.value.detail == missing


def test_name_request_validation():
    from pydantic import ValidationError

    from app.schemas.accounts import LoginRequest, RegisterRequest

    # NFKCで展開され、入力40文字以内でもキーは64文字を超えうる。
    for name in ("", "  ", "あ" * 41, "㍿" * 17, "\x00"):
        with pytest.raises(ValidationError):
            RegisterRequest(display_name=name)
    assert len(accounts.name_key(RegisterRequest(display_name="㍿" * 16).display_name)) == 64
    for body in ({}, {"name": " "}, {"name": "\x00"}):
        with pytest.raises(ValidationError):
            LoginRequest(**body)
    assert LoginRequest(name="Taro", login_id="OTHER").name == "Taro"
