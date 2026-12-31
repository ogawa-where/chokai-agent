"""プランの体験の地点から区間ごとの道順と移動時間を組み立てる。

- 点は snapshot の体験とお昼の場所（point あり）。場所なしの昼と自由時間は飛ばす
- 順は開始時刻、同時刻なら order_in_slot
- 出発点があれば no=0 として先頭に足す
- 連続する2点ごとに OSRM に1回問い合わせる（区間は同時に問い合わせ、最悪でもタイムアウト1回分。
  画面は 10 秒で諦めるので、それより先に答える）。100m 未満は同じ場所として区間を作らない
- 取れなかった区間は入れず `error`／`error_code` を立てる。例外は投げない
- OSRM は点を最寄りの道路に寄せる（上限なし）。寄せた距離（`waypoints[i].distance`）が出発点で
  1,000 m・体験の地点で 300 m を超えたら、自信ありげな誤った線と時間を出さない

`route_for_snapshot` は `POST /route` の本体：本人の会話の snapshot の点だけを使い（任意の点は
受けない）、出発点の座標ごと events に1件残す。`origin_candidates` は「道の駅を選ぶ」の候補。

経路取得は表示用。計画の計算と検査には前計算の travel_times.json を使う。
"""

from __future__ import annotations

import asyncio
import logging
import math
from typing import Any, Literal

from pydantic import ValidationError

from app.catalog.activity_store import get_planning_data
from app.clients import osrm_client
from app.crud.repos import Repos, UserRow
from app.schemas.plan import PlanPayload
from app.schemas.route import LatLon, RouteLeg, RouteOriginItem, RoutePayload
from app.usecases.i18n import t
from app.usecases.planning.core.origin import return_point
from app.usecases.records.conversations import ConversationNotFound, SnapshotNotFound, get_own_snapshot

logger = logging.getLogger(__name__)

SAME_PLACE_M = 100
# 直線で 8 km を超える徒歩の区間に注記する
WALK_LONG_M = 8000
ORIGIN_SNAP_MAX_M = 1_000  # 出発点から寄せた道路までの上限（海・東京などの誤った出発点を拒む）
STOP_SNAP_MAX_M = 300  # 体験の地点から寄せた道路までの上限
_EARTH_R_M = 6_371_000.0


def route_error(code: str, lang: str = "ja") -> str:
    """error_code（origin_far・stop_far・partial・failed・disabled・unroutable）の文。"""
    return t(f"route.{code}", lang)


def _err(legs: list[RouteLeg], origin: LatLon | None, code: str, lang: str) -> RoutePayload:
    return RoutePayload(legs=legs, origin=origin, error=route_error(code, lang), error_code=code)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """2点間の大円距離（m）。"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * _EARTH_R_M * math.asin(math.sqrt(a))


def stops_from_payload(payload: PlanPayload) -> list[tuple[int, float, float]]:
    """プランの体験の地点を (no, lat, lon) の列にする。出発点（no=0）は含めない。"""
    slots = [s for s in payload.slots if s.kind in ("activity", "lunch") and s.point is not None]
    slots.sort(key=lambda s: (tuple(map(int, s.start.split(":"))), s.order_in_slot))
    return [(s.no, s.point.lat, s.point.lon) for s in slots]


async def build_route(
    payload: PlanPayload,
    origin: LatLon | None,
    settings: Any,
    *,
    profile: Literal["driving", "foot"] = "driving",
    transport: Any = None,
    destination: LatLon | None = None,
    lang: str = "ja",
) -> RoutePayload:
    """出発点（あれば）と体験の地点を順につないだ区間を返す。例外は投げない。

    区間は `asyncio.gather` で同時に問い合わせ、並びは元の順のまま。1区間の失敗はその区間だけ落とす。
    error の決め方（`error_code`）:
    - 出発点が道路から 1,000 m 超 → 区間はすべて出さず origin_far
    - 体験の地点が道路から 300 m 超 → その区間を出さず stop_far
    - それ以外で一部が取れない → partial／1区間も取れない → failed（全部 code != Ok なら unroutable）
    - `osrm_enabled=False` → 問い合わせず disabled
    """
    if not getattr(settings, "osrm_enabled", True):
        return _err([], origin, "disabled", lang)
    seq: list[tuple[int, float, float]] = []
    if origin is not None:
        seq.append((0, origin.lat, origin.lon))
    seq += stops_from_payload(payload)
    if destination is not None and seq:
        seq.append((100, destination.lat, destination.lon))

    pairs = [
        (a, b)
        for a, b in zip(seq, seq[1:])
        if haversine_m(a[1], a[2], b[1], b[2]) >= SAME_PLACE_M  # 同じ場所（丸池様とサケ採捕場など）は線を引かない
    ]
    results = await asyncio.gather(*(_fetch_leg(a, b, settings, transport, profile) for a, b in pairs))

    def finish(result: RoutePayload) -> RoutePayload:
        # 注記は線を出した長い区間があるときだけ（線が1本も無いと誤りの行と2行になる）。
        drawn = {(leg.from_no, leg.to_no) for leg in result.legs}
        long_drawn = any((a[0], b[0]) in drawn and haversine_m(a[1], a[2], b[1], b[2]) > WALK_LONG_M for a, b in pairs)
        result.warnings = (
            ["walk_long"]
            if profile == "foot" and long_drawn and payload.plan_state.conditions.has_car.value is not False
            else []
        )
        return result

    legs = [leg for leg, _ in results if leg is not None]
    outcomes = [why for _, why in results]
    if "origin_far" in outcomes:
        return finish(_err([], origin, "origin_far", lang))
    if "destination_far" in outcomes:
        return finish(_err(legs, origin, "partial", lang))
    if "stop_far" in outcomes:
        return finish(_err(legs, origin, "stop_far", lang))
    if all(why == "ok" for why in outcomes):
        return finish(RoutePayload(legs=legs, origin=origin))
    if legs:
        return finish(_err(legs, origin, "partial", lang))
    if all(why == "not_ok" for why in outcomes):
        return finish(_err([], origin, "unroutable", lang))
    return finish(_err([], origin, "failed", lang))


async def _fetch_leg(
    a: tuple[int, float, float],
    b: tuple[int, float, float],
    settings: Any,
    transport: Any,
    profile: Literal["driving", "foot"] = "driving",
) -> tuple[RouteLeg | None, str]:
    """1区間を問い合わせ、(区間, 結果) を返す。結果は ok・not_ok・failed・origin_far・stop_far。"""
    (a_no, a_lat, a_lon), (b_no, b_lat, b_lon) = a, b
    try:
        body, why = await osrm_client.route_with_reason(
            [(a_lat, a_lon), (b_lat, b_lon)], settings=settings, profile=profile, transport=transport
        )
        if body is None:
            return None, "not_ok" if why == "not_ok" else "failed"
        d_from, d_to = (float(w.get("distance", 0.0)) for w in body["waypoints"][:2])
        if a_no == 0 and d_from > ORIGIN_SNAP_MAX_M:
            logger.info("route origin %.0f m from the road: rejected", d_from)
            return None, "origin_far"
        if b_no == 100 and d_to > ORIGIN_SNAP_MAX_M:
            return None, "destination_far"
        if (a_no != 0 and d_from > STOP_SNAP_MAX_M) or (b_no != 100 and d_to > STOP_SNAP_MAX_M):
            logger.info("route leg %s->%s stop far from the road (%.0f m, %.0f m)", a_no, b_no, d_from, d_to)
            return None, "stop_far"
        return _leg(a_no, b_no, body, profile=profile), "ok"
    except Exception as e:  # noqa: BLE001 - 応答の形が想定外でもプランは止めない
        logger.warning("route leg %s->%s failed: %s", a_no, b_no, e)
        return None, "failed"


def _leg(from_no: int, to_no: int, body: dict, *, profile: Literal["driving", "foot"] = "driving") -> RouteLeg:
    r = body["routes"][0]
    return RouteLeg(
        profile=profile,
        from_no=from_no,
        to_no=to_no,
        geometry=r["geometry"],
        distance_m=round(r["distance"]),
        duration_s=round(r["duration"]),
    )


async def _snapshot_for_route(repos: Repos, user: UserRow, conversation_id: int, snapshot_id: int):
    """道順の元の snapshot。本人の会話のものに加え、会話を削除したあとも、本人の（削除していない）マイプランに載る snapshot は通す。"""
    try:
        return await get_own_snapshot(repos, user, conversation_id, snapshot_id)
    except ConversationNotFound:
        conv = await repos.get_conversation(conversation_id)
        if conv is None or conv.user_id != user.id or conv.deleted_at is None:
            raise
        snap = await repos.get_snapshot(snapshot_id)
        if snap is None or snap.conversation_id != conv.id:
            raise SnapshotNotFound(snapshot_id) from None
        if not any(row.snapshot_id == snapshot_id for row in await repos.list_saved(user.id)):
            raise
        return snap


async def route_for_snapshot(
    repos: Repos,
    user: UserRow,
    conversation_id: int,
    snapshot_id: int,
    origin: LatLon | None,
    settings: Any,
    *,
    profile: Literal["driving", "foot"] = "driving",
    trigger: Literal["auto", "user"] = "user",
    origin_mode: str | None = None,
    origin_ref: str | None = None,
    destination: LatLon | None = None,
    destination_mode: str | None = None,
    destination_ref: str | None = None,
    lang: str = "ja",
) -> RoutePayload:
    """本人の会話の snapshot のプランから道順を組む。OSRM の失敗は例外にせず error に書く。

    - 会話が無い・他人のもの → ConversationNotFound／snapshot がその会話のものでない → SnapshotNotFound
    - 点は snapshot の payload の体験だけ（要求の本文から任意の点は受けない）
    - `osrm_enabled=False` は問い合わせず legs=[]・error「ルート検索は使えません」
    - payload が読めない・status が ok でない → 問い合わせず legs=[]・error「このプランの道順は出せません」
    - events に kind="route" を1件（出発点の座標・選び方 origin_mode（here|tap|station）・候補の id
      origin_ref・error_code を残す）。書けなくても道順は返す
    """
    snap = await _snapshot_for_route(repos, user, conversation_id, snapshot_id)
    try:
        payload: PlanPayload | None = PlanPayload.model_validate(snap.payload)
    except ValidationError as e:
        logger.warning("snapshot %s の payload が読めない: %s", snap.id, e)
        payload = None
    if payload is not None:
        state = payload.plan_state
        if origin is None and state.origin:
            origin = LatLon(lat=state.origin.lat, lon=state.origin.lon)
        point = return_point(state)
        if destination is None and point and origin is not None:
            destination = LatLon(lat=point.lat, lon=point.lon)
    if payload is None or payload.status != "ok":
        result = _err([], origin, "unroutable", lang)
    elif not getattr(settings, "osrm_enabled", True):
        result = _err([], origin, "disabled", lang)
    else:
        # 既定の車は既存の呼び出し方を維持する
        result = await build_route(
            payload,
            origin,
            settings,
            lang=lang,
            **({"destination": destination} if destination else {}),
            **({"profile": profile} if profile != "driving" else {}),
        )
    data = {
        "snapshot_id": snap.id,
        "profile": profile,
        "trigger": trigger,
        # 個人を特定できる位置を残さない：記録の座標は小数2桁（約1km）に丸める。
        # 道順の計算は丸める前の座標で行う。道の駅（station）は公共の場所なので丸めても困らない
        "origin": ({"lat": round(origin.lat, 2), "lon": round(origin.lon, 2)} if origin is not None else None),
        "origin_mode": origin_mode,
        "origin_ref": origin_ref,
        "legs": len(result.legs),
        # 到着地を画面で選んだときだけ（無い要求の記録は今までと同じ形）
        **(
            {
                "destination": {"lat": round(destination.lat, 2), "lon": round(destination.lon, 2)},
                "destination_mode": destination_mode,
                "destination_ref": destination_ref,
            }
            if destination
            else {}
        ),
        "error": result.error,
        "error_code": result.error_code,
    }
    try:
        # 同じ会話の events で自動要求の重複を抑える
        duplicate = (
            trigger == "auto"
            and origin is None
            and any(
                e.conversation_id == snap.conversation_id
                and e.kind == "route"
                and e.data.get("snapshot_id") == snap.id
                and e.data.get("profile") == profile
                and e.data.get("trigger") == "auto"
                and e.data.get("origin") is None
                and e.data.get("destination") == data["destination"]
                for e in await repos.list_events(user.id)
            )
        )
        if not duplicate:
            await repos.add_event(user.id, snap.conversation_id, "route", data)
    except Exception as e:  # noqa: BLE001 - 記録の失敗で道順を止めない
        logger.warning("events（route）の書き込みに失敗: %s", e)
    return result


def origin_candidates(settings: Any = None, lang: str = "ja") -> list[RouteOriginItem]:
    """出発点の候補（route_origins.json。起動時に検査済み）。先頭が実験会場の道の駅おおうち「ぽぽろっこ」。"""
    return [
        RouteOriginItem(
            id=o.id,
            label=o.display_name(lang),
            lat=o.lat,
            lon=o.lon,
            kind=o.kind,
            aliases=list(o.aliases),
            name_en=o.name_en,
        )
        for o in get_planning_data(settings).origins
    ]
