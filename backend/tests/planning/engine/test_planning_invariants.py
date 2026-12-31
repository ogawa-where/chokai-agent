"""安全の不変条件と、計画が決定的であること。

日付×条件×天気で全部計画し、判定とは別に書いた検査器（verify）で、除外すべき体験が枠に
入っていないか・必須の注意が欠けていないかを調べる。違反0件が合格。
既定の実行は3日おき（約1/3）。-m slow で365日すべて。
"""

from __future__ import annotations

from collections import Counter
from datetime import date as Date
from datetime import datetime, time, timedelta

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.verify import verify_payload, verify_plan
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import fair, rain, state, unknown, volcano, warning_all

START = Date(2026, 10, 12)
DAYS = 365
PEOPLE = {
    "adults2": {},
    "solo": {"party_size": 1},
    "kids_el_low": {"party_size": 3, "youngest": "elementary_low"},
    "senior75": {"has_75plus": True},
}
WEATHER = {"fair": fair, "rain": rain, "warning": warning_all, "volcano2": volcano, "unknown": unknown}


class _Plan:
    """payload の枠から verify_plan 用の組を作り直す（出力そのものを検査する）。"""

    def __init__(self, payload, ctx):
        from app.usecases.planning.core.assemble import Item
        from app.usecases.planning.core.dates import parse_hm
        from app.usecases.planning.core.plan_context import Hit
        from app.usecases.planning.core.templates import T

        self.mode = payload.mode
        self.items = []
        idx = {"morning": 0, "lunch": 1, "afternoon": 2}
        common = {r for n in payload.day_checks for r in (n.rule_id, *n.merged_rule_ids)}
        for s in payload.slots:
            act = ctx.data.activities.get(s.activity_id) if s.activity_id else None
            ids = {r for n in s.notices for r in (n.rule_id, *n.merged_rule_ids)} | common
            hits = [Hit(ctx.data.rules.get(r) or T[r]) for r in sorted(ids)]
            access = [Hit(T["PLAN-ACCESS"])] * len(s.access_notes)
            self.items.append(
                Item(
                    start=idx[s.slot],
                    span=s.span,
                    act=act,
                    hits=hits,
                    access=access,
                    order=s.order_in_slot,
                    begin=parse_hm(s.start),
                    end=parse_hm(s.end),
                    kind="lunch" if s.lunch else s.kind,
                    packed=bool(s.lunch and s.lunch.packed),
                    spot=ctx.data.lunch_spots.get(s.lunch.spot_id) if s.lunch else None,
                    travel=s.travel_minutes,
                    travel_est=s.travel_estimated,
                )
            )


def _run(days_step: int):
    data = get_planning_data()
    empty = Counter()
    total = Counter()
    violations = []
    for i in range(0, DAYS, days_step):
        day = START + timedelta(days=i)
        # 当日の朝に組む（警報は今日・明日の計画にだけ当たる）
        now = datetime.combine(day, time(7, 0), tzinfo=JST)
        for car in (True, False):
            for pname, people in PEOPLE.items():
                for effort in ("easy", "normal", "hard"):
                    for wname, wf in WEATHER.items():
                        st = state(day, has_car=car, effort=effort, **people)
                        st.prompted_time = True  # 出発時刻はもう聞いた（今朝の計画を need_time にせず検査する）
                        w = wf(day, now=now)
                        p = plan(st, now, w, data=data)
                        ctx = PlanContext.build(data, p.plan_state, now, w)
                        v = (verify_plan(_Plan(p, ctx), ctx) if p.status == "ok" else []) + verify_payload(p, ctx)
                        assert p.status != "ok" or any(s.activity_id for s in p.slots)
                        key = (day.isoformat(), car, pname, effort, wname)
                        if v:
                            violations.append((key, v[:3]))
                        season = f"{day.month:02d}"
                        total[season] += 1
                        if not any(s.kind == "activity" for s in p.slots):
                            empty[season] += 1
    return violations, empty, total


def _report(empty, total):
    return {m: f"{empty[m]}/{total[m]}" for m in sorted(total)}


def test_safety_invariants_sampled(capsys):
    violations, empty, total = _run(days_step=3)
    with capsys.disabled():
        print("\n空のプラン（月: 空/全）", _report(empty, total))
    assert not violations, violations[:10]


@pytest.mark.slow
def test_safety_invariants_full_year(capsys):
    violations, empty, total = _run(days_step=1)
    with capsys.disabled():
        print("\n空のプラン（月: 空/全）", _report(empty, total))
    assert not violations, violations[:10]


# 出発・終了時刻の格子。None は既定（9:00・17:00 と日の入りの早い方）
TIME_GRID = [(st, en) for st in (9 * 60, 13 * 60, 15 * 60, 16 * 60 + 40) for en in (12 * 60 + 30, 15 * 60, None)]


def _run_time_grid(days_step: int):
    """出発・終了時刻を振って計画し、verify で違反0を確かめる（日付×車×天気×格子）。"""
    data = get_planning_data()
    violations = []
    n = 0
    for i in range(0, DAYS, days_step):
        day = START + timedelta(days=i)
        now = datetime.combine(day, time(7, 0), tzinfo=JST)
        for car in (True, False):
            for wname in ("fair", "rain"):
                for start, end in TIME_GRID:
                    kw = {"start_time": start} | ({"end_time": end} if end is not None else {})
                    st = state(day, has_car=car, **kw)
                    w = WEATHER[wname](day, now=now)
                    p = plan(st, now, w, data=data)
                    ctx = PlanContext.build(data, p.plan_state, now, w)
                    v = (verify_plan(_Plan(p, ctx), ctx) if p.status == "ok" else []) + verify_payload(p, ctx)
                    assert p.status != "ok" or any(s.activity_id for s in p.slots)
                    n += 1
                    if v:
                        violations.append(((day.isoformat(), car, wname, start, end), v[:3]))
    return violations, n


def test_safety_invariants_time_grid_sampled():
    violations, n = _run_time_grid(days_step=3)
    assert n > 0
    assert not violations, violations[:10]


@pytest.mark.slow
def test_safety_invariants_time_grid_full_year(capsys):
    violations, n = _run_time_grid(days_step=1)
    with capsys.disabled():
        print(f"\n出発・終了時刻の格子: {n} 件")
    assert not violations, violations[:10]


def test_deterministic_same_input_same_json():
    """同じ入力で2回計画し、JSON が一致する。"""
    from tests.support.planning_fakes import NOW

    for day in (Date(2026, 10, 18), Date(2027, 1, 16), Date(2027, 5, 3), Date(2027, 8, 1)):
        for w in (fair(day), rain(day), unknown()):
            st = state(day)
            a = plan(st, NOW, w).model_dump_json()
            b = plan(st.model_copy(deep=True), NOW, w).model_dump_json()
            assert a == b


def test_safety_invariants_hot_days():
    """暑い日（GATE-WX-7 の 31℃・35℃の両方）も違反0件。35℃以上の午後の低標高の屋外には強い文が付く。"""
    data = get_planning_data()
    violations, strong = [], 0
    for i in range(0, 77, 4):  # 7/1〜9/15
        day = Date(2027, 7, 1) + timedelta(days=i)
        now = datetime.combine(day, time(7, 0), tzinfo=JST)
        for car in (True, False):
            for pname, people in PEOPLE.items():
                for temp in (32.0, 36.0):
                    st = state(day, has_car=car, **people)
                    st.pinned = {
                        "afternoon": "ACT-0106"
                    }  # Exercise outdoor heat advice after 13:00 even when scoring prefers indoor stops.
                    st.prompted_time = True  # 出発時刻はもう聞いた（今朝の計画を need_time にせず検査する）
                    w = fair(day, temp=temp, now=now)
                    p = plan(st, now, w, data=data)
                    ctx = PlanContext.build(data, p.plan_state, now, w)
                    v = (verify_plan(_Plan(p, ctx), ctx) if p.status == "ok" else []) + verify_payload(p, ctx)
                    assert p.status != "ok" or any(s.activity_id for s in p.slots)
                    if v:
                        violations.append(((day.isoformat(), car, pname, temp), v[:3]))
                    for s in p.slots:
                        for n in s.notices:
                            if n.rule_id == "GATE-WX-7" or "GATE-WX-7" in n.merged_rule_ids:
                                assert ("35℃以上" in n.what) is (temp >= 35), (day, temp, n.what)
                                strong += temp >= 35
    assert not violations, violations[:10]
    assert strong > 0
