"""音声入力の認証、逐次制限、中継、統計だけの保存を検証する。"""

import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.settings import get_settings
from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers._deps import current_user
from app.usecases.backends import voice


@pytest.fixture
def api(monkeypatch):
    repos = MemoryRepos()
    user = asyncio.run(repos.create_user("voice", "音声", "ja"))
    set_repos(repos)
    app = create_app()
    app.dependency_overrides[current_user] = lambda: user
    monkeypatch.setattr(get_settings(), "stt_url", "http://stt:9100")
    forward = AsyncMock(
        return_value=httpx.Response(
            200, json={"text": "鳥海山の観光", "language": "ja", "duration_ms": 1234, "processing_ms": 42}
        )
    )
    monkeypatch.setattr(voice, "forward_audio", forward)
    yield TestClient(app), repos, user, forward
    set_repos(None)


def post(c, body=b"private-audio", **kw):
    headers = {"Content-Type": "audio/webm", **kw.pop("headers", {})}
    return c.post("/stt", content=body, headers=headers, **kw)


def test_auth():
    set_repos(MemoryRepos())
    try:
        assert post(TestClient(create_app())).status_code == 401
    finally:
        set_repos(None)


@pytest.mark.parametrize(
    "body,headers,status",
    [
        (b"x", {"Content-Type": "text/plain"}, 415),
        (b"x", {"Content-Length": str(voice.MAX_BYTES + 1)}, 413),
        (b"", {}, 400),
    ],
)
def test_rejections(api, body, headers, status):
    c, repos, _, forward = api
    assert post(c, body, headers=headers).status_code == status
    forward.assert_not_called()
    assert not repos._events


def test_streamed_limit(api):
    c, _, _, forward = api
    assert post(c, iter([b"x" * (voice.MAX_BYTES // 2), b"y" * (voice.MAX_BYTES // 2 + 1)])).status_code == 413
    forward.assert_not_called()


def test_happy_no_persistence(api, monkeypatch):
    c, repos, user, forward = api
    # 音声の経路が呼べる保存メソッドをすべて監視する。
    spies = {}
    for name in dir(repos):
        method = getattr(repos, name)
        if asyncio.iscoroutinefunction(method):
            spy = AsyncMock(wraps=method)
            monkeypatch.setattr(repos, name, spy)
            spies[name] = spy
    response = post(c, headers={"Content-Type": "audio/webm;codecs=opus"})
    assert response.status_code == 200
    assert response.json() == {"text": "鳥海山の観光", "language": "ja", "duration_ms": 1234}
    forward.assert_awaited_once_with("http://stt:9100", b"private-audio", "audio/webm;codecs=opus", "ja")
    assert [name for name, spy in spies.items() if spy.called] == ["add_event"]
    args = spies["add_event"].call_args.args
    assert args[:3] == (user.id, None, "voice_input")
    assert set(args[3]) == {"duration_s", "chars", "lang", "latency_ms"}
    assert args[3]["duration_s"] == 1.2 and args[3]["chars"] == 6
    assert b"private-audio" not in repr(args).encode()


def test_rate_limit_rolls(api, monkeypatch):
    c, _, _, forward = api
    now = [1000.0]
    monkeypatch.setattr(voice.time, "monotonic", lambda: now[0])
    for _ in range(10):
        assert post(c).status_code == 200
    assert post(c).status_code == 429
    assert forward.await_count == 10
    now[0] += 60
    assert post(c).status_code == 200


def test_in_flight_limit_and_release():
    limiter = voice.VoiceLimiter()
    with limiter.acquire(1):
        with pytest.raises(voice.VoiceError) as exc:
            with limiter.acquire(1):
                pass
        assert exc.value.key == "too_many"
    with limiter.acquire(1):
        pass


def test_unset(api, monkeypatch):
    c, _, _, forward = api
    monkeypatch.setattr(get_settings(), "stt_url", None)
    assert post(c).status_code == 503
    forward.assert_not_called()


@pytest.mark.parametrize("status,expected", [(400, 422), (413, 413), (500, 503), (503, 503)])
def test_service_errors(api, status, expected):
    c, repos, _, forward = api
    forward.return_value = httpx.Response(status, json={"detail": "decode_failed"})
    assert post(c).status_code == expected
    assert not repos._events


def test_down(api):
    c, _, _, forward = api
    forward.side_effect = httpx.ConnectError("down")
    assert post(c).status_code == 503


def test_db_failure_returns_text(api, monkeypatch):
    c, repos, _, _ = api
    monkeypatch.setattr(repos, "add_event", AsyncMock(side_effect=RuntimeError("DB down")))
    assert post(c).status_code == 200


def test_english_error(api):
    c, _, user, forward = api
    from dataclasses import replace

    c.app.dependency_overrides[current_user] = lambda: replace(user, lang="en")
    forward.side_effect = httpx.ConnectError("down")
    assert post(c).json()["detail"] == "Voice input is not available right now."


def test_forwarding_uses_local_transport(monkeypatch):
    original_client = httpx.AsyncClient
    seen = []

    def handle(request):
        seen.append(request)
        return httpx.Response(200, json={"text": "ok"})

    def client(**kwargs):
        assert kwargs == {"timeout": 60, "trust_env": False}
        return original_client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(voice.httpx, "AsyncClient", client)
    response = asyncio.run(voice.forward_audio("http://stt:9100/", b"audio", "audio/ogg", "auto"))
    assert response.status_code == 200
    assert str(seen[0].url) == "http://stt:9100/transcribe?lang=auto"
    assert seen[0].content == b"audio" and seen[0].headers["content-type"] == "audio/ogg"
