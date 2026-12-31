"""ゆとりのある日は、注入した昼食データで組む。ほかのデータ作業に依存しない"""

import ast
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.catalog.activity_store import LunchSpot, get_planning_data, load_planning_data
from app.schemas.plan import DayShape, PlanAction, PlanPayload, PlanState
from app.usecases.planning.apply.preferences import ActionError, apply_action
from app.usecases.planning.core.assemble import Assembled, Item, assemble
from app.usecases.planning.core.lunch import spot_open
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.travel import round5, travel_minutes
from app.usecases.planning.core.verify import verify_plan
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.change_notes import slot_map
from tests.support.planning_fakes import NOW, fair, rain, state

D = get_planning_data()
DAY = date(2027, 5, 15)


def spot(sid=None, **kw):
    row = dict(
        id="LUNCH-test",
        name={"ja": "試験のお昼", "en": "Test lunch"},
        kind="farm",
        site_id=sid or next(iter(D.sites)),
        activity_ids=[],
        experience={"ja": "牧場の風景", "en": "Farm scenery"},
        food={"ja": "軽食", "en": "Light meals"},
        food_status="check",
        hours=None,
        closed_rule=None,
        hours_status="check",
        open_windows=None,
        value_tags={"rest": 2},
        sources=[],
    )
    return LunchSpot(**(row | kw))


def context(data=D, st=None):
    return PlanContext.build(data, st or state(DAY, has_car=True), NOW, fair(DAY))


def test_travel_symmetry_matrix_fallback_and_rounding():
    a, b = list(D.sites)[:2]
    data = replace(D, travel={(a, b): 11, (b, a): 11})
    assert travel_minutes(data, a, a) == (0, False)
    assert travel_minutes(data, a, b) == travel_minutes(data, b, a) == (11, False)
    data = replace(D, travel={})
    assert travel_minutes(data, a, b) == travel_minutes(data, b, a)
    assert travel_minutes(data, a, b)[1]
    assert [round5(n) for n in (0, 1, 5, 6)] == [0, 5, 5, 10]
    near = replace(D.sites[b], lat=D.sites[a].lat + 0.0001, lon=D.sites[a].lon)
    assert travel_minutes(replace(data, sites={**D.sites, b: near}), a, b) == (0, False)


def test_planning_has_no_network_imports(monkeypatch):
    import socket

    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("network during plan"))
    for p in (Path(__file__).resolve().parents[3] / "app" / "usecases" / "planning").rglob("*.py"):
        tree = ast.parse(p.read_text())
        assert not any(
            "osrm_client" in ast.unparse(n) for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
        )
    assert plan(state(DAY), NOW, None, data=D).status == "ok"


def test_spot_open_unknown_closed_hours_season_food():
    ctx = context()
    assert spot_open(spot(), ctx, 720, 780) == (True, ["lunch.check_hours", "lunch.check_food"])
    assert not spot_open(spot(closed_rule={"weekdays": [DAY.weekday()]}), ctx, 720, 780)[0]
    assert not spot_open(spot(hours=[{"open": "13:00", "close": "15:00"}]), ctx, 720, 780)[0]
    assert not spot_open(spot(open_windows=[{"start": "11-01", "end": "12-01"}]), ctx, 720, 780)[0]
    assert spot_open(
        spot(hours=[{"open": "09:00", "close": "17:00"}], hours_status="confirmed", food_status="confirmed"),
        ctx,
        720,
        780,
    ) == (True, [])


def test_real_data_if_present_loads():
    # ローダーに設定されたデータのディレクトリを使い、任意のファイルは作らない
    from app.catalog.activity_store import get_planning_data
    from app.core.settings import get_settings

    data = load_planning_data(get_settings().knowledge_data_dir)
    assert all(s.site_id in data.sites for s in data.lunch_spots.values())


@pytest.mark.parametrize("pace,cap", [("slow", 2), ("normal", 3), ("full", 4)])
def test_pace_timeline_determinism(pace, cap):
    st = state(DAY, has_car=True)
    st.day.pace = pace
    p = plan(st, NOW, None, data=D)
    assert p.status == "ok"
    assert 1 <= sum(s.kind == "activity" for s in p.slots) <= cap
    assert p.model_dump() == plan(st, NOW, None, data=D).model_dump()
    ctx = context(st=st)
    res = assemble(ctx, {}, [], verify_plan)
    assert res.plan and not verify_plan(res.plan, ctx)


def test_fixture_spot_and_named_unavailable():
    st = state(DAY, has_car=True)
    st.day.pace = "slow"
    base = plan(st, NOW, None, data=D)
    sid = D.activities[next(s.activity_id for s in base.slots if s.activity_id)].first_site
    sp = spot(sid)
    data = replace(D, lunch_spots={sp.id: sp})
    p = plan(st, NOW, None, data=data)
    assert any(s.kind == "lunch" and s.lunch.spot_id == sp.id for s in p.slots)
    st.day.lunch_spot = sp.id
    data = replace(data, lunch_spots={sp.id: replace(sp, hours=[{"open": "01:00", "close": "02:00"}])})
    p = plan(st, NOW, None, data=data)
    lunch = next(s for s in p.slots if s.lunch)
    assert lunch.kind == "lunch_placeholder" and any("営業時間" in x for x in lunch.lunch.checks)


def test_actions_validation_relative_counts_near_and_old_states():
    st = PlanState.model_validate({"version": 1})
    assert st.day == DayShape()
    slots = {"morning": "ACT-0604", "morning#2": "ACT-0001", "afternoon": "ACT-0002"}

    def action(key, value):
        return apply_action(
            st,
            PlanAction(kind="set_condition", key=key, value=value),
            today=DAY,
            data=D,
            current_area=None,
            current_slots=slots,
        )

    assert action("count_morning", "+1").state.day.counts["morning"] == 3
    assert action("count_total", "-1").state.day.counts == {"morning": 1, "afternoon": 1}
    aid = next(iter(D.activities))
    assert action("lunch_near", aid).state.day.lunch_near == D.activities[aid].first_site
    assert action("period_tag", "afternoon:onsen").state.day.period_tags == {"afternoon": "onsen"}
    for key, value in [
        ("pace", "fast"),
        ("count_morning", 5),
        ("count_total", True),
        ("period_tag", "evening:onsen"),
        ("lunch_position", "far"),
        ("lunch_spot", "missing"),
    ]:
        with pytest.raises(ActionError):
            action(key, value)


def test_value_focus_season_edge_regression():
    day = date(2027, 5, 3)
    st = state(day, has_car=True)
    for key, value in [("values", "move"), ("focus", "ACT-0604")]:
        st = apply_action(
            st,
            PlanAction(kind="set_condition", key=key, value=value),
            today=day - timedelta(days=1),
            data=D,
            current_area=None,
            current_slots={},
        ).state
    p = plan(st, NOW, None, data=D)
    assert p.status == "ok" and "ACT-0604" in [s.activity_id for s in p.slots]


def test_no_zero_activity_ok_sweep():
    for i in range(16):
        day = date(2027, 1, 15) + timedelta(days=22 * i)
        for car in (True, False):
            for value in ("view", "learn", "move", "rest", "local", "unique"):
                st = state(day, has_car=car)
                st.chosen_values = [value]
                p = plan(st, NOW, None, data=D)
                assert p.status != "ok" or any(s.kind == "activity" for s in p.slots)


def test_no_plan_and_pin_retry():
    data = replace(D, activities={})
    p = plan(state(DAY), NOW, None, data=data)
    assert p.status == "no_plan" and p.notes and p.date_chips
    st = state(DAY)
    st.pinned = {"morning": "missing"}
    p = plan(st, NOW, None, data=D)
    assert p.status == "ok" and not p.plan_state.pinned


def test_verify_rejects_overlap_travel_and_closed_lunch():
    st = state(DAY, has_car=True)
    st.day.pace = "slow"
    ctx = context(st=st)
    res = assemble(ctx, {}, [], verify_plan)
    assert res.plan
    items = [replace(it) for it in res.plan.items]
    acts = [it for it in items if it.act]
    assert len(acts) >= 2
    acts[1].begin = acts[0].begin
    bad = replace(res.plan, items=items)
    assert any("overlap" in x or "travel" in x for x in verify_plan(bad, ctx))
    lunch = next(it for it in items if it.kind == "lunch")
    lunch.spot = spot(hours=[{"open": "01:00", "close": "02:00"}])
    assert "closed lunch spot" in verify_plan(bad, ctx)


def test_unavailable_focus_offers_rain_alternatives_once():
    st = state(DAY, has_car=True)
    act = next(a for a in D.activities.values() if a.weather == 3 and a.band <= 2)
    st.focus = act.id
    p = plan(st, NOW, rain(DAY), data=D)
    assert p.status == "need_experience" and p.question.kind == "experience"
    assert len(p.question.options) <= 4
    assert any(h.target == "unavailable" for h in p.plan_state.history)


@pytest.fixture
def small_data():
    """短い体験6つと、オフラインで移動時間の分かる昼食地点3つ"""
    sites = list(D.sites.values())[:9]
    sites = {s.id: replace(s, area=sites[0].area, lat=39 + i * 0.01, lon=140) for i, s in enumerate(sites)}
    ids = list(sites)
    acts = {}
    for i, a in enumerate(list(D.activities.values())[:6]):
        acts[a.id] = replace(
            a,
            band=1,
            dmin=60,
            dmax=60,
            difficulty=1,
            fitness=1,
            weather=0,
            indoor_outdoor="indoor",
            site_ids=(ids[i],),
            primary_tag=("water", "onsen", "food")[i % 3],
            secondary_tag=None,
            rule_ids=(),
            status="active",
            confidence="confirmed",
            valid_until=None,
            raw={"open_windows": [{"start": "01-01", "end": "12-31"}], "operating_hours": []},
            narrative_ids=(),
        )
    travel = {(a, b): 10 for a in ids for b in ids if a != b}
    spots = {f"LUNCH-{i}": spot(sid, id=f"LUNCH-{i}") for i, sid in enumerate(ids[6:])}
    return replace(
        D,
        activities=acts,
        sites=sites,
        areas={next(iter(sites.values())).area: "Test area"},
        travel=travel,
        lunch_spots=spots,
    )


def test_pace_shapes_and_count_period_constraints(small_data):
    shapes = []
    for pace in ("slow", "normal", "full"):
        st = state(DAY, has_car=True)
        st.day.pace = pace
        p = plan(st, NOW, None, data=small_data)
        shapes.append(sum(s.activity_id is not None for s in p.slots))
        if pace == "slow":
            assert any(s.kind == "lunch" for s in p.slots)
    assert shapes == [2, 3, 4]
    st = state(DAY, has_car=True)
    st.day.pace = "full"
    st.day.counts = {"morning": 2, "afternoon": 1}
    st.day.period_tags = {"afternoon": "onsen"}
    p = plan(st, NOW, None, data=small_data)
    assert sum(s.activity_id is not None and s.slot == "morning" for s in p.slots) == 2
    assert [
        small_data.activities[s.activity_id].primary_tag for s in p.slots if s.slot == "afternoon" and s.activity_id
    ] == ["onsen"]
    st.day.counts = {"morning": 4, "afternoon": 4}
    p = plan(st, NOW, None, data=small_data)
    assert any("指定の体験数" in n for n in p.notes)


def test_lunch_positions_near_and_no_spot_in_range(small_data):
    from app.usecases.planning.core.assemble import lunch_choice

    acts = list(small_data.activities.values())
    a, b = acts[:2]
    spots = list(small_data.lunch_spots.values())
    travel = dict(small_data.travel)
    # 寄り道どうし: 10, 10, 0。午前のコスト: 0, 20, 5。午後: 20, 0, 5
    for sp, am, mb in zip(spots, (0, 20, 5), (20, 0, 5)):
        travel[a.first_site, sp.site_id] = travel[sp.site_id, a.first_site] = am
        travel[b.first_site, sp.site_id] = travel[sp.site_id, b.first_site] = mb
    data = replace(small_data, travel=travel)
    st = state(DAY, has_car=True)
    ctx = context(data, st)
    items = [
        Item(0, 1, a, begin=540, end=600),
        Item(1, 1, kind="lunch", begin=720, end=780),
        Item(2, 1, b, begin=840, end=900),
    ]
    chosen = {p: lunch_choice(items, ctx, p)[1].id for p in ("morning", "afternoon", "between")}
    assert len(set(chosen.values())) == 3
    st.day.lunch_near = spots[0].site_id
    assert lunch_choice(items, context(data, st), "afternoon")[1].id == spots[0].id
    far = {(a, b): 100 for a in data.sites for b in data.sites if a != b}
    data = replace(data, travel=far)
    st = state(DAY, has_car=True)
    st.day.pace = "slow"
    p = plan(st, NOW, None, data=data)
    assert any(s.kind == "lunch_placeholder" for s in p.slots)
    assert any("この近くに" in n for n in p.notes)


def test_long_hike_packed_lunch(small_data):
    a = next(iter(small_data.activities.values()))
    a = replace(a, band=4, dmax=360, dmin=360, category="hiking_mountaineering", primary_tag="mountain")
    data = replace(small_data, activities={a.id: a})
    st = state(date(2027, 7, 15), has_car=True, effort="hard")
    st.chosen_values = ["move"]
    p = plan(st, NOW, None, data=data)
    assert p.status == "ok" and sum(s.activity_id is not None for s in p.slots) == 1
    lunch = next(s for s in p.slots if s.lunch)
    assert lunch.lunch.packed and any("行程の途中" in x for x in lunch.lunch.checks)
    assert next(s for s in p.slots if s.activity_id).span == 3


def test_pin_conflict_drops_pins_with_explanation(small_data):
    acts = list(small_data.activities.values())
    st = state(DAY, has_car=True)
    st.pinned = {"morning": acts[0].id, "afternoon": acts[0].id}
    p = plan(st, NOW, None, data=small_data)
    assert p.status == "ok" and not p.plan_state.pinned
    assert any("固定を外しました" in n for n in p.notes)


def test_old_payload_still_validates():
    p = plan(state(DAY), NOW, None, data=D).model_dump()
    for s in p["slots"]:
        for k in ("lunch", "travel_minutes", "travel_estimated"):
            s.pop(k, None)
    p["plan_state"].pop("day")
    assert PlanPayload.model_validate(p).plan_state.day == DayShape()


def test_optional_loaders_use_injected_rows_and_reject_bad_ids(monkeypatch):
    from dataclasses import asdict

    from app.catalog import activity_store as store
    from app.core.settings import get_settings

    original = store._optional_read
    a, b = list(D.sites)[:2]
    row = asdict(spot(a))

    def optional(path):
        if path.name == "lunch_spots.json":
            return {"spots": [row]}
        if path.name == "travel_times.json":
            return {"pairs": {a: {b: [12.1, 3]}}}
        return original(path)

    monkeypatch.setattr(store, "_optional_read", optional)
    data = store.load_planning_data(get_settings().knowledge_data_dir)
    assert data.lunch_spots[row["id"]].site_id == a
    assert data.travel[a, b] == data.travel[b, a] == 13
    row["site_id"] = "missing"
    with pytest.raises(store.DataIntegrityError):
        store.load_planning_data(get_settings().knowledge_data_dir)


def test_day_survives_snapshot_split_merge_and_restore(small_data):
    from app.schemas.plan import Dismissed
    from app.usecases.planning.apply.restore import apply_restore
    from app.usecases.records.state_merge import merge_state, split_state

    st = state(DAY)
    st.day = DayShape(pace="slow", counts={"morning": 1}, lunch_position="afternoon")
    aid = next(iter(small_data.activities))
    st.dismissed = [Dismissed(id=aid, reason="visited")]
    prefs, snapshot = split_state(st)
    restored = merge_state(snapshot, prefs)
    assert restored.day == st.day
    out = apply_restore(restored, PlanAction(kind="restore", activity_id=aid), today=DAY, data=small_data)
    assert out.state.day == st.day


def test_routes_include_lunch_in_time_order(small_data):
    from app.usecases.geo.route_legs import stops_from_payload

    st = state(DAY, has_car=True)
    st.day.pace = "slow"
    st.day.counts = {"morning": 1, "afternoon": 1}
    p = plan(st, NOW, None, data=small_data)
    lunch = next(s for s in p.slots if s.kind == "lunch")
    p.slots.reverse()
    stops = stops_from_payload(p)
    assert len(stops) == 3 and stops[1][0] == lunch.no and len({x[0] for x in stops}) == 3


def test_verify_missing_travel_without_overlap(small_data):
    st = state(DAY, has_car=True)
    st.conditions.end_time.value = 780
    ctx = context(small_data, st)
    a, b = list(small_data.activities.values())[:2]
    items = [Item(0, 1, a, begin=540, end=600), Item(0, 1, b, begin=600, end=660)]
    errors = verify_plan(Assembled("test", "fair", items, 0, 0), ctx)
    assert "missing travel time" in errors
    assert "overlap or outside day" not in errors


def test_lunch_relative_action_changes_the_shown_period_count(small_data):
    st = state(DAY, has_car=True)
    st.day.pace = "full"
    st.day.counts = {"morning": 1, "afternoon": 1}
    p = plan(st, NOW, None, data=small_data)
    p2 = plan(
        p.plan_state, NOW, None, PlanAction(kind="set_condition", key="count_morning", value="+1"), data=small_data
    )
    assert sum(s.slot == "morning" and s.activity_id is not None for s in p2.slots) == 2
    assert p2.change_note


def test_relative_total_add_and_remove_tie_and_lunch_id_resolution(small_data):
    st = state(DAY, has_car=True)
    acts = list(small_data.activities)
    shown = {"morning": acts[0], "afternoon": acts[1]}

    def apply(key, value):
        return apply_action(
            st,
            PlanAction(kind="set_condition", key=key, value=value),
            today=DAY,
            data=small_data,
            current_area=None,
            current_slots=shown,
        ).state

    assert apply("count_total", "+1").day.counts == {"morning": 1, "afternoon": 2}
    assert apply("count_total", "-1").day.counts == {"morning": 1, "afternoon": 0}
    sp = next(iter(small_data.lunch_spots.values()))
    assert apply("lunch_near", sp.id).day.lunch_near == sp.site_id
    assert apply("lunch_near", sp.site_id).day.lunch_near == sp.site_id


def test_unavailable_focus_is_offered_once_in_both_languages():
    act = next(a for a in D.activities.values() if a.weather == 3 and a.band <= 2)
    for lang in ("ja", "en"):
        st = state(DAY, has_car=True)
        st.focus = act.id
        p = plan(st, NOW, rain(DAY), data=D, lang=lang)
        assert p.status == "need_experience"
        if lang == "en":
            import re

            assert not re.search(r"[ぁ-ゖァ-ヺ一-龯]", p.question.text.replace(act.title, ""))
        again = p.plan_state.model_copy(deep=True)
        again.focus = act.id
        assert plan(again, NOW, rain(DAY), data=D, lang=lang).status != "need_experience"


def test_slot_map_numbers_activities_even_after_free_rows(small_data):
    a, b, c = list(small_data.activities.values())[:3]
    rows = [
        Item(0, 1, kind="free", begin=540, end=600),
        Item(0, 1, a, begin=600, end=660, order=2),
        Item(0, 1, b, begin=670, end=730, order=3),
        Item(0, 1, c, begin=740, end=800, order=4),
    ]
    assert slot_map(rows) == {"morning": a.id, "morning#2": b.id, "morning#3": c.id}


def test_lunch_wish_prefers_a_plan_with_a_lunch_spot_over_a_packed_lunch():
    """行程の途中のお昼の日に「お昼は九十九島の近くで」と言われたら、お昼の場所が入る組に組み直す（「見つかりませんでした」と答えない）"""
    import sys

    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "eval" / "stage2"))
    import value_coverage as vc

    from app.schemas.plan import PlanAction as A

    day = date(2027, 5, 15)
    st = vc.base_state(day, "car")
    for a in (
        A(kind="set_condition", key="values", value="view"),
        A(kind="set_condition", key="interest", value="water"),
        A(kind="set_condition", key="interest", value="onsen"),
        A(kind="set_condition", key="end_time", value="17:00"),
    ):
        st = vc._act(st, a, day)
    before = plan(st, vc.now_for(day), None, data=vc.D)
    assert any(s.lunch and s.lunch.packed for s in before.slots)
    st = vc._act(st, A(kind="set_condition", key="lunch_near", value="SITE-0008"), day)
    after = plan(st, vc.now_for(day), None, data=vc.D)
    assert any(s.kind == "lunch" and s.lunch.spot_id for s in after.slots)


def test_render_numbers_all_stays_after_time_ordering():
    from app.usecases.geo.route_legs import stops_from_payload
    from app.usecases.planning.write.render import build_slots

    ctx = context()
    res = assemble(ctx, {}, [], verify_plan)
    act = next(it for it in res.plan.items if it.act)
    # 選択順は時刻順と違う：固定した午後が先、次に夜の直し、
    # そのあと午前と、その間に入れた体験の昼食
    sp = spot(act.act.first_site)
    res.plan.items = [
        replace(act, begin=840, end=900, start=2, pinned=True),
        replace(act, begin=1080, end=1140, start=2),
        replace(act, begin=600, end=660, start=0),
        Item(start=1, span=1, begin=720, end=780, kind="lunch", spot=sp),
    ]
    slots = build_slots(res, ctx)
    assert [(s.start, s.no) for s in slots] == [("10:00", 1), ("12:00", 2), ("14:00", 3), ("18:00", 4)]
    payload = PlanPayload(status="ok", slots=slots, plan_state=state(DAY, has_car=True))
    assert [n for n, *_ in stops_from_payload(payload)] == [1, 2, 3, 4]
    # 古い保存済み snapshot は昼食の番号に最後の番号を使っていた
    raw = payload.model_dump()
    raw["slots"][1]["no"] = 4
    raw["slots"][2]["no"] = 2
    raw["slots"][3]["no"] = 3
    restored = PlanPayload.model_validate(raw)
    assert [s.no for s in restored.slots] == [1, 2, 3, 4]
