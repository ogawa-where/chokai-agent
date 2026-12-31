"""死活確認（GET /health）の出力（schemas層）。

状態によって出るキーが違う（インデックス未構築・鮮度の判定失敗など）ので、
応答では、実際に入っているキーだけを出す（routers/health.py の response_model_exclude_unset）。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class IndexHealth(BaseModel):
    """知識インデックスの状態。ready が false のときは ready だけ。"""

    ready: bool
    chunks: int | None = None
    sections: int | None = None
    indexed: bool | None = None
    device: str | None = None
    rerank: bool | None = None


class LlmHealth(BaseModel):
    """vLLM の疎通。reachable が false のときは error（例外の型名）が付く。"""

    reachable: bool
    model: str | None = None
    served_models: list[str] | None = None
    model_available: bool | None = None
    error: str | None = None


class DataHealth(BaseModel):
    """体験データの鮮度。判定に失敗したときは error（例外の型名）だけ。"""

    expiring_soon: list[str] | None = None
    expired: list[str] | None = None
    checked_at: str | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    """GET /health の応答。503 のときも本文は同じ形（status は degraded）。"""

    status: Literal["ok", "degraded"]
    index: IndexHealth
    llm: LlmHealth
    data: DataHealth
