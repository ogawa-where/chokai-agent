"""音声の中継と利用制限。音声・文字起こし本文は保存しない。"""

import logging
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from typing import Literal

import httpx

from app.core.errors import ChokaiError
from app.crud.repos import Repos, UserRow

logger = logging.getLogger(__name__)
MAX_BYTES = 2 * 1024 * 1024
# 音声認識サービスの応答待ち（秒）
STT_TIMEOUT_S = 60


VoiceKey = Literal["too_many", "unavailable", "failed", "too_long", "too_large"]


class VoiceError(ChokaiError):
    """音声入力の失敗（key は too_many・unavailable・failed・too_long・too_large。HTTP の状態への対応は routers/_errors.py）。"""

    def __init__(self, key: VoiceKey) -> None:
        self.key: VoiceKey = key
        super().__init__(key)


class VoiceLimiter:
    """利用者ごとの直近60秒・同時実行を、本文を持たずに管理する。"""

    def __init__(self) -> None:
        self.history: dict[int, deque[float]] = {}
        self.active: set[int] = set()
        self.lock = Lock()

    @contextmanager
    def acquire(self, user_id: int) -> Iterator[None]:
        with self.lock:
            now = time.monotonic()
            # 長く使われていない利用者の情報も破棄する。
            for uid in list(self.history):
                q = self.history[uid]
                while q and q[0] <= now - 60:
                    q.popleft()
                if not q and uid not in self.active:
                    del self.history[uid]
            q = self.history.setdefault(user_id, deque())
            if user_id in self.active or len(q) >= 10:
                raise VoiceError("too_many")
            q.append(now)
            self.active.add(user_id)
        try:
            yield
        finally:
            with self.lock:
                self.active.discard(user_id)


async def forward_audio(url: str, body: bytes, content_type: str, lang: str) -> httpx.Response:
    """信頼したローカルサービスへ、ディスクを介さず中継する。"""
    async with httpx.AsyncClient(timeout=STT_TIMEOUT_S, trust_env=False) as client:
        return await client.post(
            url.rstrip("/") + "/transcribe", params={"lang": lang}, content=body, headers={"Content-Type": content_type}
        )


async def transcribe(
    repos: Repos, user: UserRow, url: str | None, body: bytes, content_type: str, lang: str, started: float
) -> dict:
    if not url:
        raise VoiceError("unavailable")
    try:
        response = await forward_audio(url, body, content_type, lang)
    except httpx.RequestError:
        raise VoiceError("unavailable") from None
    if response.status_code == 400:
        raise VoiceError("failed")
    if response.status_code == 413:
        raise VoiceError("too_long")
    if response.status_code != 200:
        raise VoiceError("unavailable")
    try:
        data = response.json()
        text, language, duration = data["text"], data["language"], data["duration_ms"]
        if not isinstance(text, str) or not isinstance(language, str) or not isinstance(duration, int) or duration < 0:
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        raise VoiceError("unavailable") from None
    try:
        await repos.add_event(
            user.id,
            None,
            "voice_input",
            {
                "duration_s": round(duration / 1000, 1),
                "chars": len(text),
                "lang": language,
                "latency_ms": int((time.monotonic() - started) * 1000),
            },
        )
    except Exception:  # noqa: BLE001 - 統計イベントの保存失敗は記録して続ける
        # 例外本文にも機密情報が入り得るので出さない。
        logger.warning("音声入力の統計イベントを保存できませんでした")
    return dict(text=text, language=language, duration_ms=duration)
