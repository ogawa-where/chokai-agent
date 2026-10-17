"""D1b（docs/21 §13.x）: 1枠に2件・今日の計画（過ぎた枠・day_over）。"""
from __future__ import annotations

from datetime import date as Date
from datetime import datetime, time, timedelta

import pytest

from app.crud.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanState
from app.usecases.planning.assemble import (
    PAIR_MIN_SCORE, Assembled, Item, assemble,
)
from app.usecases.planning.context import PlanContext
from app.usecases.planning.dates import JST, parse_hm
from app.usecases.planning.engine import plan
from app.usecases.planning.gates import required_minutes
from app.usecases.planning.scoring import penalty, weighted
from app.usecases.planning.verify import verify_payload, verify_plan
from planning_fakes import NOW, fair, rain, state
from test_planning_invariants import _Plan

D = get_planning_data()
OCT18 = Date(2026, 10, 18)
SEASONS = [Date(2026, 10, 18), Date(2026, 11, 21), Date(2027, 1, 16), Date(2027, 3, 20), Date(2027, 5, 15),
           Date(2027, 6, 19), Date(2027, 7, 24), Date(2027, 8, 21), Date(2027, 9, 18)]


def _pairs(p):
    out = []
    for i, s in enumerate(p.slots):
        if s.order_in_slot == 2:
            out.append((p.slots[i - 1], s))
    return out


# --- 1枠に2件 ------------------------------------------------------------------


def test_sample_day_has_a_pair_with_flat_backward_compatible_shape():
    p = plan(state(OCT18), NOW, fair(OCT18))
    pairs = _pairs(p)
    assert pairs, [(s.slot, s.title) for s in p.slots]
    nos = [s.no for s in p.slots if s.kind == "activity"]
    assert nos == list(range(1, len(nos) + 1))
    for a, b in pairs:
        assert a.slot == b.slot and a.slot in ("morning", "afternoon")
        assert a.order_in_slot == 1 and b.no == a.no + 1 and a.span == b.span == 1
        assert a.end == b.start  # 時刻が重ならない（2件目は 1件目の所要の後から）
        assert parse_hm(a.start) + required_minutes(D.activities[a.activity_id]) == parse_hm(a.end)


@pytest.mark.parametrize("day", SEASONS)
def test_pairs_follow_the_rules_across_seasons(day):
    for car in (True, False):
        for effort in ("easy", "normal", "hard"):
            st = state(day, has_car=car, effort=effort)
            ctx = PlanContext.build(D, st, NOW, fair(day))
            from app.usecases.planning.verify import verify_plan as vp

            res = assemble(ctx, {}, [], vp)
            if res.plan is None:
                continue
            tags: dict[str, int] = {}
            for it in res.plan.items:
                if it.act:
                    tags[it.act.primary_tag] = tags.get(it.act.primary_tag, 0) + 1
                if it.order != 2:
                    continue
                first = next(x for x in res.plan.items if x.start == it.start and x.order == 1)
                a, b = first.act, it.act
                assert it.start in (0, 2)
                assert 1 in (a.band, b.band) and {a.band, b.band} <= {1, 2}
                lo, hi = ctx.bounds[it.start], ctx.bounds[it.start + 1]
                assert required_minutes(a) + required_minutes(b) <= hi - lo
                assert D.site_of(a).area == D.site_of(b).area
                assert it.begin == lo + required_minutes(a) and it.end == hi
                # 埋めるためだけの体験は入れない（2件目の点が下限を超える）
                sc = weighted(it.factors, 0.0) * penalty(b, ctx, it.hits, rain_mode=res.plan.mode == "rain",
                                                         access=it.access)
                assert sc > PAIR_MIN_SCORE
            assert max(tags.values(), default=0) <= 2


def test_verify_detects_bad_pairs():
    ctx = PlanContext.build(D, state(OCT18), NOW, fair(OCT18))
    d1 = [a for a in D.activities.values() if a.band == 1 and a.dmax and a.dmax <= 60]
    d2 = [a for a in D.activities.values() if a.band == 2 and a.primary_tag != d1[0].primary_tag]

    def mk(slot, first, second):
        items = [Item(start=s, span=1) for s in range(3) if s != slot]
        items += [Item(start=slot, span=1, act=first, order=1), Item(start=slot, span=1, act=second, order=2)]
        return Assembled(area="x", mode="fair", items=items, total=0, free_slots=0)

    assert any("昼" in v for v in verify_plan(mk(1, d1[0], d1[1]), ctx))
    two_d2 = [a for a in d2 if a.primary_tag != d2[0].primary_tag]
    assert any("D1＋D1" in v for v in verify_plan(mk(0, d2[0], two_d2[0]), ctx))
    long_d2 = next(a for a in d2 if (a.dmax or 180) >= 150)
    long_d1 = next(a for a in d1 if (a.dmax or 60) >= 60 and a.primary_tag != long_d2.primary_tag)
    assert any("所要の和" in v for v in verify_plan(mk(0, long_d1, long_d2), ctx))
    # 同じ主タグが3件
    same = [a for a in D.activities.values() if a.band == 1 and a.primary_tag == "water"][:3]
    items = [Item(start=0, span=1, act=same[0]), Item(start=0, span=1, act=same[1], order=2),
             Item(start=1, span=1), Item(start=2, span=1, act=same[2])]
    assert any("同じ主タグ" in v for v in verify_plan(
        Assembled(area="x", mode="fair", items=items, total=0, free_slots=0), ctx))


def test_pin_keeps_slot_with_pairs():
    p = plan(state(OCT18), NOW, fair(OCT18))
    a, b = _pairs(p)[0]
    p2 = plan(p.plan_state, NOW, fair(OCT18),
              PlanAction(kind="pin", slot=b.slot, activity_id=b.activity_id))
    assert b.activity_id in [s.activity_id for s in p2.slots if s.slot == b.slot]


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
    now = _at(14, 20)
    ctx = PlanContext.build(D, state(TODAY), now, fair(TODAY))
    a = next(x for x in D.activities.values() if x.band == 1)
    items = [Item(start=0, span=1, act=a), Item(start=1, span=1), Item(start=2, span=1)]
    v = verify_plan(Assembled(area="x", mode="fair", items=items, total=0, free_slots=0), ctx)
    assert any("過ぎた枠" in x for x in v)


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

    from app.usecases.planning.dates import JST
    from app.usecases.planning.engine import plan as plan_fn
    from planning_fakes import unknown

    night = datetime(2026, 10, 11, 21, 0, tzinfo=JST)
    p = plan_fn(PlanState(), night, unknown(now=night))
    assert p.status == "need_date"
    assert all(c.date > night.date() for c in p.date_chips)
    morning = datetime(2026, 10, 11, 8, 0, tzinfo=JST)
    p2 = plan_fn(PlanState(), morning, unknown(now=morning))
    assert any(c.date == morning.date() for c in p2.date_chips)
