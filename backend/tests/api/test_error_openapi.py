"""OpenAPI が宣言するエラーのステータスと、各ルートが実際に返すステータスが一致していること。
全操作に、認証・管理者・保存先の停止・入力の誤り・業務の失敗を実際に起こし、返った 4xx・5xx の集合が宣言（responses=errors(...)）と等しいことを見る"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import health as health_router
from app.routers import knowledge
from app.usecases.accounts import accounts
from app.usecases.backends import llm_profile, voice
from app.usecases.backends.chat_limit import ChatBusy
from app.usecases.planning.apply.preferences import ActionError
from app.usecases.records import conversations, plan_action, saved_plans

# FastAPI が既定で出す検証エラーの型（code が無く、実際の本文と合わない）。どの操作にも残さない
_AUTO_422 = "#/components/schemas/HTTPValidationError"
_NO_ERRORS = {("GET", "/areas/boundaries")}  # 境界は 304 だけ


class _BrokenRepos:
    """どの呼び出しも保存先の停止（接続エラー）にする。"""

    def __getattr__(self, name: str) -> Callable:
        async def fail(*args, **kwargs):
            raise ConnectionError("db down")

        if name == "transaction":  # transaction() は非同期のコンテキストマネージャ：入る時点で接続できない

            @asynccontextmanager
            async def broken_tx():
                await fail()
                yield

            return broken_tx
        return fail


def _register_admin(name: str) -> None:
    import asyncio
    from datetime import UTC, datetime

    from app.core.startup import get_repos

    asyncio.run(accounts.register(get_repos(), name, "ja", datetime.now(UTC), "secret"))


@pytest.fixture
def env(monkeypatch):
    settings = Settings(admin_names="boss", admin_passphrase="secret", model_switcher_url="http://fake")
    monkeypatch.setattr(accounts, "get_settings", lambda: settings)
    monkeypatch.setattr("app.routers.admin.get_settings", lambda: settings)
    monkeypatch.setattr(accounts, "attempts", accounts.LoginAttempts())
    monkeypatch.setattr(llm_profile, "state", llm_profile.ProfileState())
    # 検索の索引と埋め込みモデルが無い環境でも通るよう、資料は空の代役にする（/knowledge/section は 404 になる）
    monkeypatch.setattr(knowledge, "get_knowledge_store", lambda: SimpleNamespace(chunks=[], sections=[]))
    repos = MemoryRepos()
    set_repos(repos)
    app = create_app()

    def client() -> TestClient:
        return TestClient(app, raise_server_exceptions=False)

    yield app, client, monkeypatch
    set_repos(None)


def _operations(spec: dict):
    for path, item in spec["paths"].items():
        for method, op in item.items():
            yield method.upper(), path, op


def _declared(op: dict) -> set[int]:
    return {int(code) for code in op["responses"] if code[0] in "45"}


def test_openapi_declares_exactly_what_the_routes_return(env):
    app, new_client, monkeypatch = env
    spec = app.openapi()
    ops = {(m, p): op for m, p, op in _operations(spec)}
    assert len(ops) == 35  # 別名 /saved-plans は OpenAPI に出さない（下で別に確かめる）
    observed: dict[tuple[str, str], set[int]] = {key: set() for key in ops}

    def send(who: TestClient, method: str, tmpl: str, expect: int | None = None, ident: object = 999, **kw):
        """OpenAPI のパス（{...} は ident に置き換える）に送り、4xx・5xx を記録する。expect があればそのステータスも見る。"""
        res = who.request(method, re.sub(r"\{[^}]+\}", str(ident), tmpl), **kw)
        if res.status_code >= 400:
            observed[(method, tmpl)].add(res.status_code)
        if expect is not None:
            assert res.status_code == expect, (method, tmpl, res.status_code, res.text)
        return res

    # 認証済みの利用者・管理者
    member = new_client()
    assert member.post("/auth/register", json={"display_name": "member"}).status_code == 201
    boss = new_client()
    _register_admin("boss")  # 管理者の呼び名は合言葉が要るので、API ではなく usecase で作る
    assert boss.post("/auth/login", json={"name": "boss", "password": "secret"}).status_code == 200
    me = boss.get("/admin/users").json()["me"]

    # どの操作にも、未ログイン・一般の利用者・管理者・保存先の停止で「入力が誤り」の要求を送る
    bodies = {("POST", "/auth/register"): {"display_name": "x" * 500}}
    queries = {("GET", "/route/places"): {"limit": 0}, ("POST", "/stt"): {"lang": "zz"}}

    def generic(who: TestClient, tmpl: str, method: str, op: dict, *, valid_auth_body: bool = False):
        kw: dict = {}
        if "requestBody" in op:
            kw["json"] = bodies.get((method, tmpl), [])
        if (method, tmpl) in queries:
            kw["params"] = queries[(method, tmpl)]
        if (method, tmpl) == ("GET", "/knowledge/section"):
            kw["params"] = {}
        if valid_auth_body and tmpl == "/auth/register":
            kw["json"] = {"display_name": "dbdown"}
        if valid_auth_body and tmpl == "/auth/login":
            kw["json"] = {"name": "dbdown"}
        if method == "POST" and tmpl == "/stt":
            kw["headers"] = {"content-type": "audio/webm"}
            kw["content"] = b"x"
        return send(who, method, tmpl, ident=0, **kw)

    for (method, tmpl), op in ops.items():
        if (method, tmpl) in _NO_ERRORS:
            continue
        for who in (new_client(), member, boss):  # 未ログイン・一般・管理者
            if (method, tmpl) != ("POST", "/auth/logout") or who not in (member, boss):  # ログアウトは Cookie を消す
                generic(who, tmpl, method, op)
    set_repos(_BrokenRepos())
    for (method, tmpl), op in ops.items():
        if (method, tmpl) not in _NO_ERRORS:
            generic(member, tmpl, method, op, valid_auth_body=True)
    set_repos(MemoryRepos())  # 利用者は消えるので、以降は作り直す
    member, boss = new_client(), new_client()
    member.post("/auth/register", json={"display_name": "member"})
    _register_admin("boss")
    boss.post("/auth/login", json={"name": "boss", "password": "secret"})
    me = boss.get("/admin/users").json()["me"]

    # 業務の失敗
    anon = new_client()

    probed: list[tuple] = []

    async def dead_probe(*args, **kwargs):
        probed.append(args)
        return {"reachable": False, "model": "x"}

    monkeypatch.setattr("app.routers.health.probe_vllm", dead_probe)
    health_router.reset_probe_cache()  # 前の要求で使い回された確認の結果を捨て、差し替えた確認を通す
    send(anon, "GET", "/health", 503)  # vLLM に届かないとき（本文は 200 と同じ形）
    assert probed
    send(anon, "POST", "/auth/register", 409, json={"display_name": "member"})
    send(anon, "POST", "/auth/login", 404, json={"name": "nobody"})
    send(anon, "POST", "/auth/login", 401, json={"name": "boss"})  # パスワード無し
    send(anon, "POST", "/auth/register", 401, json={"display_name": "boss"})  # 管理者の呼び名は合言葉が要る
    for _ in range(30):  # 失敗が続けば 429
        if send(anon, "POST", "/auth/login", json={"name": "boss", "password": "wrong"}).status_code == 429:
            break
    else:
        pytest.fail("ログインの失敗が続いても 429 にならない")
    send(
        anon, "POST", "/auth/register", 429, json={"display_name": "boss", "password": "wrong"}
    )  # 失敗の数はログインと共通

    send(boss, "PUT", "/admin/users/{user_id}/role", 404, json={"role": "member"})
    send(boss, "PUT", "/admin/users/{user_id}/role", 409, ident=me, json={"role": "member"})  # 最後の管理者
    llm_profile.state.switching = True
    send(boss, "POST", "/admin/model", 409, json={"target": "fast"})
    llm_profile.state.switching = False

    send(member, "GET", "/knowledge/section", 404, params={"path": "x", "heading": "y"})
    send(member, "POST", "/events", 404, json={"conversation_id": 999, "kind": "timeline_tap", "data": {"kind": "pin"}})
    send(member, "GET", "/conversations/latest", 404)
    for method, path, kw in [
        ("GET", "/conversations/{conversation_id}", {}),
        ("PATCH", "/conversations/{conversation_id}", {"json": {"title": "x"}}),
        ("DELETE", "/conversations/{conversation_id}", {}),
        ("POST", "/conversations/{conversation_id}/cancel", {"json": {"message_id": 1}}),
        ("GET", "/conversations/{conversation_id}/proposals", {}),
    ]:
        send(member, method, path, 404, **kw)
    for method, path, kw in [
        ("GET", "/plans/saved/{saved_id}", {}),
        ("DELETE", "/plans/saved/{saved_id}", {}),
        ("PATCH", "/plans/saved/{saved_id}", {"json": {"title": "x"}}),
        ("POST", "/plans/saved", {"json": {"conversation_id": 999, "snapshot_id": 1}}),
    ]:
        send(member, method, path, 404, **kw)
    send(member, "POST", "/route", 404, json={"conversation_id": 999, "snapshot_id": 1})
    assert member.patch("/saved-plans/999", json={"title": "x"}).status_code == 404  # OpenAPI に出さない別名も同じ応答

    # 音声入力
    send(member, "POST", "/stt", 415, content=b"x", headers={"content-type": "text/plain"})
    send(member, "POST", "/stt", 400, content=b"", headers={"content-type": "audio/webm"})
    send(member, "POST", "/stt", 413, content=b"x" * (voice.MAX_BYTES + 1), headers={"content-type": "audio/webm"})
    for key, status in (("too_many", 429), ("failed", 422)):

        async def transcribe(*args, _key=key, **kwargs):
            raise voice.VoiceError(_key)

        monkeypatch.setattr(voice, "transcribe", transcribe)
        send(member, "POST", "/stt", status, content=b"x", headers={"content-type": "audio/webm"})

    # チャット・プラン
    send(member, "POST", "/chat", 404, json={"message": "a", "conversation_id": 999})
    send(member, "POST", "/chat", 413, json={"message": "a" * 5000})
    turn = str(uuid.uuid4())
    send(member, "POST", "/conversations/cancel", 200, json={"client_turn_id": turn})
    send(member, "POST", "/chat", 409, json={"message": "a", "client_turn_id": turn})  # 準備の前に取り消された
    send(member, "POST", "/plan", 404, json={"conversation_id": 999})

    def raising(exc: Exception):
        async def apply(*args, **kwargs):
            raise exc

        monkeypatch.setattr(plan_action, "apply_plan_action", apply)

    raising(ChatBusy())
    send(member, "POST", "/plan", 409, json={"conversation_id": 1})
    raising(ActionError("x"))
    send(member, "POST", "/plan", 422, json={"conversation_id": 1})
    send(
        member,
        "POST",
        "/plan",
        400,
        json={"conversation_id": 1, "action": {"kind": "set_conditions", "items": [{"key": "party_size", "value": 4}]}},
    )

    # 登録プラン（登録できない状態・復元の重複は usecase の例外を起こして、ルートの対応づけを見る）
    async def not_savable(*args, **kwargs):
        raise saved_plans.NotSavable("x")

    async def duplicate(*args, **kwargs):
        raise saved_plans.DuplicateSavedPlan(1)

    monkeypatch.setattr(saved_plans, "save", not_savable)
    send(member, "POST", "/plans/saved", 422, json={"conversation_id": 1, "snapshot_id": 1})
    monkeypatch.setattr(saved_plans, "rename", duplicate)
    send(member, "PATCH", "/plans/saved/{saved_id}", 409, ident=1, json={"restore": True})
    assert member.patch("/saved-plans/1", json={"restore": True}).status_code == 409

    # 突き合わせ
    problems = []
    for key, op in ops.items():
        declared = _declared(op)
        if key in _NO_ERRORS:
            if declared:
                problems.append((key, "エラーを宣言しない", declared))
            continue
        if declared != observed[key]:
            problems.append((key, "宣言", sorted(declared), "実際", sorted(observed[key])))
    assert not problems, "\n".join(map(str, problems))
    assert _AUTO_422 not in str(spec["paths"])


def test_openapi_declares_the_non_error_statuses_that_routes_really_return(env):
    """/admin/model は切り替えを始めたとき 202、/health は届かないとき 503（本文あり）を宣言している。"""
    app, _, _ = env
    paths = app.openapi()["paths"]
    assert {"200", "202"} <= set(paths["/admin/model"]["post"]["responses"])
    assert "503" in paths["/health"]["get"]["responses"]
    assert "chat_busy" in paths["/chat"]["post"]["responses"]["409"]["description"]
