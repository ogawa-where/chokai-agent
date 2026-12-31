"""GET /health — 死活＋インデックス状態＋vLLM 疎通＋データの鮮度（routers層）。"""

from __future__ import annotations

import asyncio
import logging
from time import monotonic as _monotonic

from fastapi import APIRouter, Response, status

from app.core import startup
from app.core.settings import get_settings
from app.schemas.health import HealthResponse
from app.usecases.backends.llm_pool import (  # probe_vllm はテストがこのモジュール上で差し替える
    endpoint_profile,
    pool,
    probe_vllm,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])

# /health は認証なしで、呼ぶたびに vLLM を確認すると 1 回あたり最大 3 秒かかる。結果を数秒だけ使い回し、同時に来た確認は 1 本にまとめる。
# docker の healthcheck は 15 秒おき・疎通の確認は 3 秒までなので、この幅なら取りこぼさない。
PROBE_TTL_SECONDS = 8.0
_probe_done: dict[tuple[str, str], tuple[float, dict]] = {}
_probe_running: dict[tuple[str, str], asyncio.Task[dict]] = {}


def reset_probe_cache() -> None:
    """使い回している確認の結果を捨てる（試験用）。"""
    _probe_done.clear()
    _probe_running.clear()


async def probe_cached(base_url: str, model: str) -> dict:
    """probe_vllm の結果を PROBE_TTL_SECONDS だけ使い回す。確認中の呼び出しは同じ 1 本を待つ（待つ側が取り消されても確認は続く）。"""
    key = (base_url, model)
    done = _probe_done.get(key)
    if done is not None and _monotonic() - done[0] < PROBE_TTL_SECONDS:
        return done[1]
    task = _probe_running.get(key)
    if task is None:
        task = asyncio.ensure_future(_probe_and_store(key))
        _probe_running[key] = task
    return await asyncio.shield(task)


async def _probe_and_store(key: tuple[str, str]) -> dict:
    try:
        result = await probe_vllm(*key)
        _probe_done[key] = (_monotonic(), result)
        return result
    finally:
        _probe_running.pop(key, None)


@router.get(
    "/health",
    response_model=HealthResponse,
    response_model_exclude_unset=True,
    responses={
        503: {
            "model": HealthResponse,
            "description": "vLLM に届かない・インデックス未構築。本文は 200 と同じ形（status は degraded）",
        }
    },
    operation_id="get_health",
    summary="死活と知識インデックス・vLLM の状態を確かめる",
)
async def health(response: Response) -> dict:
    settings = get_settings()
    ready = startup.is_knowledge_store_ready()
    index: dict = {"ready": ready}
    if ready:
        store = startup.get_knowledge_store()
        index.update(
            chunks=len(store.chunks),
            sections=len(store.sections),
            indexed=store.is_indexed,
            device=settings.embed_device,
            rerank=settings.rerank_enabled,
        )
    llm = await probe_cached(str(pool.pick(settings)), endpoint_profile(settings)[2])
    ok = ready and llm["reachable"]
    if not ok:  # vLLM 不達ならヘルスは 503
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ok" if ok else "degraded", "index": index, "llm": llm, "data": data_section()}


def data_section() -> dict:
    """体験データの鮮度（有効期限・年の期間が切れた／60日以内に切れる体験の ID）。死活には影響させない。

    計算は1日1回（catalog 層が日付ごとにキャッシュ）なので /health は軽いまま。
    """
    try:
        f = startup.data_freshness()
    except Exception as exc:  # noqa: BLE001 - 起動時の検査で止まるはずなので、ここでは要約だけ返す
        logger.warning("データの鮮度を判定できない: %s", exc)
        return {"error": type(exc).__name__}
    return {"expiring_soon": f.ids("expiring_soon"), "expired": f.ids("expired"), "checked_at": f.checked_at}
