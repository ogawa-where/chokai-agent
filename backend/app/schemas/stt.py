"""音声入力（POST /stt）の出力（schemas層）。"""

from __future__ import annotations

from pydantic import BaseModel


class SttResponse(BaseModel):
    text: str
    language: str
    duration_ms: int
