"""出発地と異なる到着地の契約（ネットワーク・TestClient 不使用）。"""

import asyncio
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app.catalog.activity_store import _load_origins, get_planning_data
from app.schemas.plan import PlanAction, PlanTraceRow
from app.schemas.route import LatLon
from app.usecases.answers.thought import plan_thought
from app.usecases.geo import route_legs
from app.usecases.planning.apply.preferences import ActionError, apply_action
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.origin import resolve_place, return_point, stated_destination
from app.usecases.planning.core.travel import origin_minutes, round5
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import fair, state

D = get_planning_data()
DAY = date(2026, 11, 5)
NOW = datetime(2026, 10, 27, 9, tzinfo=JST)


def ready():
    st = state(DAY, start_time=540)
    st.origin = resolve_place("ORG-0001", D)
    return st


@pytest.mark.parametrize(
    "text",
    [
        "帰りは象潟駅まで",
        "最後は道の駅象潟に戻りたい",
        "帰りは酒田駅で降ろして",
        "終わりは鉾立に",
        "end at Kisakata Station",
        "drop us at Sakata Station on the way back",
        "finish at Kisakata Station",
        "finish at Sakata Station",
    ],
)
def test_stated_destination(text):
    assert stated_destination(text, D)


@pytest.mark.parametrize(
    "text",
    [
        "象潟駅から出発",
        "帰りは象潟駅までですか？",
        "from Kisakata Station",
        "Can we finish at Sakata Station?",
        "Where do we end at Kisakata Station?",
    ],
)
def test_not_destination(text):
    assert stated_destination(text, D) is None


@pytest.mark.parametrize("value", ["ORG-0001", "SITE-0001", "象潟駅", "here:39.2,139.9", "tap:39.2,139.9"])
def test_actions(value):
    st = ready()
    result = apply_action(
        st,
        PlanAction(kind="set_condition", key="destination", value=value),
        today=DAY,
        data=D,
        current_area=None,
        current_slots={},
    ).state
    expected = resolve_place(value, D)
    assert expected
    assert result.destination == (None if expected == st.origin else expected)
    reset = apply_action(
        result,
        PlanAction(kind="set_condition", key="destination_same", value="true"),
        today=DAY,
        data=D,
        current_area=None,
        current_slots={},
    ).state
    assert reset.destination is None
    if value.startswith("tap:"):
        assert expected.kind == "place" and expected.ref is None
        assert expected.label == "地図で選んだ地点"


@pytest.mark.parametrize("value", ["here:91,139", "tap:39,180", "tap:nan,139", "here:bad"])
def test_invalid_point(value):
    with pytest.raises(ActionError):
        apply_action(
            ready(),
            PlanAction(kind="set_condition", key="destination", value=value),
            today=DAY,
            data=D,
            current_area=None,
            current_slots={},
        )


def test_return_leg_and_default():
    st = ready()
    old = plan(st, NOW, fair(DAY), data=D)
    st.destination = resolve_place("酒田駅", D)
    new = plan(st, NOW, fair(DAY), data=D)
    assert old.return_leg.label == st.origin.label
    assert new.status == "ok" and new.return_leg.label == st.destination.label
    located = [s for s in new.slots if s.point]
    last = located[-1]
    # 体験または昼食の最後の点から到着地への移動。
    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.core.verify import assemble_day

    ctx = PlanContext.build(D, new.plan_state, NOW, fair(DAY))
    from app.usecases.planning.core.assemble import item_site

    _, res = assemble_day(new.plan_state, NOW, fair(DAY), D)
    site = [item_site(it) for it in res.plan.items if item_site(it)][-1]
    assert new.return_leg.travel_minutes == round5(origin_minutes(D, st.destination, site)[0])
    from app.usecases.planning.core.plan_view import minutes

    assert minutes(new.return_leg.time) == minutes(last.end) + new.return_leg.travel_minutes
    assert minutes(new.return_leg.time) <= ctx.end
    st.origin.return_trip = False
    assert return_point(st) is None
    assert plan(st, NOW, fair(DAY), data=D).return_leg is None
    print("帰路の例:", old.return_leg.model_dump(), "→", new.return_leg.model_dump())


def test_aliases_and_candidates():
    candidates = route_legs.origin_candidates()
    assert candidates[0].id == D.origins[0].id
    assert {"office", "trailhead", "station"} <= {o.kind for o in candidates}
    for o in D.origins:
        item = next(x for x in candidates if x.id == o.id)
        assert item.aliases == list(o.aliases) and item.name_en == o.name_en
        for alias in o.aliases:
            assert resolve_place(alias, D)
    errors = []
    _load_origins([{"id": "ORG-X", "label": "試験", "kind": "office", "aliases": [3]}], {}, errors)
    assert any("aliases" in e for e in errors)


def test_route_destination(monkeypatch):
    p = plan(ready(), NOW, fair(DAY), data=D)

    async def fake(points, **kwargs):
        return {
            "waypoints": [{"distance": 0}, {"distance": 0}],
            "routes": [{"geometry": {"type": "LineString", "coordinates": []}, "distance": 100, "duration": 60}],
        }, "ok"

    monkeypatch.setattr(route_legs.osrm_client, "route_with_reason", fake)
    end = LatLon(lat=38.92, lon=139.84)
    result = asyncio.run(
        route_legs.build_route(p, LatLon(lat=39.2, lon=139.9), SimpleNamespace(osrm_enabled=True), destination=end)
    )
    assert result.legs[-1].to_no == 100
    last = route_legs.stops_from_payload(p)[-1]
    same = LatLon(lat=last[1], lon=last[2])
    result = asyncio.run(route_legs.build_route(p, None, SimpleNamespace(osrm_enabled=True), destination=same))
    assert all(x.to_no != 100 for x in result.legs)

    async def far(points, **kwargs):
        body, why = await fake(points, **kwargs)
        if points[-1] == (end.lat, end.lon):
            body["waypoints"][-1]["distance"] = 1001
        return body, why

    monkeypatch.setattr(route_legs.osrm_client, "route_with_reason", far)
    result = asyncio.run(route_legs.build_route(p, None, SimpleNamespace(osrm_enabled=True), destination=end))
    assert result.error_code == "partial" and all(x.to_no != 100 for x in result.legs)


def test_destination_thought():
    st = ready()
    st.destination = resolve_place("象潟駅", D)
    p = plan(st, NOW, fair(DAY), data=D)
    text = plan_thought(p, None, [PlanTraceRow(key="weather", text="確認")], D)
    assert f"帰りは{p.return_leg.label}までにして、終わりの時刻を合わせました。" in text


@pytest.mark.parametrize(
    "text,lang", [("帰りは象潟駅まで", "ja"), ("最後は道の駅象潟に戻りたい", "ja"), ("end at Kisakata Station", "en")]
)
def test_chat_rebuild_and_short_reply(text, lang):
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from app.usecases.planning.write.answer_text import plan_answer_text

    shown = plan(ready(), NOW, fair(DAY), data=D, lang=lang)
    turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY), lang=lang)
    p = asyncio.run(run_plan_day(PlanDayArgs(), turn))
    assert turn.payloads[-1] == p
    assert p.return_leg
    assert p.plan_state.destination is None if "戻りたい" in text else p.plan_state.destination is not None
    assert plan_answer_text(p, lang=lang) == p.change_note
    # 帰着時刻が同じなら、条件変更と行程・時刻の維持を伝える
    if p.return_leg.time != shown.return_leg.time or p.plan_state.destination is None:
        assert p.return_leg.time in p.change_note
    else:
        assert ("行程も時刻もそのまま" if lang == "ja" else "itinerary and times stay the same") in p.change_note
        assert ("到着地を" if lang == "ja" else "finish point") in p.change_note
    assert {x.activity_id for x in p.slots if x.activity_id} == {x.activity_id for x in shown.slots if x.activity_id}


def test_snapshot_route_and_point_events(monkeypatch):
    from app.core.settings import Settings
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records import conversations, snapshot_store

    seen = []

    async def fake(payload, origin, settings, **kwargs):
        seen.append((origin, kwargs.get("destination")))
        from app.schemas.route import RoutePayload

        return RoutePayload(legs=[], origin=origin)

    monkeypatch.setattr(route_legs, "build_route", fake)

    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("destination40", "試験", "ja")
        conv = await repos.create_conversation(user.id, "試験")
        st = ready()
        p = plan(st, NOW, fair(DAY), data=D)
        await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        first = (await repos.list_snapshots(conv.id))[-1]
        await route_legs.route_for_snapshot(repos, user, conv.id, first.id, None, Settings())
        assert seen[-1][1].lat == st.origin.lat
        st.destination = resolve_place("象潟駅", D)
        p = plan(st, NOW, fair(DAY), data=D)
        snap = await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "chat", None, None)
        await route_legs.route_for_snapshot(repos, user, conv.id, snap.id, None, Settings())
        assert seen[-1][0].lat == st.origin.lat
        assert seen[-1][1].lat == st.destination.lat
        override = LatLon(lat=39.123456, lon=139.876543)
        await route_legs.route_for_snapshot(
            repos, user, conv.id, snap.id, None, Settings(), destination=override, destination_mode="tap"
        )
        assert seen[-1][1] == override
        events = await repos.list_events(user.id)
        destination = next(e for e in events if e.kind == "destination_set")
        assert destination.data["mode"] == "chat" and destination.data["ref"] == st.destination.ref
        origin = next(e for e in events if e.kind == "origin_set")
        assert origin.data["mode"] == "chat"
        assert origin.data["lat"] == round(st.origin.lat, 2)
        route = [e for e in events if e.kind == "route"][-1]
        assert route.data["destination_mode"] == "tap" and route.data["destination"]["lat"] == 39.12

    asyncio.run(run())


@pytest.mark.parametrize(
    "key,value", [("origin", "tap:39.2,139.9"), ("destination", "象潟駅"), ("destination_same", "true")]
)
def test_engine_rebuild_action(key, value):
    st = ready()
    st.destination = resolve_place("酒田駅", D)
    p = plan(st, NOW, fair(DAY), PlanAction(kind="set_condition", key=key, value=value), D)
    assert p.status == "ok"
    if key == "origin":
        assert p.departure.label == "地図で選んだ地点"
    elif key == "destination":
        assert p.return_leg.label == resolve_place(value, D).label
    else:
        assert p.plan_state.destination is None and p.return_leg.label == st.origin.label


@pytest.mark.parametrize(
    "text",
    [
        "到着を由利本荘駅にしたいです。",
        "到着を由利本荘駅にして",
        "到着は由利本荘駅",
        "由利本荘駅に到着したい",
        "ゴールを由利本荘駅に",
        "由利本荘駅で終わりたい",
        "由利本荘駅まで送って",
        "帰りは由利本荘駅で解散",
    ],
)
def test_natural_destination_rebuild(text):
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.plan_readers import normal_plan_readers
    from app.usecases.planning.run.run_plan_day import run_plan_day

    shown = plan(ready(), NOW, fair(DAY), data=D)
    turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY))
    assert normal_plan_readers(turn)
    result = asyncio.run(run_plan_day(PlanDayArgs(), turn))
    assert result.plan_state.destination.ref == "ORG-0023"
    assert "羽後本荘駅" in result.change_note
    direct = plan(
        shown.plan_state,
        NOW,
        fair(DAY),
        PlanAction(kind="set_condition", key="destination", value="羽後本荘駅"),
        data=D,
    )
    assert result.return_leg == direct.return_leg
    if shown.return_leg.time != result.return_leg.time:
        assert result.return_leg.time in result.change_note


@pytest.mark.parametrize(
    "name", ["由利本荘駅", "本荘駅", "象潟駅", "吹浦駅", "遊佐駅", "酒田駅", "仁賀保駅", "金浦駅", "矢島駅"]
)
def test_station_names(name):
    found = resolve_place(name, D)
    assert found and found.kind == "station"
    if name in ("由利本荘駅", "本荘駅"):
        assert found.ref == "ORG-0023" and found.label == "羽後本荘駅"


def test_unknown_arrival_reply():
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day

    shown = plan(ready(), NOW, fair(DAY), data=D)
    turn = PlanTurn(plan_payload=shown, user_text="到着を未知の駅にしたいです。", now=NOW, weather=fair(DAY))
    result = asyncio.run(run_plan_day(PlanDayArgs(), turn))
    assert result.change_note == "到着地の「未知の駅」が見つかりませんでした。駅や道の駅の名前で教えてください。"
    assert result.slots == shown.slots
    assert result.plan_state.destination == shown.plan_state.destination


@pytest.mark.parametrize("text", ["到着を象潟駅にしてもらえますか？", "象潟駅から到着したい", "帰りはどこですか"])
def test_arrival_questions_and_departures_excluded(text):
    assert stated_destination(text, D) is None


@pytest.mark.parametrize(
    "text",
    [
        "同じお願いだけど、最後は予定を詰めずにのんびりしたい",
        "最後はゆっくりしたい",
        "最後はゆったり過ごしたい",
        "actually make it end at 3",
        "finish at 3 pm",
        "end at 11am",
        "end at three o'clock",
        "最後は１５時に",
        "最後は午後三時に",
    ],
)
def test_time_and_pace_are_not_destination_candidates(text):
    from app.usecases.planning.core.origin import destination_phrase

    assert destination_phrase(text) is None
    assert stated_destination(text, D) is None
