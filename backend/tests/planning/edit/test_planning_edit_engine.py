"""会話で直すための必須体験・種類・夕方の窓（ネットワーク不要）。"""

from copy import deepcopy
from datetime import date, datetime

import pytest
from pydantic import ValidationError

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import DayShape, Dismissed, Origin
from app.usecases.planning.apply.preferences import observe
from app.usecases.planning.core.assemble import assemble
from app.usecases.planning.core.dates import JST, parse_hm
from app.usecases.planning.core.gates import evening_ok
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.verify import verify_plan
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import fair, state

D = get_planning_data()
DAY = date(2026, 10, 29)
NOW = datetime(2026, 10, 26, 10, tzinfo=JST)
NATURE = ["water", "wetland_forest", "mountain"]


def setup(start=780):
    st = state(DAY, party_size=3, start_time=start, has_car=True)
    observe(st, "onsen", 2.0, 1.0)
    o = next(o for o in D.origins if o.id == "ORG-0006")
    st.origin = Origin(kind="station", ref=o.id, label=o.label, lat=o.lat, lon=o.lon)
    return st


def run(st, lang="ja"):
    return plan(st, NOW, fair(DAY, now=NOW), lang=lang)


def context(st):
    return PlanContext.build(D, st, NOW, fair(DAY, now=NOW))


def test_original_and_empty_constraints():
    st = setup()
    p = run(st)
    assert [(s.activity_id, s.start) for s in p.slots if s.activity_id] == [("ACT-1001", "13:50")]
    assert p.return_leg.time == "16:40"
    st.day = DayShape(include={}, want_tags=[], evening_until=None)
    assert run(st).model_dump() == p.model_dump()


def test_nature_needs_extension():
    st = setup()
    st.day = DayShape(include={"ACT-1001": "any"}, want_tags=NATURE, counts={"afternoon": 2})
    p = run(st)
    assert p.status != "ok" or [s.activity_id for s in p.slots if s.activity_id] == ["ACT-1001"]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_evening_nature_and_onsen(lang):
    st = setup()
    st.day = DayShape(include={"ACT-1001": "evening"}, want_tags=NATURE, counts={"afternoon": 2}, evening_until=21 * 60)
    p = run(st, lang)
    assert p.status == "ok"
    acts = [s for s in p.slots if s.activity_id]
    bath = next(s for s in acts if s.activity_id == "ACT-1001")
    assert bath.after_sunset and parse_hm(bath.end) > context(st).sun.sunset
    nature = [s for s in acts if s.activity_id != bath.activity_id]
    assert any(
        set(NATURE) & {D.activities[s.activity_id].primary_tag, D.activities[s.activity_id].secondary_tag}
        for s in nature
    )
    assert all(s.slot == "afternoon" and parse_hm(s.end) <= context(st).base_end for s in nature)
    notes = [n for n in p.day_checks if n.rule_id == "PLAN-EVENING"]
    assert len(notes) == 1 and "16:44" in notes[0].what


def test_evening_gate():
    ctx = context(setup())
    assert evening_ok(D.activities["ACT-1001"], ctx, 900, 1020)
    assert not evening_ok(D.activities["ACT-1001"], ctx, 1200, 1320)
    for aid in ("ACT-0214", "ACT-1006"):
        assert not evening_ok(D.activities[aid], ctx, 900, 1020)
    act = deepcopy(D.activities["ACT-1001"])
    act.raw["operating_hours"] = []
    assert not evening_ok(act, ctx, 900, 1020)
    act.raw["operating_hours"] = [{"open": "bad", "close": "21:30"}]
    assert not evening_ok(act, ctx, 900, 1020)
    act.raw["operating_hours"] = [{"open": "06:00", "close": "21:30", "last_admission": "14:00"}]
    assert not evening_ok(act, ctx, 900, 1020)


def test_outdoor_stays_before_base_end():
    st = setup()
    st.day.evening_until = 1260
    p = run(st)
    assert p.status == "ok"
    assert all(
        parse_hm(s.end) <= context(st).base_end
        for s in p.slots
        if s.activity_id and D.activities[s.activity_id].indoor_outdoor != "indoor"
    )


@pytest.mark.parametrize("period", ["morning", "afternoon"])
def test_include_period(period):
    st = setup(540)
    st.day.include = {"ACT-1001": period}
    p = run(st)
    assert p.status == "ok"
    assert next(s for s in p.slots if s.activity_id == "ACT-1001").slot == period


def test_dismissed_include_is_dropped():
    st = setup()
    st.day.include = {"ACT-1001": "any"}
    st.dismissed = [Dismissed(id="ACT-1001")]
    ctx = context(st)
    result = assemble(ctx, {}, [], verify_plan)
    assert "ACT-1001" in result.dropped_pins
    assert not result.plan or all(not it.act or it.act.id != "ACT-1001" for it in result.plan.items)


def test_context_extension_respects_end_time():
    st = setup()
    st.day.evening_until = 1260
    st.conditions.end_time.value = 1080
    ctx = context(st)
    assert ctx.base_end == 1004 and ctx.end == 1080 and ctx.bounds[-1] == 1080


def test_schema_limits():
    for values in (
        {"include": {str(i): "any" for i in range(5)}},
        {"want_tags": ["water"] * 4},
        {"evening_until": 1321},
    ):
        with pytest.raises(ValidationError):
            DayShape(**values)


def test_evening_include_can_wait():
    st = setup()
    st.day = DayShape(include={"ACT-1001": "evening"}, evening_until=1260, counts={"afternoon": 1})
    p = run(st)
    assert p.status == "ok"
    assert next(s for s in p.slots if s.activity_id == "ACT-1001").after_sunset


def test_includes_in_two_areas_do_not_form_a_plan():
    st = setup(540)
    from app.usecases.planning.core.gates import evaluate

    ctx = context(st)
    other = next(
        a
        for a in D.activities.values()
        if D.site_of(a).area != D.site_of(D.activities["ACT-1001"]).area
        and evaluate(a, ctx, rain_mode=False).block is None
    )
    st.day.include = {"ACT-1001": "any", other.id: "any"}
    ctx = context(st)
    result = assemble(ctx, {}, [], verify_plan)
    assert other.id not in result.dropped_pins
    assert result.plan is None


def test_include_does_not_satisfy_wanted_tag_by_itself():
    st = setup()
    st.day = DayShape(include={"ACT-1001": "any"}, want_tags=["onsen"])
    assert run(st).status != "ok"


def test_include_survives_candidate_limit(monkeypatch):
    from app.usecases.planning.core import assemble as assembly

    monkeypatch.setattr(assembly, "CANDIDATE_LIMIT", 0)
    st = setup()
    st.day.include = {"ACT-1001": "any"}
    assert [s.activity_id for s in run(st).slots if s.activity_id] == ["ACT-1001"]


def test_blocked_include_is_dropped():
    st = setup()
    st.day.include = {"ACT-1006": "any"}
    ctx = context(st)
    ctx.data = deepcopy(D)
    from dataclasses import replace

    ctx.data.activities["ACT-1006"] = replace(D.activities["ACT-1006"], status="suspended")
    result = assemble(ctx, {}, [], verify_plan)
    assert "ACT-1006" in result.dropped_pins


def test_extension_candidates_obey_evening_gate():
    from app.usecases.planning.core.assemble import Evaluator, extensions

    st = setup()
    st.day.evening_until = 1260
    ctx = context(st)
    result = assemble(ctx, {}, [], verify_plan)
    assert result.plan is not None
    for candidate, _, _ in extensions(result.plan, ctx, Evaluator(ctx), offer=True):
        it = candidate.items[-1]
        assert it.end <= ctx.base_end or evening_ok(it.act, ctx, it.begin, it.end)


def test_edit_action_is_typed_but_not_applied_here():
    from app.schemas.plan import PlanAction, Question
    from app.usecases.planning.apply.preferences import ActionError, apply_action

    action = PlanAction(kind="edit", value='{"op":"add_one"}')
    assert action.storage_fields() == {"kind": "edit", "value": '{"op":"add_one"}'}
    assert Question(kind="edit", key="edit", text="", options=[]).kind == "edit"
    with pytest.raises(ActionError, match="この操作はここでは使えません"):
        apply_action(setup(), action, today=NOW.date(), data=D, current_area=None, current_slots={})
