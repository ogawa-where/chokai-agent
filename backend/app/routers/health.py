"""GET /health — 死活＋インデックス状態＋vLLM 疎通＋データの鮮度（routers層 / 04編 §1）。"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Response, status

from app.core import startup
from app.core.settings import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


async def probe_vllm(base_url: str, model: str, timeout: float = 3.0) -> dict:
    """vLLM（OpenAI互換）に疎通確認する。モデル名の一致もあわせて見る。"""
    import httpx

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            res = await client.get(f"{base_url.rstrip('/')}/models")
            res.raise_for_status()
            served = [m.get("id") for m in res.json().get("data", [])]
    except Exception as exc:  # noqa: BLE001 - 死活確認なので理由は要約だけ返す
        logger.warning("vLLM 疎通失敗: %s", exc)
        return {"reachable": False, "model": model, "served_models": [], "error": type(exc).__name__}
    return {
        "reachable": True,
        "model": model,
        "served_models": served,
        "model_available": model in served,
    }


@router.get("/health")
async def health(response: Response) -> dict:
    settings = get_settings()
    ready = startup.is_knowledge_store_ready()
    index: dict = {"ready": ready}
    if ready:
        store = startup.get_knowledge_store()
        index.update(
            chunks=len(store.chunks),
            sections=len(store.sections),
            indexed=store._dense_docs is not None,
            device=settings.embed_device,
            rerank=settings.rerank_enabled,
        )
    from app.usecases.llm_pool import endpoint_profile, pool
    llm = await probe_vllm(pool.pick(settings), endpoint_profile(settings)[2])
    ok = ready and llm["reachable"]
    if not ok:  # 04編 §5: vLLM 不達ならヘルスは 503
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ok" if ok else "degraded", "index": index, "llm": llm, "data": data_section()}


def data_section() -> dict:
    """体験データの鮮度（有効期限・年の期間が切れた／60日以内に切れる体験の ID）。死活には影響させない。

    計算は1日1回（crud 層が日付ごとにキャッシュ）なので /health は軽いまま。
    """
    try:
        f = startup.data_freshness()
    except Exception as exc:  # noqa: BLE001 - 起動時の検査で止まるはずなので、ここでは要約だけ返す
        logger.warning("データの鮮度を判定できない: %s", exc)
        return {"error": type(exc).__name__}
    return {"expiring_soon": f.ids("expiring_soon"), "expired": f.ids("expired"), "checked_at": f.checked_at}
