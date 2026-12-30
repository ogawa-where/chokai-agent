"""文字列の入力の検査：UTF-8 にできない文字（サロゲート単体）と空白だけの発話は 422（500 にも保存にもしない）。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app

SURROGATE = "a\ud83d"


def _send(client, method, path, body):
    """サロゲートは httpx の json= では UTF-8 にできず送れない。JSON の \\u エスケープのまま本文に載せる。"""
    import json

    return client.request(
        method, path, content=json.dumps(body).encode("ascii"), headers={"content-type": "application/json"}
    )


@pytest.fixture
def client():
    repos = MemoryRepos()
    set_repos(repos)
    c = TestClient(create_app(), raise_server_exceptions=False)
    yield c
    set_repos(None)


def _login(client):
    assert client.post("/auth/register", json={"display_name": "はるか"}).status_code == 201
    return client.post("/conversations").json()["conversation"]["id"]


def test_register_and_login_reject_a_lone_surrogate(client):
    for body in ({"display_name": SURROGATE}, {"display_name": "ok", "password": SURROGATE}):
        assert _send(client, "POST", "/auth/register", body).status_code == 422
    assert _send(client, "POST", "/auth/login", {"name": SURROGATE}).status_code == 422
    assert _send(client, "POST", "/auth/login", {"name": "ok", "password": SURROGATE}).status_code == 422


def test_chat_rejects_a_lone_surrogate_and_blank_messages(client):
    _login(client)
    for message in (SURROGATE, "   ", "\n\t "):
        res = _send(client, "POST", "/chat", {"message": message})
        assert res.status_code == 422, (message, res.status_code)
        assert res.json()["code"] == "validation_error"


def test_chat_blank_message_saves_nothing(client):
    conv = _login(client)
    client.post("/chat", json={"conversation_id": conv, "message": "   "})
    assert client.get(f"/conversations/{conv}").json()["messages"] == []


def test_plan_answer_and_titles_reject_a_lone_surrogate(client):
    conv = _login(client)
    assert _send(client, "POST", "/plan", {"conversation_id": conv, "answer": SURROGATE}).status_code == 422
    assert _send(client, "PATCH", f"/conversations/{conv}", {"title": SURROGATE}).status_code == 422
    assert _send(client, "PATCH", "/plans/saved/1", {"title": SURROGATE}).status_code == 422
    assert (
        _send(
            client, "POST", "/route", {"conversation_id": conv, "snapshot_id": 1, "origin_ref": SURROGATE}
        ).status_code
        == 422
    )
