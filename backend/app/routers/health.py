"""GET /health — 死活＋インデックス状態＋vLLM 疎通＋データの鮮度（routers層 / 04編 §1）。"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Response, status

from app.core import startup
from app.core.settings import get_settings
from app.usecases.llm_pool import (  # probe_vllm はテストがこのモジュール上で差し替える
    endpoint_profile,
    pool,
    probe_vllm,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get("/health", responses={503: {"description": "vLLM に届かない・インデックス未構築。本文は 200 と同じ形（status は degraded）"}})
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
    llm = await probe_vllm(pool.pick(settings), endpoint_profile(settings)[2])
    ok = ready and llm["reachable"]
    if not ok:  # 04編 §5: vLLM 不達ならヘルスは 503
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
