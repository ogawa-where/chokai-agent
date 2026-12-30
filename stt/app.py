"""音声をメモリ内だけで処理する、CPU 専用の文字起こしサービス。"""

import asyncio
import io
import itertools
import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from typing import Literal

import av
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from faster_whisper import WhisperModel
from vocab import build_prompt


class _MemoryAV:
    """PyAV 19 の引数変更を吸収し、外部参照する形式・プロトコルを禁止する。

    av.open 自体は変更しない。BytesIO の入力だけを許可する。
    """

    def __getattr__(self, name):
        return getattr(av, name)

    def open(self, source, **kwargs):
        if not isinstance(source, io.BytesIO):
            raise ValueError("memory input required")
        if int(av.__version__.split(".")[0]) >= 19:
            kwargs.pop("metadata_errors", None)
        kwargs["options"] = {
            "format_whitelist": "wav,ogg,mov,matroska,webm,aac",
            "protocol_whitelist": "pipe",
        }
        return av.open(source, **kwargs)


def decode_audio(source: io.BytesIO):
    """16 kHz mono float32 に逐次変換し、上限を超えた時点で中断する。"""
    limit = (float(os.getenv("STT_MAX_SECONDS", "30")) + 1) * 16000
    resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
    chunks = []
    samples = 0
    with _MemoryAV().open(source, mode="r", metadata_errors="ignore") as container:
        for frame in itertools.chain(container.decode(audio=0), [None]):
            if frame is not None:
                frame.pts = None
            for converted in resampler.resample(frame):
                samples += converted.samples
                if samples > limit:
                    raise HTTPException(413, "too_long")
                chunks.append(converted.to_ndarray().reshape(-1))
    return np.concatenate(chunks) if chunks else np.empty(0, dtype=np.float32)


logger = logging.getLogger(__name__)


def create_model():
    """モデル生成の差し替え口。重みはローカルキャッシュだけから読む。"""
    return WhisperModel(
        os.getenv("STT_MODEL", "Systran/faster-whisper-medium"),
        device="cpu",
        compute_type=os.getenv("STT_COMPUTE_TYPE", "int8"),
        cpu_threads=int(os.getenv("STT_CPU_THREADS", "8")),
        local_files_only=True,
    )


def options(lang):
    return dict(
        language=None if lang == "auto" else lang,
        vad_filter=True,
        beam_size=int(os.getenv("STT_BEAM_SIZE", "1")),
        condition_on_previous_text=False,
        initial_prompt=build_prompt(lang) if os.getenv("STT_USE_PROMPT", "1") == "1" else None,
    )


@asynccontextmanager
async def lifespan(app):
    app.state.model = None
    app.state.lock = threading.Lock()

    def load():
        model = create_model()
        warmup_options = {**options("ja"), "vad_filter": False}
        segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), **warmup_options)
        list(segments)  # 遅延評価も済ませてから利用可能にする
        return model

    app.state.model = await asyncio.to_thread(load)
    logger.info("STT loaded model=%s", os.getenv("STT_MODEL", "Systran/faster-whisper-medium"))
    try:
        yield
    finally:
        app.state.model = None


app = FastAPI(lifespan=lifespan)
app.state.model = None


@app.get("/health")
async def health():
    if app.state.model is None:
        raise HTTPException(503, "loading")
    return {"ok": True, "model": os.getenv("STT_MODEL", "Systran/faster-whisper-medium")}


@app.post("/transcribe")
async def transcribe(request: Request, lang: Literal["ja", "en", "auto"] = "ja"):
    if app.state.model is None:
        raise HTTPException(503, "loading")
    body = await request.body()

    def run():
        # ロックをワーカー内で保持するため、切断・キャンセル後も推論が重ならない。
        with app.state.lock:
            started = time.monotonic()
            try:
                audio = decode_audio(io.BytesIO(body)) if body else None
                if audio is None or not len(audio):
                    raise ValueError("empty")
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(400, "decode_failed") from None
            seconds = len(audio) / 16000
            segments, info = app.state.model.transcribe(audio, **options(lang))
            parts = [s.text.strip() for s in segments if s.text.strip()]
            language = info.language
            text = ("" if (language if lang == "auto" else lang) == "ja" else " ").join(parts)
            elapsed = int((time.monotonic() - started) * 1000)
            logger.info("STT duration_ms=%d processing_ms=%d", int(seconds * 1000), elapsed)
            return dict(text=text, language=language, duration_ms=int(seconds * 1000), processing_ms=elapsed)

    return await asyncio.to_thread(run)
