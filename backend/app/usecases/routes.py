"""プランの体験の地点から区間ごとの道順と移動時間を組み立てる（設計書 §6.2・§6.4）。

- 点は snapshot のプランの体験（`kind == "activity"` かつ `point` あり）だけ。昼の自由時間・空きの枠は飛ばす
- 順は 午前 → 昼 → 午後、同じ枠の中は `order_in_slot`（§6.4「1枠2件は no 順」）
- 出発点があれば no=0 として先頭に足す（§6.3）
- 連続する2点ごとに OSRM に1回問い合わせる。100m 未満は同じ場所として区間を作らない
- 取れなかった区間は入れず `error` を立てる。例外は投げない（§6.2）

移動時間は表示だけに使う。プランの枠の計算・判定・検査はこれを読まない（§6.1）。
"""
from __future__ import annotations

import logging
import math
from typing import Any

from app.crud import osrm_client
from app.schemas.plan import PlanPayload
from app.schemas.route import LatLon, RouteLeg, RoutePayload

logger = logging.getLogger(__name__)

SAME_PLACE_M = 100
PARTIAL_ERROR = "一部の区間の経路を取得できませんでした"
_SLOT_ORDER = {"morning": 0, "lunch": 1, "afternoon": 2}
_EARTH_R_M = 6_371_000.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """2点間の大円距離（m）。"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * _EARTH_R_M * math.asin(math.sqrt(a))


def stops_from_payload(payload: PlanPayload) -> list[tuple[int, float, float]]:
    """プランの体験の地点を (no, lat, lon) の列にする（§6.4）。出発点（no=0）は含めない。"""
    slots = [s for s in payload.slots if s.kind == "activity" and s.point is not None]
    slots.sort(key=lambda s: (_SLOT_ORDER.get(s.slot, 99), s.order_in_slot))
    return [(s.no, s.point.lat, s.point.lon) for s in slots]


async def build_route(
    payload: PlanPayload,
    origin: LatLon | None,
    settings: Any,
    *,
    transport: Any = None,
) -> RoutePayload:
    """出発点（あれば）と体験の地点を順につないだ区間を返す（§6.2・§6.4）。例外は投げない。"""
    seq: list[tuple[int, float, float]] = []
    if origin is not None:
        seq.append((0, origin.lat, origin.lon))
    seq += stops_from_payload(payload)

    legs: list[RouteLeg] = []
    failed = False
    for (a_no, a_lat, a_lon), (b_no, b_lat, b_lon) in zip(seq, seq[1:]):
        if haversine_m(a_lat, a_lon, b_lat, b_lon) < SAME_PLACE_M:
            continue  # 同じ場所（丸池様とサケ採捕場など）は 0 分の線を引かない
        try:
            body = await osrm_client.route(
                [(a_lat, a_lon), (b_lat, b_lon)], settings=settings, transport=transport
            )
            leg = _leg(a_no, b_no, body) if body is not None else None
        except Exception as e:  # noqa: BLE001  応答の形が想定外でもプランは止めない
            logger.warning("route leg %s->%s failed: %s", a_no, b_no, e)
            leg = None
        if leg is None:
            failed = True
            continue
        legs.append(leg)
    return RoutePayload(legs=legs, origin=origin, error=PARTIAL_ERROR if failed else None)


def _leg(from_no: int, to_no: int, body: dict) -> RouteLeg:
    r = body["routes"][0]
    return RouteLeg(
        from_no=from_no,
        to_no=to_no,
        geometry=r["geometry"],
        distance_m=round(r["distance"]),
        duration_s=round(r["duration"]),
    )
