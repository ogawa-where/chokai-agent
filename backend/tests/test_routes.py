"""ルート検索（OSRM）のクライアントと区間の組み立て（設計書 §6.2・§6.4、計画5 Task 2）。

OSRM の応答は `tests/fixtures/osrm/` に固定し、`httpx.MockTransport` で返す（ネットワークを使わない）。
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.core.settings import Settings
from app.crud import osrm_client
from app.schemas.plan import PlanPayload, PlanState, Point, Slot
from app.schemas.route import LatLon, RouteLeg, RoutePayload, RouteRequest
from app.usecases import routes

FIX = Path(__file__).parent / "fixtures" / "osrm"
OK = json.loads((FIX / "route_ok.json").read_text(encoding="utf-8"))
NOROUTE = json.loads((FIX / "route_noroute.json").read_text(encoding="utf-8"))
PARTIAL = "一部の区間の経路を取得できませんでした"

# 実在の地点（chokai_knowledge/data/site_geo.json）
MOTOTAKI = (39.167419, 139.948372)  # 元滝伏流水（駐車場）
HOKODATE = (39.122479, 139.990725)  # 鉾立（象潟口5合目）
MARUIKE = (39.0700, 139.8800)
SAKE = (39.0705, 139.8803)  # MARUIKE から約60m（丸池様とサケ採捕場のような「同じ場所」）
ORIGIN = LatLon(lat=39.2000, lon=139.9000)


def _settings(**kw) -> Settings:
    return Settings(**{"osrm_base_url": "http://osrm:5000", "osrm_timeout_s": 1.0, "osrm_enabled": True, **kw})


def _coords(url: httpx.URL) -> list[tuple[float, float]]:
    """URL のパスから (lat, lon) の列を取り出す（OSRM は lon,lat;lon,lat）。"""
    tail = url.path.rsplit("/", 1)[-1]
    out = []
    for pair in tail.split(";"):
        lon, lat = pair.split(",")
        out.append((float(lat), float(lon)))
    return out


def _ok_with(duration: float, distance: float) -> dict:
    body = json.loads(json.dumps(OK))
    body["routes"][0]["duration"] = duration
    body["routes"][0]["distance"] = distance
    return body


def _slot(slot, no, *, kind="activity", point=None, order=1, aid=None) -> Slot:
    return Slot(
        slot=slot,
        no=no,
        span=1,
        start="09:00",
        end="11:00",
        order_in_slot=order,
        kind=kind,
        activity_id=aid if aid is not None else (f"A{no}" if kind == "activity" else None),
        title=f"体験{no}",
        point=Point(lat=point[0], lon=point[1], label=f"地点{no}") if point else None,
    )


def _payload(slots: list[Slot]) -> PlanPayload:
    return PlanPayload(status="ok", plan_state=PlanState(), slots=slots)


# ---------------------------------------------------------------------------
# crud/osrm_client.route
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_client_builds_url_and_returns_ok_json():
    seen: list[httpx.URL] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        return httpx.Response(200, json=OK)

    body = await osrm_client.route([MOTOTAKI, HOKODATE], settings=_settings(), transport=httpx.MockTransport(handler))
    assert body is not None and body["code"] == "Ok"
    assert body["routes"][0]["duration"] == 910.1
    (url,) = seen
    assert str(url).startswith("http://osrm:5000/route/v1/driving/139.948372,39.167419;139.990725,39.122479?")
    assert url.params["overview"] == "full"
    assert url.params["geometries"] == "geojson"
    assert url.params["steps"] == "false"


@pytest.mark.asyncio
async def test_client_noroute_is_none():
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=NOROUTE))
    assert await osrm_client.route([MOTOTAKI, HOKODATE], settings=_settings(), transport=transport) is None


@pytest.mark.asyncio
async def test_client_nosegment_400_is_none():
    # 実機で radiuses を付けて海の点を投げたときの応答（HTTP 400）
    body = {"message": "Could not find a matching segment for coordinate 0", "code": "NoSegment"}
    transport = httpx.MockTransport(lambda r: httpx.Response(400, json=body))
    assert await osrm_client.route([MOTOTAKI, HOKODATE], settings=_settings(), transport=transport) is None


@pytest.mark.asyncio
async def test_client_timeout_and_errors_are_none():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    def broken(request):
        return httpx.Response(500, content=b"<html>oops")

    for h in (timeout, broken):
        assert await osrm_client.route([MOTOTAKI, HOKODATE], settings=_settings(), transport=httpx.MockTransport(h)) is None


@pytest.mark.asyncio
async def test_client_disabled_makes_no_request():
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json=OK)

    out = await osrm_client.route(
        [MOTOTAKI, HOKODATE], settings=_settings(osrm_enabled=False), transport=httpx.MockTransport(handler)
    )
    assert out is None and calls == []


# ---------------------------------------------------------------------------
# usecases/routes.stops_from_payload（Review Focus 5）
# ---------------------------------------------------------------------------


def test_stops_skip_lunch_and_free_and_follow_order_in_slot():
    # 入力の並びはわざと崩す：afternoon が先、order_in_slot 2 が 1 より先
    slots = [
        _slot("afternoon", 4, point=(39.04, 139.84), order=2),
        _slot("afternoon", 3, point=(39.03, 139.83), order=1),
        _slot("lunch", 99, kind="lunch_placeholder"),
        _slot("morning", 2, point=(39.02, 139.82), order=2),
        _slot("morning", 1, point=(39.01, 139.81), order=1),
        _slot("afternoon", 5, kind="free"),
        _slot("morning", 6, point=None, order=1, aid="NOPOINT"),  # 点の無い体験も飛ばす
    ]
    stops = routes.stops_from_payload(_payload(slots))
    assert [s[0] for s in stops] == [1, 2, 3, 4]
    assert stops[0] == (1, 39.01, 139.81)


def test_stops_lunch_slot_with_activity_is_kept_between_morning_and_afternoon():
    slots = [
        _slot("afternoon", 3, point=(39.03, 139.83)),
        _slot("lunch", 2, point=(39.02, 139.82)),
        _slot("morning", 1, point=(39.01, 139.81)),
    ]
    assert [s[0] for s in routes.stops_from_payload(_payload(slots))] == [1, 2, 3]


# ---------------------------------------------------------------------------
# usecases/routes.build_route
# ---------------------------------------------------------------------------


def _three_stops() -> PlanPayload:
    return _payload(
        [
            _slot("morning", 1, point=MOTOTAKI),
            _slot("lunch", 2, kind="lunch_placeholder"),
            _slot("afternoon", 2, point=HOKODATE, order=1),
            _slot("afternoon", 3, point=(39.0991, 139.9300), order=2),
        ]
    )


@pytest.mark.asyncio
async def test_build_route_legs_from_origin_and_between_stops():
    calls: list[list[tuple[float, float]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(_coords(request.url))
        n = len(calls)
        return httpx.Response(200, json=_ok_with(duration=600.4 * n, distance=1000.6 * n))

    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=httpx.MockTransport(handler))
    assert isinstance(out, RoutePayload)
    assert out.error is None
    assert [(leg.from_no, leg.to_no) for leg in out.legs] == [(0, 1), (1, 2), (2, 3)]
    assert [leg.duration_s for leg in out.legs] == [600, 1201, 1801]
    assert [leg.distance_m for leg in out.legs] == [1001, 2001, 3002]
    assert out.legs[0].geometry == OK["routes"][0]["geometry"]
    assert out.legs[0].geometry["type"] == "LineString"
    assert out.origin == ORIGIN
    # 1区間につき1回、2点ずつ
    assert calls[0] == [(ORIGIN.lat, ORIGIN.lon), MOTOTAKI]
    assert calls[1] == [MOTOTAKI, HOKODATE]
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_build_route_fixture_duration_is_used():
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=OK))
    out = await routes.build_route(_three_stops(), None, _settings(), transport=transport)
    assert [(leg.from_no, leg.to_no) for leg in out.legs] == [(1, 2), (2, 3)]  # 出発点が無ければ体験どうしだけ
    assert all(leg.duration_s == 910 and leg.distance_m == 13488 for leg in out.legs)
    assert out.origin is None and out.error is None


@pytest.mark.asyncio
async def test_build_route_skips_same_place():  # Review Focus 1
    calls: list[list[tuple[float, float]]] = []

    def handler(request):
        calls.append(_coords(request.url))
        return httpx.Response(200, json=OK)

    payload = _payload(
        [
            _slot("morning", 1, point=MARUIKE, order=1),
            _slot("morning", 2, point=SAKE, order=2),
            _slot("afternoon", 3, point=HOKODATE),
        ]
    )
    out = await routes.build_route(payload, None, _settings(), transport=httpx.MockTransport(handler))
    assert [(leg.from_no, leg.to_no) for leg in out.legs] == [(2, 3)]
    assert calls == [[SAKE, HOKODATE]]
    assert out.error is None


@pytest.mark.asyncio
async def test_build_route_noroute_drops_only_that_leg():  # Review Focus 2
    def handler(request):
        coords = _coords(request.url)
        return httpx.Response(200, json=NOROUTE if coords[0] == MOTOTAKI else OK)

    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=httpx.MockTransport(handler))
    assert [(leg.from_no, leg.to_no) for leg in out.legs] == [(0, 1), (2, 3)]
    assert out.error == PARTIAL


@pytest.mark.asyncio
async def test_build_route_timeout_gives_empty_legs_and_error():
    def handler(request):
        raise httpx.ConnectTimeout("timeout", request=request)

    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=httpx.MockTransport(handler))
    assert out.legs == []
    assert out.error == PARTIAL
    assert out.origin == ORIGIN


@pytest.mark.asyncio
async def test_build_route_disabled_makes_no_request():
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json=OK)

    out = await routes.build_route(
        _three_stops(), ORIGIN, _settings(osrm_enabled=False), transport=httpx.MockTransport(handler)
    )
    assert calls == []
    assert out.legs == [] and out.error == PARTIAL


@pytest.mark.asyncio
async def test_build_route_single_stop_without_origin_has_no_legs():
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json=OK)

    payload = _payload([_slot("morning", 1, point=MOTOTAKI)])
    out = await routes.build_route(payload, None, _settings(), transport=httpx.MockTransport(handler))
    assert out.legs == [] and out.error is None and calls == []


def test_schemas_shape():
    leg = RouteLeg(from_no=0, to_no=1, geometry={"type": "LineString", "coordinates": []}, distance_m=1, duration_s=2)
    assert RoutePayload(legs=[leg], origin=None).error is None
    req = RouteRequest(conversation_id=1, snapshot_id=2)
    assert req.origin is None
    assert RouteRequest(conversation_id=1, snapshot_id=2, origin={"lat": 39.1, "lon": 139.9}).origin == LatLon(
        lat=39.1, lon=139.9
    )


def test_haversine_same_place_threshold():
    assert routes.SAME_PLACE_M == 100
    assert routes.haversine_m(*MARUIKE, *SAKE) < 100
    assert routes.haversine_m(*MOTOTAKI, *HOKODATE) > 5000
