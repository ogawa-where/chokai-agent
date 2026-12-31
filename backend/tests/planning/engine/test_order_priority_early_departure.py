"""順番の優先と早い出発。"""

import json
from datetime import date
from pathlib import Path

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanState
from app.usecases.planning.apply.preferences import ActionError, apply_action
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.render_notes import notes
from tests.support.planning_fakes import NOW, fair, rain, state


def fixture_state():
    return PlanState.model_validate(
        json.loads((Path(__file__).parents[2] / "fixtures/shown_plan_early_departure.json").read_text())["plan_state"]
    )


@pytest.mark.parametrize("minute", [360, 450, 480])
def test_early_departure(minute):
    st = fixture_state()
    result = apply_action(
        st,
        PlanAction(kind="set_condition", key="start_time", value=minute),
        today=NOW.date(),
        data=get_planning_data(),
        current_area=None,
        current_slots={},
    )
    ctx = PlanContext.build(get_planning_data(), result.state, NOW, rain(st.conditions.visit_date.value))
    assert ctx.start == minute


@pytest.mark.parametrize(
    "lang,expected", [("ja", "出発は6時以降でお願いします。何時"), ("en", "6 am or later. What time")]
)
def test_reject_before_six(lang, expected):
    with pytest.raises(ActionError, match=expected):
        apply_action(
            fixture_state(),
            PlanAction(kind="set_condition", key="start_time", value=300),
            today=NOW.date(),
            data=get_planning_data(),
            current_area=None,
            current_slots={},
            lang=lang,
        )


def test_default_nine():
    st = state(date(2026, 10, 30))
    assert PlanContext.build(get_planning_data(), st, NOW, fair(st.conditions.visit_date.value)).start == 540


@pytest.mark.parametrize(
    "lang,expected",
    [
        ("ja", "最初の体験は9:00からなので、それまでは移動と休憩です。"),
        ("en", "The first experience starts at 9:00, so until then it's travel and a break."),
    ],
)
def test_wait_note(monkeypatch, lang, expected):
    from app.usecases.planning.core.assemble import Assembled, AssembleResult, Item

    st = fixture_state()
    st.conditions.start_time.value = 390
    ctx = PlanContext.build(get_planning_data(), st, NOW, rain(st.conditions.visit_date.value))
    act = next(iter(ctx.data.activities.values()))
    monkeypatch.setattr("app.usecases.planning.core.assemble.travel_leg", lambda *args: (40, False))
    res = AssembleResult(
        Assembled(ctx.data.site_of(act).area, "rain", [Item(0, 1, act, begin=540, end=600)], 0, 0),
        {},
        False,
        [],
        {},
        False,
    )
    assert expected in notes(res, ctx, lang)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_origin_keeps_feasible_order(lang):
    st = fixture_state()
    st.conditions.start_time.value = 560
    before = plan(st, NOW, rain(st.conditions.visit_date.value), lang=lang)
    after = plan(
        before.plan_state,
        NOW,
        rain(before.date),
        PlanAction(kind="set_condition", key="origin", value="ORG-0006"),
        lang=lang,
    )
    ids = lambda p: [s.activity_id for s in p.slots if s.activity_id]
    assert before.status == after.status == "ok"
    assert ids(before) == ids(after)
    assert "順番" not in (after.change_note or "")


def test_today_keeps_current_time_floor():
    st = state(NOW.date(), start_time=480)
    ctx = PlanContext.build(get_planning_data(), st, NOW, fair(NOW.date()))
    assert ctx.start >= 600


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_origin_reorders_only_when_old_order_does_not_fit(monkeypatch, lang):
    from app.usecases.planning.core import assemble

    st = fixture_state()
    st.conditions.start_time.value = 560
    before = plan(st, NOW, rain(st.conditions.visit_date.value), lang=lang)
    old_ids = [s.activity_id for s in before.slots if s.activity_id]
    first_site = get_planning_data().activities[old_ids[0]].first_site
    original_leg = assemble.travel_leg

    def longer_first_leg(ctx, source, destination):
        # 新しい出発地から先頭へ直行すると、後続と帰着が終了時刻に収まらない。
        if source is None and destination == first_site and ctx.origin.ref == "ORG-0006":
            return 220, False
        return original_leg(ctx, source, destination)

    monkeypatch.setattr(assemble, "travel_leg", longer_first_leg)
    after = plan(
        before.plan_state,
        NOW,
        rain(before.date),
        PlanAction(kind="set_condition", key="origin", value="ORG-0006"),
        lang=lang,
    )
    assert after.status == "ok"
    assert [s.activity_id for s in after.slots if s.activity_id] == old_ids[::-1]
    assert ("順番" if lang == "ja" else "order") in after.change_note


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lang,text,minute",
    [
        ("ja", "8時に出発", 480),
        ("ja", "7:30から", 450),
        ("ja", "6時に出発", 360),
        ("en", "leave at 8 am", 480),
        ("ja", "5時に出発", 300),
        ("en", "leave at 5 am", 300),
    ],
)
async def test_time_text_on_existing_plan(lang, text, minute):
    from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day

    st = fixture_state()
    w = rain(st.conditions.visit_date.value)
    before = plan(st, NOW, w, lang=lang)
    after = await run_plan_day(
        PlanDayArgs(start_text=text), PlanTurn(plan_payload=before, user_text=text, now=NOW, weather=w, lang=lang)
    )
    if minute >= 360:
        assert after.status == "ok"
        assert after.plan_state.conditions.start_time.value == minute
        assert all(int(s.start.split(":")[0]) * 60 + int(s.start.split(":")[1]) >= minute for s in after.slots)
    else:
        assert after.plan_state.conditions.start_time.value == before.plan_state.conditions.start_time.value
        assert ("出発は6時以降" if lang == "ja" else "6 am or later") in (after.change_note or "")
        assert ("何時に出発しますか" if lang == "ja" else "What time") in (after.change_note or "")


def test_early_opening_and_sunrise_are_respected():
    from app.usecases.planning.core.assemble import assemble
    from app.usecases.planning.core.verify import verify_plan

    data = get_planning_data()
    st = fixture_state()
    st.conditions.start_time.value = 390
    st.day.keep_only = ["ACT-1002"]
    ctx = PlanContext.build(data, st, NOW, rain(st.conditions.visit_date.value))
    res = assemble(ctx, {}, [], verify_plan)
    first = next(it for it in res.plan.items if it.act)
    assert first.begin == 540
    assert any("9:00" in note for note in notes(res, ctx))
    st.day.keep_only = ["ACT-0106"]
    st.conditions.start_time.value = 360
    ctx = PlanContext.build(data, st, NOW, fair(st.conditions.visit_date.value))
    res = assemble(ctx, {}, [], verify_plan)
    assert all(it.begin >= ctx.sun.sunrise for it in res.plan.items if it.act)


def test_order_falls_back_for_opening_window(monkeypatch):
    from copy import deepcopy

    from app.usecases.planning.core import assemble
    from app.usecases.planning.core.verify import verify_plan

    data = deepcopy(get_planning_data())
    st = fixture_state()
    st.day.keep_only = ["ACT-0106", "ACT-0214"]
    second = data.activities["ACT-0214"]
    second.raw["operating_hours"] = [{"open": "09:00", "close": "12:00"}]
    ctx = PlanContext.build(data, st, NOW, fair(st.conditions.visit_date.value))
    first_site = data.activities["ACT-0106"].first_site
    original_leg = assemble.travel_leg
    before = assemble.assemble(ctx, {}, [], verify_plan)
    assert [it.act.id for it in before.plan.items if it.act] == st.day.keep_only

    def delayed(ctx, source, destination):
        if source is None and destination is not None:
            if destination == first_site:
                return 140, False
        return original_leg(ctx, source, destination)

    monkeypatch.setattr(assemble, "travel_leg", delayed)
    after = assemble.assemble(ctx, {}, [], verify_plan)
    assert [it.act.id for it in after.plan.items if it.act] == st.day.keep_only[::-1]
    assert next(it for it in after.plan.items if it.act and it.act.id == second.id).end <= 720


def test_outdoor_waits_for_sunrise():
    from app.usecases.planning.core.gates import time_check
    from app.usecases.planning.core.plan_context import Hit

    st = fixture_state()
    st.conditions.start_time.value = 360
    ctx = PlanContext.build(get_planning_data(), st, NOW, fair(st.conditions.visit_date.value))
    act = ctx.data.activities["ACT-0106"]
    hit = time_check(act, ctx, ctx.sun.sunrise - 1, ctx.sun.sunrise + 59)
    assert isinstance(hit, Hit) and hit.rule.id == "PLAN-DAYLIGHT-START"
    assert not isinstance(time_check(act, ctx, ctx.sun.sunrise, ctx.sun.sunrise + 60), Hit)


def test_today_before_six_does_not_call_six_a_past_start():
    now = NOW.replace(hour=5, minute=0)
    st = fixture_state()
    st.conditions.visit_date.value = now.date()
    st.conditions.start_time.value = 360
    payload = plan(st, now, fair(now.date(), now=now))
    assert not payload.question or payload.question.key != "start_past"
