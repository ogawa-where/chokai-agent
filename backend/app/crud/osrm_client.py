"""OSRM（車プロファイル）への経路の問い合わせ（crud層。設計書 §6.2）。

`route()` は (lat, lon) の列を OSRM の `/route/v1/driving/{lon},{lat};…` に投げ、
`code == "Ok"` の JSON をそのまま返す。経路なし（`code != "Ok"`）・タイムアウト・
その他の失敗はすべて None にして例外を投げない（§6.2「失敗したら線を引かず、移動時間も出さない」）。

依存規則: この層は LLM・上位層・Web フレームワークを知らない（httpx のみ）。
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

ROUTE_PARAMS = {"overview": "full", "geometries": "geojson", "steps": "false"}


def route_url(base_url: str, points: list[tuple[float, float]]) -> str:
    """(lat, lon) の列から OSRM の route の URL を作る（OSRM の座標は lon,lat の順）。"""
    coords = ";".join(f"{lon},{lat}" for lat, lon in points)
    return f"{base_url.rstrip('/')}/route/v1/driving/{coords}"


async def route(
    points: list[tuple[float, float]],
    *,
    settings: Any,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict | None:
    """2点以上の (lat, lon) の経路を OSRM に問い合わせる（§6.2）。

    - `settings.osrm_enabled` が False なら問い合わせずに None
    - タイムアウトは `settings.osrm_timeout_s`（既定 5 秒）
    - `code != "Ok"`（NoRoute・NoSegment など。HTTP 400 でも本文の code を見る）・タイムアウト・例外 → None
    - `transport` はテスト用（`httpx.MockTransport`）
    """
    if not getattr(settings, "osrm_enabled", True):
        return None
    if len(points) < 2:
        return None
    url = route_url(settings.osrm_base_url, points)
    try:
        async with httpx.AsyncClient(timeout=settings.osrm_timeout_s, transport=transport) as client:
            resp = await client.get(url, params=ROUTE_PARAMS)
        body = resp.json()
    except Exception as e:  # noqa: BLE001  失敗は例外にしない（§6.2）
        logger.warning("osrm route failed: %s: %s", type(e).__name__, e)
        return None
    if not isinstance(body, dict) or body.get("code") != "Ok" or not body.get("routes"):
        code = body.get("code") if isinstance(body, dict) else None
        logger.warning("osrm route not ok: http=%s code=%s", resp.status_code, code)
        return None
    return body
