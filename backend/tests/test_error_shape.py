"""エラー応答の形（HTTP は {detail, code}＋X-Error-Code、SSE は {message, recoverable, code}）と、互換の固定。detail・ステータスは今までと同じ（古い画面が読める）。
対応表は routers/_errors.py の 1 か所"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import _errors, knowledge
from app.routers._sse import sse_error, sse_error_for
from app.schemas.errors import ErrorCode
from app.usecases.accounts import accounts, admin
from app.usecases.backends import llm_profile
from app.usecases.backends.chat_limit import ChatBusy, ChatCapacity
from app.usecases.records import conversations, saved_plans


@pytest.fixture
def repos():
    r = MemoryRepos()
    set_repos(r)
    yield r
    set_repos(None)


@pytest.fixture
def client(repos):
    return TestClient(create_app(), raise_server_exceptions=False)


def _login(client) -> None:
    assert client.post("/auth/register", json={"display_name": "はるか"}).status_code == 201


def _check(res, status: int, detail, code: str) -> None:
    """ステータスと detail は今までどおり、code が本文とヘッダーに同じ値で付く。"""
    assert res.status_code == status
    assert res.json() == {"detail": detail, "code": code}
    assert res.headers["X-Error-Code"] == code


def test_http_errors_keep_status_and_detail_and_add_code(client, monkeypatch):
    # 検索の索引と埋め込みモデルが無い環境でも 404 を確かめられるよう、資料は空の代役にする
    monkeypatch.setattr(knowledge, "get_knowledge_store", lambda: SimpleNamespace(chunks=[], sections=[]))
    _check(client.get("/auth/me"), 401, "ログインしていません", "unauthenticated")
    _check(client.get("/admin/users"), 401, "ログインしていません", "unauthenticated")
    _login(client)
    _check(client.get("/admin/users"), 403, "管理者のみ使えます", "admin_required")
    _check(client.get("/conversations/999"), 404, "会話が見つかりません", "conversation_not_found")
    _check(client.get("/conversations/latest"), 404, "会話が見つかりません", "conversation_not_found")
    _check(client.delete("/conversations/999"), 404, "会話が見つかりません", "conversation_not_found")
    _check(
        client.post("/events", json={"conversation_id": 999, "kind": "timeline_tap", "data": {"kind": "pin"}}),
        404,
        "会話が見つかりません",
        "conversation_not_found",
    )
    _check(client.get("/plans/saved/999"), 404, "登録したプランが見つかりません", "saved_plan_not_found")
    _check(client.delete("/plans/saved/999"), 404, "登録したプランが見つかりません", "saved_plan_not_found")
    _check(
        client.patch("/saved-plans/999", json={"title": "x"}),
        404,
        "登録したプランが見つかりません",
        "saved_plan_not_found",
    )
    _check(
        client.post("/plans/saved", json={"conversation_id": 999, "snapshot_id": 1}),
        404,
        "プランが見つかりません",
        "snapshot_not_found",
    )
    # /route は会話が無いときも文面は「プランが見つかりません」
    _check(
        client.post("/route", json={"conversation_id": 999, "snapshot_id": 1}),
        404,
        "プランが見つかりません",
        "snapshot_not_found",
    )
    _check(
        client.post("/chat", json={"message": "a", "conversation_id": 999}),
        404,
        "会話が見つかりません",
        "conversation_not_found",
    )
    _check(client.post("/plan", json={"conversation_id": 999}), 404, "会話が見つかりません", "conversation_not_found")
    _check(
        client.get("/knowledge/section", params={"path": "x", "heading": "y"}),
        404,
        "出典が見つかりません",
        "source_not_found",
    )
    _check(
        client.post("/stt", content=b"x", headers={"content-type": "text/plain"}),
        415,
        "unsupported_media_type",
        "unsupported_media_type",
    )
    _check(client.post("/stt", content=b"", headers={"content-type": "audio/webm"}), 400, "empty_body", "empty_body")


def test_routing_errors_and_internal_errors_get_a_code(client):
    _check(client.get("/no-such-path"), 404, "Not Found", "not_found")
    _check(client.put("/health"), 405, "Method Not Allowed", "method_not_allowed")


def test_validation_error_keeps_the_detail_array(client):
    _login(client)
    res = client.get("/conversations/0")
    assert res.status_code == 422
    body = res.json()
    assert body["code"] == "validation_error" and res.headers["X-Error-Code"] == "validation_error"
    assert isinstance(body["detail"], list) and {"loc", "msg", "type"} <= set(body["detail"][0])


def test_login_errors_keep_the_nested_detail(client):
    client.post("/auth/register", json={"display_name": "はるか"})
    assert client.post("/auth/register", json={"display_name": "はるか"}).json()["code"] == "name_taken"
    res = client.post("/auth/login", json={"name": "未登録"})
    assert (res.status_code, res.json()["code"]) == (404, "name_not_found")
    assert isinstance(res.json()["detail"], str)


def test_admission_errors_use_the_code_as_the_detail():
    for exc, status, code in [(ChatBusy(), 409, "chat_busy"), (ChatCapacity(), 503, "chat_capacity")]:
        problem = _errors.problem_of(exc)
        assert (problem.status, problem.code, problem.detail) == (status, code, code)


def test_exception_table_status_code_detail():
    """例外 → (ステータス, code, detail)。usecases の例外は HTTP のステータスを持たない。"""
    cases = [
        (conversations.ConversationNotFound(1), 404, "conversation_not_found", "会話が見つかりません"),
        (conversations.SnapshotNotFound(1), 404, "snapshot_not_found", "プランが見つかりません"),
        (conversations.TurnCancelled(), 409, "cancelled", {"code": "cancelled"}),
        (saved_plans.SavedPlanNotFound(), 404, "saved_plan_not_found", "登録したプランが見つかりません"),
        (saved_plans.DuplicateSavedPlan(), 409, "duplicate_saved_plan", "同じ内容のプランが登録済みです"),
        (saved_plans.NotSavable("日付が未定です"), 422, "not_savable", "日付が未定です"),
        (llm_profile.ProfileConflict("切り替え中"), 409, "profile_conflict", "切り替え中"),
        (admin.RoleError("user_not_found", "利用者が見つかりません"), 404, "user_not_found", "利用者が見つかりません"),
        (admin.RoleError("last_admin", "x"), 409, "last_admin", "x"),
        (
            accounts.LoginFailure("password_required", "ja"),
            401,
            "password_required",
            {
                "code": "password_required",
                "message": accounts.LoginFailure("password_required", "ja").detail["message"],
            },
        ),
        (accounts.LoginFailure("too_many_attempts", "ja"), 429, "too_many_attempts", None),
    ]
    for exc, status, code, detail in cases:
        problem = _errors.problem_of(exc)
        assert problem is not None, exc
        assert (problem.status, problem.code) == (status, code)
        if detail is not None:
            assert problem.detail == detail
    assert _errors.problem_of(ValueError("x")) is None


def test_sse_error_has_one_shape():
    assert sse_error("chat_capacity", "chat_capacity", recoverable=True) == {
        "event": "error",
        "data": {"message": "chat_capacity", "recoverable": True, "code": "chat_capacity"},
    }
    event = sse_error_for(ChatBusy())
    assert event == {"event": "error", "data": {"message": "chat_busy", "recoverable": False, "code": "chat_busy"}}
    event = sse_error_for(conversations.ConversationNotFound(1))
    assert event["data"] == {"message": "会話が見つかりません", "recoverable": False, "code": "conversation_not_found"}
    assert sse_error_for(RuntimeError("x")) is None


def test_every_table_code_is_declared_and_documented():
    declared = set(get_args(ErrorCode))
    used = {
        "unauthenticated",
        "admin_required",
        "validation_error",
        "db_unavailable",
        "internal_error",
        "not_found",
        "method_not_allowed",
        "http_error",
    }
    used |= {p.code for p in (_errors.problem_of(e) for e in [ChatBusy(), ChatCapacity()]) if p}
    used |= {code for _, code in _errors.VOICE_PROBLEMS.values()}
    assert used <= declared
    doc = (Path(__file__).resolve().parents[2] / "docs" / "api.md").read_text(encoding="utf-8")
    section = doc.split("### 5.1", 1)[1].split("\n### ", 1)[0]
    documented = set(re.findall(r"^\| `([a-z_]+)` \|", section, re.M))
    assert declared == documented, (declared - documented, documented - declared)


def test_openapi_declares_the_error_response():
    spec = create_app().openapi()
    assert spec["components"]["schemas"]["ErrorResponse"]["required"] == ["detail", "code"]
    codes = spec["components"]["schemas"]["ErrorResponse"]["properties"]["code"]["enum"]
    assert set(codes) == set(get_args(ErrorCode))
    assert spec["paths"]["/conversations/{conversation_id}"]["get"]["responses"]["404"]["content"]["application/json"][
        "schema"
    ] == {"$ref": "#/components/schemas/ErrorResponse"}


def test_old_clients_still_read_detail_status_and_header(client):
    """古い画面は detail（文字列・入れ子）・ステータス・X-Error-Code だけを読む。どれも今までの値のまま。"""
    res = client.post("/chat", json={"message": "a" * 5000})
    assert res.status_code == 401  # 未ログインはログイン確認が先
    _login(client)
    res = client.post("/chat", json={"message": "a" * 5000})
    assert res.status_code == 413
    assert res.headers["X-Error-Code"] == "too_long"
    assert res.json()["detail"] == "文字数の上限（2000字）を超えています"
    body = json.loads(res.text)
    assert set(body) == {"detail", "code"}


def test_plan_sse_error_uses_the_same_shape_and_message_as_http(client):
    """/plan の SSE の業務エラーは、HTTP と同じ code・文面を error イベント（{message, recoverable, code}）で流す。"""
    _login(client)
    res = client.post("/plan", json={"conversation_id": 999}, headers={"accept": "text/event-stream"})
    assert res.status_code == 200
    frames = [f for f in res.text.split("\n\n") if f]
    assert frames[-1].startswith("event: error\n")
    data = json.loads(frames[-1].split("data: ", 1)[1])
    assert data == {"message": "会話が見つかりません", "recoverable": False, "code": "conversation_not_found"}
