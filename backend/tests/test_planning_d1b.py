"""D1b（docs/21 §13.x）: 1枠に2件・今日の計画（過ぎた枠・day_over）。"""
from __future__ import annotations

from datetime import date as Date
from datetime import datetime, time, timedelta

import pytest
from planning_fakes import NOW, fair, rain, state
from test_planning_invariants import _Plan

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanState
from app.usecases.planning.core.assemble import (
    Assembled,
    Item,
    assemble,
)
from app.usecases.planning.core.dates import JST, parse_hm
from app.usecases.planning.core.gates import required_minutes
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.scoring import penalty, weighted
from app.usecases.planning.core.verify import verify_payload, verify_plan
from app.usecases.planning.run.engine import plan

D = get_planning_data()
OCT18 = Date(2026, 10, 18)
SEASONS = [Date(2026, 10, 18), Date(2026, 11, 21), Date(2027, 1, 16), Date(2027, 3, 20), Date(2027, 5, 15),
           Date(2027, 6, 19), Date(2027, 7, 24), Date(2027, 8, 21), Date(2027, 9, 18)]


def _pairs(p):
    acts = [s for s in p.slots if s.activity_id]
    return [(a, b) for a, b in zip(acts, acts[1:]) if a.slot == b.slot]


# --- 1枠に2件 ------------------------------------------------------------------


def test_sample_day_has_a_pair_with_flat_backward_compatible_shape():
    st = state(OCT18, has_car=True)
    st.day.pace = "full"
    p = plan(st, NOW, fair(OCT18))
    acts = [s for s in p.slots if s.activity_id]
    assert 1 <= len(acts) <= 4
    stays = sorted(
        (s for s in p.slots if s.kind in ("activity", "lunch")),
        key=lambda s: (parse_hm(s.start), s.order_in_slot),
    )
    assert [s.no for s in stays] == list(range(1, len(stays) + 1))
    assert all(s.no == 0 for s in p.slots if s.kind not in ("activity", "lunch"))
    for s in acts:
        assert 1 <= s.order_in_slot <= 6
        assert parse_hm(s.end)-parse_hm(s.start) == required_minutes(D.activities[s.activity_id])
    for a,b in zip(acts,acts[1:]):
        assert parse_hm(b.start) >= parse_hm(a.end)+(b.travel_minutes or 0)



@pytest.mark.parametrize("day", SEASONS)
def test_pairs_follow_the_rules_across_seasons(day):
    for car in (True, False):
        for effort in ("easy", "normal", "hard"):
            st = state(day, has_car=car, effort=effort)
            ctx = PlanContext.build(D, st, NOW, fair(day))
            res = assemble(ctx, {}, [], verify_plan)
            if res.plan is None:
                continue
            assert verify_plan(res.plan,ctx) == []
            tags = {}
            acts = [it for it in res.plan.items if it.act]
            assert 1 <= len(acts) <= 4
            for it in acts:
                tags[it.act.primary_tag] = tags.get(it.act.primary_tag,0)+1
                assert it.end-it.begin == required_minutes(it.act)
                assert D.site_of(it.act).area == res.plan.area
            for a,b in zip(acts,acts[1:]):
                assert b.begin >= a.end+(b.travel or 0)
            assert max(tags.values())<=2



def test_verify_detects_bad_pairs():
    from dataclasses import replace
    ctx = PlanContext.build(D,state(OCT18,has_car=True),NOW,fair(OCT18))
    res = assemble(ctx,{},[],verify_plan)
    assert res.plan
    items = [replace(it) for it in res.plan.items]
    acts = [it for it in items if it.act]
    assert len(acts)>=2
    acts[1].begin = acts[0].begin
    assert "overlap or outside day" in verify_plan(replace(res.plan,items=items),ctx)
    # Duplicate a site/activity and exceed the same-primary-tag cap independently.
    items = [*res.plan.items,replace(acts[0]),replace(acts[0])]
    violations = verify_plan(replace(res.plan,items=items),ctx)
    assert any("同じ主タグ" in v for v in violations)
    assert any("同じ代表点" in v for v in violations)



def test_pin_keeps_slot_with_pairs():
    st = state(OCT18,has_car=True); st.day.pace="full"
    p = plan(st,NOW,fair(OCT18))
    b = next(s for s in p.slots if s.activity_id)
    p2 = plan(p.plan_state,NOW,fair(OCT18),PlanAction(kind="pin",slot=b.slot,activity_id=b.activity_id))
    assert b.activity_id in [s.activity_id for s in p2.slots if s.slot==b.slot]



# --- 今日の計画 ------------------------------------------------------------------


TODAY = Date(2026, 10, 11)


def _at(hh, mm, day=TODAY):
    return datetime.combine(day, time(hh, mm), tzinfo=JST)


def test_today_before_nine_is_unchanged():
    now = _at(7, 0)
    st = state(TODAY)
    st.prompted_time = True  # 出発時刻はもう聞いた（聞く方は test_planning_time）
    p = plan(st, now, fair(TODAY, now=now))
    assert p.status == "ok" and p.slots[0].slot == "morning" and p.slots[0].start == "9:00"


def test_today_drops_passed_slots_and_starts_now():
    now = _at(12, 25)
    p = plan(state(TODAY), now, fair(TODAY, now=now))
    assert p.status == "ok"
    assert "morning" not in {s.slot for s in p.slots}
    assert p.slots[0].start == "12:30"  # 10分単位に切り上げ
    assert all(parse_hm(s.start) >= 12 * 60 + 30 for s in p.slots)
    now = _at(14, 20)
    p = plan(state(TODAY), now, fair(TODAY, now=now))
    assert {s.slot for s in p.slots} == {"afternoon"} and p.slots[0].start == "14:20"


def test_today_after_day_end_is_day_over_with_chips_from_tomorrow():
    now = _at(16, 40)
    p = plan(state(TODAY), now, fair(TODAY, now=now))
    assert p.status == "day_over" and not p.slots
    assert p.date_chips and all(c.date > TODAY for c in p.date_chips)
    assert any("今日の行程の時間は過ぎています" in n for n in p.notes)
    ctx = PlanContext.build(D, p.plan_state, now, fair(TODAY))
    assert verify_payload(p, ctx) == []
    # 日付チップを押せば組める
    c = p.date_chips[0]
    p2 = plan(p.plan_state, now, fair(c.date, now=now),
              PlanAction(kind="set_condition", key="visit_date", value=c.date.isoformat()))
    assert p2.status == "need_time"  # 明日で出発が未定なら、時刻を聞いてから組む（§5.2）
    p3 = plan(p2.plan_state, now, fair(c.date, now=now), PlanAction(kind="chip", chip_id="time:780"))
    assert p3.status == "ok" and p3.slots


def test_verify_detects_item_in_passed_slot():
    now = _at(14,20)
    ctx = PlanContext.build(D,state(TODAY),now,fair(TODAY))
    a = next(x for x in D.activities.values() if x.band==1)
    items = [Item(start=0,span=1,act=a,begin=540,end=600)]
    v=verify_plan(Assembled(area="x",mode="fair",items=items,total=0,free_slots=0),ctx)
    assert "overlap or outside day" in v



def test_same_day_sweep_has_no_violations():
    """当日の時刻を変えて組み、検査器で違反0件（T2 の当日版）。"""
    violations = []
    for i in range(0, 365, 15):
        day = TODAY + timedelta(days=i)
        for hh, mm in ((9, 30), (11, 5), (12, 30), (13, 10), (15, 0), (16, 0)):
            now = _at(hh, mm, day)
            for car in (True, False):
                for wf in (fair, rain):
                    w = wf(day, now=now)
                    p = plan(state(day, has_car=car), now, w, data=D)
                    ctx = PlanContext.build(D, p.plan_state, now, w)
                    v = verify_payload(p, ctx)
                    if p.status == "ok":
                        v += verify_plan(_Plan(p, ctx), ctx)
                    if v:
                        violations.append((day, hh, mm, car, wf.__name__, v[:3]))
    assert not violations, violations[:10]


def test_need_date_chips_skip_today_after_day_end():
    """夜に日付を聞くとき、日付の候補に「今日」を出さない（選ぶと「過ぎています」になるため）。"""
    from datetime import datetime

    from planning_fakes import unknown

    from app.usecases.planning.core.dates import JST
    from app.usecases.planning.run.engine import plan as plan_fn

    night = datetime(2026, 10, 11, 21, 0, tzinfo=JST)
    p = plan_fn(PlanState(), night, unknown(now=night))
    assert p.status == "need_date"
    assert all(c.date > night.date() for c in p.date_chips)
    morning = datetime(2026, 10, 11, 8, 0, tzinfo=JST)
    p2 = plan_fn(PlanState(), morning, unknown(now=morning))
    assert any(c.date == morning.date() for c in p2.date_chips)
