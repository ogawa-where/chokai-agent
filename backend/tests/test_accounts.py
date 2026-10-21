"""登録・ログイン・セッション（docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1）。

DB は使わない：MemoryRepos を set_repos で差す。TestClient をコンテキストマネージャで使わない＝lifespan
（DB 移行・インデックス構築）を走らせない（tests/test_api.py と同じ）。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import _deps
from app.usecases import accounts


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
    assert res.status_code == 200, res.text
    return res.json()


def test_new_login_id_is_8_chars_from_alphabet():
    for _ in range(200):
        lid = accounts.new_login_id()
        assert len(lid) == 8
        assert set(lid) <= set(accounts.LOGIN_ALPHABET)
    assert not set("0O1I") & set(accounts.LOGIN_ALPHABET)


@pytest.mark.asyncio
async def test_register_regenerates_login_id_on_collision(repos, monkeypatch):
    await repos.create_user("AAAAAAAA", "先客", "ja")
    ids = iter(["AAAAAAAA", "BBBBBBBB"])
    monkeypatch.setattr(accounts, "new_login_id", lambda: next(ids))
    user, token = await accounts.register(repos, "後客", "ja", datetime.now(timezone.utc))
    assert user.login_id == "BBBBBBBB"
    assert token


def test_register_returns_login_id_and_httponly_cookie(client, repos):
    res = client.post("/auth/register", json={"display_name": "はるか"})
    assert res.status_code == 200
    body = res.json()
    assert body["display_name"] == "はるか"
    assert len(body["login_id"]) == 8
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
    res = client.post("/auth/login", json={"login_id": "ZZZZZZZZ"})
    assert res.status_code == 404
    assert "session=" not in res.headers.get("set-cookie", "")


def test_me_without_cookie_is_401(client):
    assert client.get("/auth/me").status_code == 401


def test_me_with_cookie_returns_user(client):
    body = _register(client, "鳥海")
    res = client.get("/auth/me")
    assert res.status_code == 200
    assert res.json() == {"login_id": body["login_id"], "display_name": "鳥海", "lang": "ja"}


def test_logout_revokes_the_same_cookie(client, repos):
    _register(client)
    token = client.cookies.get("session")
    assert client.post("/auth/logout").status_code == 200
    # ブラウザが Cookie を消さなくても、同じトークンは使えない（サーバ側で revoked_at を立てる）
    other = TestClient(client.app, cookies={"session": token})
    assert other.get("/auth/me").status_code == 401


@pytest.mark.asyncio
async def test_logout_sets_revoked_at(repos):
    now = datetime.now(timezone.utc)
    _, token = await accounts.register(repos, "はるか", "ja", now)
    await accounts.logout(repos, token, now)
    assert (await repos.get_session(token)).revoked_at is not None
    assert await accounts.resolve_session(repos, token, now) is None


def test_expired_session_is_401(client, monkeypatch):
    _register(client)
    assert client.get("/auth/me").status_code == 200
    later = datetime.now(timezone.utc) + timedelta(days=8)
    monkeypatch.setattr(_deps, "utcnow", lambda: later)
    assert client.get("/auth/me").status_code == 401


@pytest.mark.asyncio
async def test_resolve_session_boundaries(repos):
    now = datetime.now(timezone.utc)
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
    assert await accounts.get_preferences(repos, user.id) == {}
    await accounts.set_onboarding_interests(repos, user.id, ["water", "onsen"])
    prefs = await accounts.get_preferences(repos, user.id)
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
    await accounts.set_onboarding_interests(repos, user.id, ["water"])
    prefs = await accounts.get_preferences(repos, user.id)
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
    prefs = await accounts.get_preferences(repos, user.id)
    assert set(prefs["interests"]) == {"water", "onsen"}
    assert prefs["interests"]["water"] == {"mean": 2.0, "n": 1.0, "status": "inferred", "avoid": False, "evidence": None}


def test_put_interests_rejects_unknown_tag(client):
    _register(client)
    assert client.put("/auth/interests", json={"tags": ["karaoke"]}).status_code == 422
