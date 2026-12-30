"""モデルを取得せず、メモリ音声と公開 API の契約を確認する。"""

import builtins
import io
import tempfile
import wave
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
import app as service
from vocab import build_prompt


def wav(seconds=1):
    data = io.BytesIO()
    with wave.open(data, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(np.zeros(16000 * seconds, dtype=np.int16).tobytes())
    return data.getvalue()


@pytest.fixture
def client(monkeypatch):
    calls = []

    def transcribe(audio, **kw):
        calls.append((audio, kw))
        return iter([SimpleNamespace(text=" 鳥海山 "), SimpleNamespace(text=" 観光 ")]), SimpleNamespace(
            language=kw["language"] or "ja"
        )

    monkeypatch.setattr(service, "create_model", lambda: SimpleNamespace(transcribe=transcribe))
    with TestClient(service.app) as client:
        assert len(calls) == 1 and len(calls[0][0]) == 16000
        yield client, calls


def test_happy(client):
    c, calls = client
    result = c.post("/transcribe", content=wav())
    assert result.status_code == 200
    assert result.json() == dict(
        text="鳥海山観光", language="ja", duration_ms=1000, processing_ms=result.json()["processing_ms"]
    )
    assert calls[-1][1] == dict(
        language="ja", vad_filter=True, beam_size=1, condition_on_previous_text=False, initial_prompt=build_prompt("ja")
    )


@pytest.mark.parametrize(
    "body,status,detail",
    [(b"", 400, "decode_failed"), (b"garbage", 400, "decode_failed"), (wav(40), 413, "too_long")],
    ids=["empty", "garbage", "long"],
)
def test_bad_audio(client, body, status, detail):
    c, _ = client
    response = c.post("/transcribe", content=body)
    assert response.status_code == status and response.json() == {"detail": detail}


def test_languages_and_prompt(client, monkeypatch):
    c, calls = client
    c.post("/transcribe?lang=auto", content=wav())
    assert calls[-1][1]["language"] is None
    assert calls[-1][1]["initial_prompt"] == build_prompt("ja")
    assert c.post("/transcribe?lang=en", content=wav()).json()["text"] == "鳥海山 観光"
    assert calls[-1][1]["initial_prompt"] == build_prompt("en")
    monkeypatch.setenv("STT_USE_PROMPT", "0")
    c.post("/transcribe?lang=ja", content=wav())
    assert calls[-1][1]["initial_prompt"] is None
    for name in ("鳥海山", "象潟", "丸池様", "鳥海ブルーライン"):
        assert name in build_prompt("ja")


def test_health(client):
    c, _ = client
    assert c.get("/health").json()["ok"] is True


def test_health_before_load():
    service.app.state.model = None
    assert TestClient(service.app).get("/health").status_code == 503


def test_no_file_writes(client, monkeypatch, tmp_path):
    c, _ = client
    body = wav()
    monkeypatch.chdir(tmp_path)
    original = builtins.open

    def guarded(file, mode="r", *args, **kwargs):
        assert not any(flag in mode for flag in ("w", "a", "x", "+"))
        return original(file, mode, *args, **kwargs)

    def forbidden(*args, **kwargs):
        pytest.fail("音声処理で一時ファイルを作ってはいけない")

    monkeypatch.setattr(builtins, "open", guarded)
    monkeypatch.setattr(tempfile, "TemporaryFile", forbidden)
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", forbidden)
    assert c.post("/transcribe", content=body).status_code == 200
    assert list(tmp_path.iterdir()) == []


def test_serialized_worker_keeps_health_responsive(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading

    c, _ = client
    entered, release = threading.Event(), threading.Event()
    original = service.app.state.model.transcribe
    running = [0]
    max_running = [0]

    def slow(audio, **kw):
        running[0] += 1
        max_running[0] = max(max_running[0], running[0])
        entered.set()
        try:
            assert release.wait(3)
            return original(audio, **kw)
        finally:
            running[0] -= 1

    monkeypatch.setattr(service.app.state.model, "transcribe", slow)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(c.post, "/transcribe", content=wav())
        try:
            assert entered.wait(3)
            second = pool.submit(c.post, "/transcribe", content=wav())
            assert c.get("/health").status_code == 200
        finally:
            release.set()
        assert first.result(timeout=3).status_code == 200
        assert second.result(timeout=3).status_code == 200
    assert max_running[0] == 1


@pytest.mark.parametrize("fmt,codec", [("webm", "libopus"), ("ogg", "libopus"), ("mp4", "aac"), ("adts", "aac")])
def test_browser_audio_formats(client, fmt, codec):
    import av

    target = io.BytesIO()
    with av.open(target, "w", format=fmt) as out:
        stream = out.add_stream(codec, rate=48000)
        stream.layout = "mono"
        frame = av.AudioFrame.from_ndarray(np.zeros((1, 48000), dtype=np.int16), format="s16", layout="mono")
        frame.sample_rate = 48000
        for packet in stream.encode(frame):
            out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    response = client[0].post("/transcribe", content=target.getvalue())
    assert response.status_code == 200
    assert client[1][-1][0].dtype == np.float32
    assert client[1][-1][0].ndim == 1
    # AAC は符号化時のパディングを含む。
    assert 950 <= response.json()["duration_ms"] <= 1100


def test_decode_aborts_before_reading_all_frames(client, monkeypatch):
    original = service.av.AudioResampler
    decoded_samples = []

    class CountingResampler:
        def __init__(self, **kwargs):
            self.resampler = original(**kwargs)

        def resample(self, frame):
            if frame is not None:
                decoded_samples.append(frame.samples)
            return self.resampler.resample(frame)

    monkeypatch.setattr(service.av, "AudioResampler", CountingResampler)
    c, calls = client
    response = c.post("/transcribe", content=wav(40))
    assert response.status_code == 413
    assert response.json() == {"detail": "too_long"}
    assert 31 * 16000 < sum(decoded_samples) < 40 * 16000
    assert len(calls) == 1  # Only model warmup, no inference for rejected audio.
