"""ルート検索（OSRM）のクライアントと区間の組み立て（設計書 §6.2・§6.4、計画5 Task 2）。

OSRM の応答は `tests/fixtures/osrm/` に固定し、`httpx.MockTransport` で返す（ネットワークを使わない）。
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.clients import osrm_client
from app.core.settings import Settings
from app.schemas.plan import PlanPayload, PlanState, Point, Slot
from app.schemas.route import LatLon, RouteLeg, RoutePayload, RouteRequest
from app.usecases import routes

FIX = Path(__file__).parent / "fixtures" / "osrm"
OK = json.loads((FIX / "route_ok.json").read_text(encoding="utf-8"))
NOROUTE = json.loads((FIX / "route_noroute.json").read_text(encoding="utf-8"))
PARTIAL = "一部の区間の経路を取得できませんでした"
FAILED = "経路を取得できませんでした"
ORIGIN_FAR = "出発点が道路から離れすぎています。道路の近くを選んでください"
STOP_FAR = "一部の体験の地点が道路から離れています"
UNROUTABLE = "このプランの道順は出せません"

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
        start=f"{dict(morning=9,lunch=12,afternoon=13)[slot]+order-1}:00",
        end=f"{dict(morning=9,lunch=12,afternoon=13)[slot]+order}:00",
        order_in_slot=order,
        kind=kind,
        activity_id=aid if aid is not None else (f"A{no}" if kind == "activity" else None),
        title=f"体験{no}",
        point=Point(lat=point[0], lon=point[1], label=f"地点{no}") if point else None,
    )


def _payload(slots: list[Slot]) -> PlanPayload:
    return PlanPayload(status="ok", plan_state=PlanState(), slots=slots)


# ---------------------------------------------------------------------------
# clients/osrm_client.route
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
    assert [s[0] for s in stops] == [1, 3, 4, 5]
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
    assert out.error == PARTIAL and out.error_code == "partial"


@pytest.mark.asyncio
async def test_build_route_timeout_gives_empty_legs_and_error():
    def handler(request):
        raise httpx.ConnectTimeout("timeout", request=request)

    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=httpx.MockTransport(handler))
    assert out.legs == []
    # 全部の区間が取れなければ「一部」ではない（最終レビュー Minor #1）
    assert out.error == FAILED and out.error_code == "failed"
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
    assert out.legs == [] and out.error == "ルート検索は使えません" and out.error_code == "disabled"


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


# ---------------------------------------------------------------------------
# POST /route・GET /route/origins（計画5 Task 3。設計書 §6.3・§4.2）
# ---------------------------------------------------------------------------
import asyncio
import shutil

from fastapi.testclient import TestClient

from app.catalog.activity_store import DataIntegrityError, load_planning_data
from app.core.settings import get_settings
from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import route as route_router

DISABLED = "ルート検索は使えません"
TOHOKU = {"lat": (37.5, 41.5), "lon": (138.5, 142.5)}


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def mrepos():
    r = MemoryRepos()
    set_repos(r)
    yield r
    set_repos(None)


@pytest.fixture
def api(mrepos):
    client = TestClient(create_app())
    client.app_repos = mrepos  # 利用者の id を引くため
    return client


@pytest.fixture
def osrm_calls(monkeypatch):
    """`routes.build_route` に MockTransport を差し込む（本番コードに試験用の口は作らない）。設定は有効な OSRM。"""
    calls: list[list[tuple[float, float]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(_coords(request.url))
        return httpx.Response(200, json=_ok_with(duration=600.0, distance=1000.0))

    real = routes.build_route

    async def with_mock(payload, origin, settings, *, transport=None, lang="ja", **kwargs):
        return await real(payload, origin, settings, transport=httpx.MockTransport(handler), lang=lang, **kwargs)

    monkeypatch.setattr(routes, "build_route", with_mock)
    box = {"settings": _settings()}
    monkeypatch.setattr(route_router, "get_settings", lambda: box["settings"])
    calls_box = {"calls": calls, "box": box}
    return calls_box


def _login(api, name="はるか") -> str:
    res = api.post("/auth/register", json={"display_name": name})
    assert res.status_code == 201, res.text
    # 新規の互換フィールドにはランダムIDではなく名前の照合キーが入る。
    from app.usecases.accounts import name_key
    assert res.json()["login_id"] == name_key(name)
    return res.json()["login_id"]


def _conv_with_snapshot(repos, user_id: int) -> tuple[int, int]:
    conv = _run(repos.create_conversation(user_id, "テスト"))
    snap = _run(repos.add_snapshot(conv.id, _three_stops().model_dump(mode="json"), {}, None, "chat", None))
    return conv.id, snap.id


def _me(api) -> int:
    login_id = api.get("/auth/me").json()["login_id"]
    return _run(api.app_repos.get_user_by_login(login_id)).id


def test_post_route_rejects_arbitrary_points(api, mrepos):
    """任意の点は受けない（知らない項目は 422。以前は黙って無視していた。Review Focus 3）。"""
    _login(api)
    conv_id, snap_id = _conv_with_snapshot(mrepos, _me(api))
    res = api.post("/route", json={"conversation_id": conv_id, "snapshot_id": snap_id, "points": [[1.0, 2.0]]})
    assert res.status_code == 422
    assert res.json()["code"] == "validation_error"


def test_post_route_happy_path_uses_only_the_snapshot_points_and_records_origin(api, mrepos, osrm_calls):
    _login(api)
    conv_id, snap_id = _conv_with_snapshot(mrepos, _me(api))
    body = {"conversation_id": conv_id, "snapshot_id": snap_id, "origin": {"lat": ORIGIN.lat, "lon": ORIGIN.lon}}
    res = api.post("/route", json=body)
    assert res.status_code == 200, res.text
    out = res.json()
    assert [(l["from_no"], l["to_no"]) for l in out["legs"]] == [(0, 1), (1, 2), (2, 3)]
    assert out["error"] is None and out["origin"] == {"lat": ORIGIN.lat, "lon": ORIGIN.lon}
    calls = osrm_calls["calls"]
    assert calls[0] == [(ORIGIN.lat, ORIGIN.lon), MOTOTAKI]
    assert {p for c in calls for p in c} == {(ORIGIN.lat, ORIGIN.lon), MOTOTAKI, HOKODATE, (39.0991, 139.9300)}
    events = [e for e in mrepos._events if e.kind == "route"]
    assert len(events) == 1
    ev = events[0]
    assert ev.conversation_id == conv_id
    assert ev.data == {"snapshot_id": snap_id, "origin": {"lat": ORIGIN.lat, "lon": ORIGIN.lon},
                          "origin_mode": None, "origin_ref": None,
                          "legs": 3, "error": None, "error_code": None,
                          "profile": "driving", "trigger": "user"}


def test_post_route_without_origin_records_none(api, mrepos, osrm_calls):
    _login(api)
    conv_id, snap_id = _conv_with_snapshot(mrepos, _me(api))
    res = api.post("/route", json={"conversation_id": conv_id, "snapshot_id": snap_id})
    assert res.status_code == 200
    assert [(l["from_no"], l["to_no"]) for l in res.json()["legs"]] == [(1, 2), (2, 3)]
    ev = [e for e in mrepos._events if e.kind == "route"][-1]
    assert ev.data["origin"] is None and ev.data["legs"] == 2


def test_post_route_requires_login(api, mrepos, osrm_calls):
    assert api.post("/route", json={"conversation_id": 1, "snapshot_id": 1}).status_code == 401


def test_post_route_foreign_conversation_is_404(api, mrepos, osrm_calls):
    _login(api, "ほか")
    other_conv, other_snap = _conv_with_snapshot(mrepos, _me(api))
    api.cookies.clear()
    _login(api, "はるか")
    res = api.post("/route", json={"conversation_id": other_conv, "snapshot_id": other_snap})
    assert res.status_code == 404
    assert osrm_calls["calls"] == []
    assert not [e for e in mrepos._events if e.kind == "route"]


def test_post_route_snapshot_of_another_conversation_is_404(api, mrepos, osrm_calls):
    _login(api)
    me = _me(api)
    conv_a, _ = _conv_with_snapshot(mrepos, me)
    _, snap_b = _conv_with_snapshot(mrepos, me)
    assert api.post("/route", json={"conversation_id": conv_a, "snapshot_id": snap_b}).status_code == 404
    assert api.post("/route", json={"conversation_id": conv_a, "snapshot_id": 99999}).status_code == 404
    assert osrm_calls["calls"] == []


def test_post_route_osrm_disabled_is_200_with_the_ruled_error(api, mrepos, osrm_calls):
    osrm_calls["box"]["settings"] = _settings(osrm_enabled=False)
    _login(api)
    conv_id, snap_id = _conv_with_snapshot(mrepos, _me(api))
    res = api.post("/route", json={"conversation_id": conv_id, "snapshot_id": snap_id,
                                   "origin": {"lat": ORIGIN.lat, "lon": ORIGIN.lon}})
    assert res.status_code == 200
    out = res.json()
    assert out["legs"] == [] and out["error"] == DISABLED
    assert osrm_calls["calls"] == []
    ev = [e for e in mrepos._events if e.kind == "route"][-1]
    assert ev.data["error"] == DISABLED and ev.data["legs"] == 0


def test_post_route_event_write_failure_still_200(api, mrepos, osrm_calls, monkeypatch):
    _login(api)
    conv_id, snap_id = _conv_with_snapshot(mrepos, _me(api))

    async def broken(*a, **kw):
        raise RuntimeError("events down")

    monkeypatch.setattr(mrepos, "add_event", broken)
    res = api.post("/route", json={"conversation_id": conv_id, "snapshot_id": snap_id})
    assert res.status_code == 200
    assert len(res.json()["legs"]) == 2


def test_get_route_origins(api, mrepos):
    assert api.get("/route/origins").status_code == 401
    _login(api)
    res = api.get("/route/origins")
    assert res.status_code == 200
    items = res.json()
    assert items[0]["label"].startswith("道の駅おおうち")
    assert items[0]["id"] == "ORG-0006"
    assert items[1]["id"] == "ORG-0001"
    assert items[0]["kind"] == "michinoeki"
    assert len(items) >= 6
    assert len({i["id"] for i in items}) == len(items)
    for i in items:
        assert set(i) == {"id", "label", "lat", "lon", "kind", "name_en", "aliases"}  # 計画40：検索用に name_en・aliases
        assert i["label"].strip()
        assert i["kind"] in ("michinoeki", "facility", "office", "trailhead", "station")
        assert TOHOKU["lat"][0] <= i["lat"] <= TOHOKU["lat"][1]
        assert TOHOKU["lon"][0] <= i["lon"] <= TOHOKU["lon"][1]
    # ぽぽろっこは出典の駐車場の点
    assert (items[0]["lat"], items[0]["lon"]) == (39.4430244, 140.0894962)
    # site_id の点は site_geo.json の点と同じ
    assert (items[1]["lat"], items[1]["lon"]) == (39.220182, 139.900623)


def _copy_origins(tmp_path):
    dst = tmp_path / "data"
    shutil.copytree(get_settings().knowledge_data_dir, dst)
    p = dst / "route_origins.json"
    return dst, p, json.loads(p.read_text(encoding="utf-8"))


def test_origins_outside_tohoku_fail_the_data_check(tmp_path):
    dst, p, data = _copy_origins(tmp_path)
    data["origins"].append({"id": "ORG-X", "label": "東京駅", "kind": "facility",
                            "point": {"lat": 35.681, "lon": 139.767}, "sources": [{"org": "テスト"}]})
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(DataIntegrityError, match="ORG-X"):
        load_planning_data(dst)


def test_origins_unknown_site_id_fails_the_data_check(tmp_path):
    dst, p, data = _copy_origins(tmp_path)
    data["origins"].append({"id": "ORG-Y", "label": "どこか", "kind": "facility", "site_id": "SITE-9999",
                            "sources": []})
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(DataIntegrityError, match="ORG-Y"):
        load_planning_data(dst)


def test_origins_empty_label_fails_the_data_check(tmp_path):
    dst, p, data = _copy_origins(tmp_path)
    data["origins"][0]["label"] = " "
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(DataIntegrityError, match="label"):
        load_planning_data(dst)


# --- 計画5 Task 4：入力の範囲・壊れた snapshot・ok でないプラン（Task 3 レビューの Minor） ---

NO_ROUTE = "このプランの道順は出せません"


@pytest.mark.parametrize("bad", [
    {"lat": 91, "lon": 139.9}, {"lat": -91, "lon": 139.9},
    {"lat": 39.2, "lon": 181}, {"lat": 39.2, "lon": -181},
    {"lat": "NaN", "lon": 139.9}, {"lat": 39.2, "lon": "Infinity"},
])
def test_latlon_rejects_out_of_range_and_nan(bad):
    with pytest.raises(ValueError):
        LatLon.model_validate(bad)


def test_post_route_out_of_range_origin_is_422(api, mrepos, osrm_calls):
    _login(api)
    conv_id, snap_id = _conv_with_snapshot(mrepos, _me(api))
    res = api.post("/route", json={"conversation_id": conv_id, "snapshot_id": snap_id,
                                   "origin": {"lat": 200, "lon": 139.9}})
    assert res.status_code == 422
    assert osrm_calls["calls"] == []


def test_post_route_malformed_snapshot_is_200_with_message(api, mrepos, osrm_calls):
    _login(api)
    conv = _run(mrepos.create_conversation(_me(api), "テスト"))
    snap = _run(mrepos.add_snapshot(conv.id, {"slots": "壊れた"}, {}, None, "chat", None))
    res = api.post("/route", json={"conversation_id": conv.id, "snapshot_id": snap.id})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["legs"] == [] and out["error"] == NO_ROUTE
    assert osrm_calls["calls"] == []


def test_post_route_non_ok_plan_is_200_with_message(api, mrepos, osrm_calls):
    _login(api)
    conv = _run(mrepos.create_conversation(_me(api), "テスト"))
    payload = _three_stops().model_copy(update={"status": "need_date"})
    snap = _run(mrepos.add_snapshot(conv.id, payload.model_dump(mode="json"), {}, None, "chat", None))
    res = api.post("/route", json={"conversation_id": conv.id, "snapshot_id": snap.id,
                                   "origin": {"lat": ORIGIN.lat, "lon": ORIGIN.lon}})
    assert res.status_code == 200
    out = res.json()
    assert out["legs"] == [] and out["error"] == NO_ROUTE
    assert out["origin"] == {"lat": ORIGIN.lat, "lon": ORIGIN.lon}
    assert osrm_calls["calls"] == []


# --- 最終レビューの修正：道路から離れた点・区間の並列取得・全部失敗の文・出発点の選び方（§6.2・§6.3） ---


def _ok_snap(d_from: float, d_to: float, duration: float = 600.0) -> dict:
    """OSRM の waypoints[i].distance（要求の点から道路に寄せた点までの m）を差し替えた Ok の応答。"""
    body = _ok_with(duration=duration, distance=1000.0)
    body["waypoints"][0]["distance"] = d_from
    body["waypoints"][1]["distance"] = d_to
    return body


def test_fixture_waypoints_are_near_the_road():
    # route_ok.json は実機の応答（道路まで 166 m・12 m）。どちらも閾値の内側
    assert [w["distance"] for w in OK["waypoints"]] == pytest.approx([166.006571068, 12.288610962])
    assert all(w["distance"] <= routes.STOP_SNAP_MAX_M for w in OK["waypoints"])


@pytest.mark.asyncio
async def test_build_route_far_origin_drops_every_leg():
    # 実機：海（39.1,139.5）は 31.5 km 先、東京は 141.7 km 先の道路に寄せられて Ok が返る
    def handler(request):
        coords = _coords(request.url)
        if coords[0] == (ORIGIN.lat, ORIGIN.lon):
            return httpx.Response(200, json=_ok_snap(31_500.0, 10.0))
        return httpx.Response(200, json=_ok_snap(10.0, 10.0))

    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=httpx.MockTransport(handler))
    assert out.legs == []
    assert out.error == ORIGIN_FAR and out.error_code == "origin_far"
    assert out.origin == ORIGIN


@pytest.mark.asyncio
async def test_build_route_origin_within_1000m_is_kept():
    def handler(request):
        origin_leg = _coords(request.url)[0] == (ORIGIN.lat, ORIGIN.lon)
        return httpx.Response(200, json=_ok_snap(999.0 if origin_leg else 10.0, 10.0))

    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=httpx.MockTransport(handler))
    assert len(out.legs) == 3 and out.error is None and out.error_code is None


@pytest.mark.asyncio
async def test_build_route_far_stop_omits_only_that_leg():
    far = (39.0991, 139.9300)  # 体験3 の点が道路から 400 m

    def handler(request):
        a, b = _coords(request.url)
        return httpx.Response(200, json=_ok_snap(400.0 if a == far else 10.0, 400.0 if b == far else 10.0))

    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=httpx.MockTransport(handler))
    assert [(leg.from_no, leg.to_no) for leg in out.legs] == [(0, 1), (1, 2)]
    assert out.error == STOP_FAR and out.error_code == "stop_far"


@pytest.mark.asyncio
async def test_build_route_stop_at_300m_is_kept():
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=_ok_snap(300.0, 300.0)))
    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=transport)
    assert len(out.legs) == 3 and out.error is None


@pytest.mark.asyncio
async def test_build_route_every_leg_noroute_is_unroutable():
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=NOROUTE))
    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=transport)
    assert out.legs == []
    assert out.error == UNROUTABLE and out.error_code == "unroutable"


@pytest.mark.asyncio
async def test_build_route_noroute_and_timeout_mixed_is_failed():
    def handler(request):
        if _coords(request.url)[0] == MOTOTAKI:
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json=NOROUTE)

    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=httpx.MockTransport(handler))
    assert out.legs == [] and out.error == FAILED and out.error_code == "failed"


@pytest.mark.asyncio
async def test_build_route_fetches_legs_concurrently_and_keeps_order():
    """区間は同時に問い合わせる（最悪でもタイムアウト1回分。§6.3 の画面の 10 秒に収める）。"""
    in_flight = {"now": 0, "max": 0}
    delays = {(ORIGIN.lat, ORIGIN.lon): 0.15, MOTOTAKI: 0.10, HOKODATE: 0.0}  # 後の区間ほど早く返す

    async def handler(request):
        a = _coords(request.url)[0]
        in_flight["now"] += 1
        in_flight["max"] = max(in_flight["max"], in_flight["now"])
        await asyncio.sleep(delays[a])
        in_flight["now"] -= 1
        return httpx.Response(200, json=_ok_snap(10.0, 10.0, duration=60.0 * (1 + list(delays).index(a))))

    out = await routes.build_route(_three_stops(), ORIGIN, _settings(), transport=httpx.MockTransport(handler))
    assert in_flight["max"] == 3
    assert [(leg.from_no, leg.to_no) for leg in out.legs] == [(0, 1), (1, 2), (2, 3)]
    assert [leg.duration_s for leg in out.legs] == [60, 120, 180]
    assert out.error is None


def test_route_request_origin_mode_and_ref():
    req = RouteRequest(conversation_id=1, snapshot_id=2)
    assert req.origin_mode is None and req.origin_ref is None
    req = RouteRequest(conversation_id=1, snapshot_id=2, origin={"lat": 39.2, "lon": 139.9},
                       origin_mode="station", origin_ref="ORG-0001")
    assert req.origin_mode == "station" and req.origin_ref == "ORG-0001"
    with pytest.raises(ValueError):
        RouteRequest(conversation_id=1, snapshot_id=2, origin_mode="gps")
    assert RoutePayload(legs=[]).error_code is None


def test_route_schema_imports_no_app_modules():
    import ast

    src = (Path(routes.__file__).parents[1] / "schemas" / "route.py").read_text(encoding="utf-8")
    mods = [n.module or "" for n in ast.walk(ast.parse(src)) if isinstance(n, ast.ImportFrom)]
    mods += [a.name for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Import) for a in n.names]
    assert not [m for m in mods if m.startswith("app") and not m.startswith("app.schemas.")]


@pytest.mark.parametrize("mode,ref", [("here", None), ("tap", None), ("station", "ORG-0002")])
def test_post_route_records_origin_mode_and_ref(api, mrepos, osrm_calls, mode, ref):
    _login(api)
    conv_id, snap_id = _conv_with_snapshot(mrepos, _me(api))
    res = api.post("/route", json={"conversation_id": conv_id, "snapshot_id": snap_id,
                                   "origin": {"lat": ORIGIN.lat, "lon": ORIGIN.lon},
                                   "origin_mode": mode, "origin_ref": ref})
    assert res.status_code == 200, res.text
    assert res.json()["error_code"] is None
    ev = [e for e in mrepos._events if e.kind == "route"][-1]
    assert ev.data["origin_mode"] == mode and ev.data["origin_ref"] == ref


def test_post_route_far_origin_is_200_with_code_and_recorded(api, mrepos, monkeypatch):
    real = routes.build_route

    async def with_mock(payload, origin, settings, *, transport=None, lang="ja"):
        t = httpx.MockTransport(lambda r: httpx.Response(200, json=_ok_snap(141_700.0, 10.0)))
        return await real(payload, origin, settings, transport=t, lang=lang)

    monkeypatch.setattr(routes, "build_route", with_mock)
    monkeypatch.setattr(route_router, "get_settings", lambda: _settings())
    _login(api)
    conv_id, snap_id = _conv_with_snapshot(mrepos, _me(api))
    res = api.post("/route", json={"conversation_id": conv_id, "snapshot_id": snap_id,
                                   "origin": {"lat": 35.68, "lon": 139.69}, "origin_mode": "here"})
    assert res.status_code == 200
    out = res.json()
    assert out["legs"] == [] and out["error"] == ORIGIN_FAR and out["error_code"] == "origin_far"
    ev = [e for e in mrepos._events if e.kind == "route"][-1]
    assert ev.data["legs"] == 0 and ev.data["error_code"] == "origin_far"
    assert ev.data["origin_mode"] == "here"


def test_post_route_disabled_and_non_ok_plan_have_codes(api, mrepos, osrm_calls):
    osrm_calls["box"]["settings"] = _settings(osrm_enabled=False)
    _login(api)
    conv_id, snap_id = _conv_with_snapshot(mrepos, _me(api))
    out = api.post("/route", json={"conversation_id": conv_id, "snapshot_id": snap_id}).json()
    assert out["error_code"] == "disabled"
    conv = _run(mrepos.create_conversation(_me(api), "テスト"))
    snap = _run(mrepos.add_snapshot(conv.id, {"slots": "壊れた"}, {}, None, "chat", None))
    out = api.post("/route", json={"conversation_id": conv.id, "snapshot_id": snap.id}).json()
    assert out["error"] == UNROUTABLE and out["error_code"] == "unroutable"


# 設計書 2026-10-20 §3・§4：徒歩・長距離の注記・自動要求の記録。
def test_road_profiles_defaults_and_validation():
    req = RouteRequest(conversation_id=1, snapshot_id=2)
    assert req.profile == "driving" and req.trigger == "user"
    assert RoutePayload(legs=[]).warnings == []
    assert Settings(_env_file=None).osrm_foot_base_url == "http://localhost:5001"
    for extra in ({"profile": "bike"}, {"trigger": "timer"}):
        with pytest.raises(ValueError):
            RouteRequest(conversation_id=1, snapshot_id=2, **extra)


@pytest.mark.asyncio
async def test_road_profiles_foot_url_and_base():
    seen = []
    transport = httpx.MockTransport(lambda r: (seen.append(r.url), httpx.Response(200, json=OK))[1])
    settings = _settings(osrm_foot_base_url="http://foot:5001/")
    assert await osrm_client.route([MOTOTAKI, HOKODATE], settings, profile="foot", transport=transport)
    assert str(seen[0]).startswith("http://foot:5001/route/v1/foot/")
    assert osrm_client.route_url("http://foot/", [MOTOTAKI, HOKODATE], profile="foot").startswith(
        "http://foot/route/v1/foot/")


@pytest.mark.asyncio
@pytest.mark.parametrize("profile", ["driving", "foot"])
@pytest.mark.parametrize("distance", [8000, 8001])
async def test_road_profiles_warning_boundary(monkeypatch, profile, distance):
    monkeypatch.setattr(routes, "haversine_m", lambda *a: distance)
    out = await routes.build_route(_three_stops(), None, _settings(), profile=profile,
                                  transport=httpx.MockTransport(lambda r: httpx.Response(200, json=OK)))
    assert len(out.legs) == 2 and all(leg.profile == profile for leg in out.legs)
    assert out.warnings == (["walk_long"] if profile == "foot" and distance > 8000 else [])


# 計画10 Task 4 の実機の確認：徒歩の OSRM が落ちて線が1本も出ないとき、walk_long の行が誤りの行と並んで
# 2行になった。注記は「線を出した長い区間」があるときだけ（設計書 2026-10-20 §4「線を出すが warnings に」）。
@pytest.mark.asyncio
async def test_road_profiles_walk_long_only_for_drawn_legs(monkeypatch):
    monkeypatch.setattr(routes, "haversine_m", lambda *a: 9000)
    down = await routes.build_route(_three_stops(), None, _settings(), profile="foot",
                                    transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    assert down.legs == [] and down.error_code == "failed" and down.warnings == []
    calls = []

    def half(r):
        calls.append(r)
        return httpx.Response(200, json=OK) if len(calls) == 1 else httpx.Response(503)

    partial = await routes.build_route(_three_stops(), None, _settings(), profile="foot",
                                       transport=httpx.MockTransport(half))
    assert len(partial.legs) == 1 and partial.error_code == "partial" and partial.warnings == ["walk_long"]


@pytest.mark.asyncio
async def test_road_profiles_snapshot_events_and_dedup(monkeypatch):
    repos = MemoryRepos()
    user = await repos.create_user("road-profile", "テスト", "ja")
    conv = await repos.create_conversation(user.id, "テスト")
    snap = await repos.add_snapshot(conv.id, _three_stops().model_dump(mode="json"), {}, None, "chat", None)
    conv_id, snap_id = conv.id, snap.id
    real = routes.build_route

    async def mocked(payload, origin, settings, **kwargs):
        return await real(payload, origin, settings, **kwargs,
                          transport=httpx.MockTransport(lambda r: httpx.Response(200, json=OK)))

    monkeypatch.setattr(routes, "build_route", mocked)
    async def call(profile="foot", trigger="auto", origin=None, snapshot_id=snap_id, conversation_id=conv_id):
        return await routes.route_for_snapshot(repos, user, conversation_id, snapshot_id, origin, _settings(),
                                               profile=profile, trigger=trigger)

    out = await call()
    assert all(leg.profile == "foot" for leg in out.legs)
    await call()
    assert len(repos._events) == 1
    assert repos._events[0].data["profile"] == "foot"
    assert repos._events[0].data["trigger"] == "auto"
    await call(profile="driving")
    await call(trigger="user")
    await call(trigger="user")
    await call(origin=ORIGIN)
    await call(origin=ORIGIN)
    other = await repos.create_conversation(user.id, "別の会話")
    other_snap = await repos.add_snapshot(other.id, _three_stops().model_dump(mode="json"), {}, None, "chat", None)
    await call(snapshot_id=other_snap.id, conversation_id=other.id)
    assert len(repos._events) == 7


def test_road_profiles_post_route(api, mrepos, monkeypatch):
    async def mocked(*args, **kwargs):
        assert kwargs["profile"] == "foot" and kwargs["trigger"] == "auto"
        return RoutePayload(legs=[], warnings=["walk_long"])

    monkeypatch.setattr(routes, "route_for_snapshot", mocked)
    _login(api)
    res = api.post("/route", json={"conversation_id": 1, "snapshot_id": 1,
                                   "profile": "foot", "trigger": "auto"})
    assert res.status_code == 200 and res.json()["warnings"] == ["walk_long"]


@pytest.mark.asyncio
async def test_road_profiles_default_snapshot_and_user_then_auto(monkeypatch):
    repos = MemoryRepos()
    user = await repos.create_user("road-default", "テスト", "en")
    conv = await repos.create_conversation(user.id, "テスト")
    snap = await repos.add_snapshot(conv.id, _three_stops().model_dump(mode="json"), {}, None, "chat", None)
    real = routes.build_route

    async def mocked(payload, origin, settings, **kwargs):
        return await real(payload, origin, settings, **kwargs,
                          transport=httpx.MockTransport(lambda r: httpx.Response(200, json=OK)))

    monkeypatch.setattr(routes, "build_route", mocked)
    args = (repos, user, conv.id, snap.id, None, _settings())
    out = await routes.route_for_snapshot(*args)
    assert all(leg.profile == "driving" for leg in out.legs) and out.warnings == []
    assert repos._events[0].data["profile"] == "driving" and repos._events[0].data["trigger"] == "user"
    await routes.route_for_snapshot(*args, trigger="auto")
    await routes.route_for_snapshot(*args, trigger="auto")
    assert len(repos._events) == 2
    snap2 = await repos.add_snapshot(conv.id, _three_stops().model_dump(mode="json"), {}, None, "chat", None)
    await routes.route_for_snapshot(repos, user, conv.id, snap2.id, None, _settings(), trigger="auto")
    assert len(repos._events) == 3


def test_road_profiles_warning_translations():
    from app.usecases.i18n import t

    assert routes.WALK_LONG_M == 8000
    assert t("route.walk_long", "ja") == "徒歩では遠い区間があります（車の利用を想定した行程です）"
    assert t("route.walk_long", "en") == "Some legs are long on foot; this plan assumes a car."


def test_post_route_records_origin_rounded_to_about_1km(api, mrepos, osrm_calls):
    """個人を特定できる位置を残さない（2026-10-26）：記録は小数2桁、道順の計算は元の座標。"""
    _login(api)
    conv_id, snap_id = _conv_with_snapshot(mrepos, _me(api))
    precise = {"lat": 39.20437, "lon": 139.90381}
    res = api.post("/route", json={"conversation_id": conv_id, "snapshot_id": snap_id, "origin": precise})
    assert res.status_code == 200, res.text
    assert osrm_calls["calls"][0][0] == (precise["lat"], precise["lon"])
    ev = [e for e in mrepos._events if e.kind == "route"][-1]
    assert ev.data["origin"] == {"lat": 39.2, "lon": 139.9}


@pytest.mark.asyncio
async def test_lunch_route_uses_chronological_visit_numbers_from_old_payload():
    payload = _payload([
        _slot("afternoon", 2, point=HOKODATE),
        _slot("lunch", 3, kind="lunch", point=MARUIKE),
        _slot("morning", 1, point=MOTOTAKI),
    ])
    out = await routes.build_route(payload, ORIGIN, _settings(),
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=OK)))
    assert [(leg.from_no, leg.to_no) for leg in out.legs] == [(0, 1), (1, 2), (2, 3)]
    assert payload.slots[1].kind == "lunch" and payload.slots[1].no == 2


def test_plan79_places_requires_login(api, mrepos, osrm_calls):
    assert api.get('/route/places?q=カダーレ').status_code == 401


def test_plan79_places_api(api, mrepos, osrm_calls):
    _login(api)
    response = api.get('/route/places', params={'q': '本荘キャンパス', 'limit': 1})
    assert response.status_code == 200
    assert response.json()[0]['label'] == '秋田県立大学 本荘キャンパス'
    assert response.json()[0]['id'].startswith('osm:')
    assert api.get('/route/places?q=か').json() == []


def test_plan79_osm_snapshot_routes_by_coordinates(api, mrepos, osrm_calls):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.core.origin import stated_origin
    _login(api)
    origin = stated_origin('秋田県立大学本荘キャンパスから', get_planning_data())
    payload = _three_stops()
    payload.plan_state.origin = origin
    conv = _run(mrepos.create_conversation(_me(api), 'OSM test'))
    snap = _run(mrepos.add_snapshot(conv.id, payload.model_dump(mode='json'), {}, None, 'chat', None))
    response = api.post('/route', json={'conversation_id': conv.id, 'snapshot_id': snap.id})
    assert response.status_code == 200
    assert response.json()['error'] is None
    assert response.json()['origin'] == {'lat': origin.lat, 'lon': origin.lon}
    assert osrm_calls['calls'][0][0] == (origin.lat, origin.lon)
