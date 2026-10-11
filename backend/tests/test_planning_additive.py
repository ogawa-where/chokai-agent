"""好みを足すのは「足し算」（Stage 2 の確認で見つかった誤り）。

「もう少しお寺や神社も入れて」で、それまでの湿原の体験が全部入れ替わった。好みの関心が2つ以上あるときは、
件数より先に「好みの種類がいくつ入っているか」（assemble.pref_coverage）で比べる。
どの地域でも両方は入らない日（10/17 の既定の条件など）は、件数の比べ方に戻る（入れ替わることがある）。
"""
from __future__ import annotations

from datetime import date as Date

import pytest

from app.crud.activity_store import get_planning_data
from app.schemas.plan import Interest, PlanAction
from app.usecases.planning.assemble import Item, pref_coverage
from app.usecases.planning.context import PlanContext
from app.usecases.planning.engine import plan
from app.usecases.planning.gates import evaluate
from planning_fakes import NOW, fair, state

D = get_planning_data()
WET, FAITH = "wetland_forest", "faith_history"


def _tags(p) -> set[str]:
    return {D.activities[s.activity_id].primary_tag for s in p.slots if s.activity_id}


def _areas_with_both(st, day) -> list[str]:
    """判定を通る、湿原が主タグの体験と寺社が主タグの体験が、同じ地域にある地域。"""
    ctx = PlanContext.build(D, st, NOW, fair(day))
    have: dict[str, set[str]] = {}
    for a in D.activities.values():
        if a.primary_tag not in (WET, FAITH):
            continue
        e = evaluate(a, ctx, rain_mode=False)
        if e.block is None and e.placements:
            have.setdefault(D.site_of(a).area, set()).add(a.primary_tag)
    return [ar for ar, t in have.items() if t == {WET, FAITH}]


def _wetland_then_faith(day):
    p = plan(state(day), NOW, fair(day))
    p = plan(p.plan_state, NOW, fair(day), PlanAction(kind="chip", chip_id=f"more:{WET}"))
    first = p
    p = plan(p.plan_state, NOW, fair(day), PlanAction(kind="chip", chip_id=f"more:{FAITH}"))
    return first, p


@pytest.mark.parametrize("day", [Date(2026, 10, 17), Date(2027, 5, 21), Date(2027, 6, 10), Date(2027, 8, 1)])
def test_adding_interest_keeps_previous_liked_tag_when_feasible(day):
    first, p = _wetland_then_faith(day)
    assert WET in _tags(first)
    both = _areas_with_both(p.plan_state, day)
    if both:
        assert {WET, FAITH} <= _tags(p), (day, both, [s.title for s in p.slots])
    else:
        # どの地域でも両方は入らない（10/17: 寺社は遊佐・本荘、湿原は象潟・矢島）。好みのどちらかは入る
        assert _tags(p) & {WET, FAITH}


def test_oct17_defaults_is_infeasible_and_keeps_wetland():
    """10/17・既定の条件: 湿原と寺社を同じ地域で組めない。湿原の体験は残る（件数で象潟が勝つ）。"""
    day = Date(2026, 10, 17)
    _, p = _wetland_then_faith(day)
    assert _areas_with_both(p.plan_state, day) == []
    assert WET in _tags(p)


def test_pref_coverage_counts_kinds_not_items():
    st = state(Date(2027, 6, 10))
    st.interests[WET] = Interest(mean=2.0, n=2.0, status="confirmed")
    st.interests[FAITH] = Interest(mean=2.0, n=2.0, status="confirmed")
    ctx = PlanContext.build(D, st, NOW, fair(Date(2027, 6, 10)))
    wet = [a for a in D.activities.values() if a.primary_tag == WET and a.band <= 2][:2]
    faith = next(a for a in D.activities.values() if a.primary_tag == FAITH and a.band <= 2)
    two_wet = [Item(start=0, span=1, act=wet[0]), Item(start=2, span=1, act=wet[1])]
    mixed = [Item(start=0, span=1, act=wet[0]), Item(start=2, span=1, act=faith)]
    assert pref_coverage(mixed, ctx) > pref_coverage(two_wet, ctx)
    # 好みが1つだけなら種類では比べない（従来の件数の比べ方）
    st.interests.pop(FAITH)
    ctx1 = PlanContext.build(D, st, NOW, fair(Date(2027, 6, 10)))
    assert pref_coverage(two_wet, ctx1) == pref_coverage(mixed, ctx1) == 0.0


def test_note_when_liked_tags_cannot_be_combined():
    """好みが2つ以上で、この日の地域に全部入らないときは、その旨を注記する。"""
    from datetime import date as _D

    from app.schemas.plan import Interest
    from app.usecases.planning.engine import plan as _plan
    from planning_fakes import NOW as _NOW, fair as _fair, state as _state

    d = _D(2026, 10, 17)
    st = _state(d)
    st.interests["wetland_forest"] = Interest(mean=2.0, n=1.0, status="confirmed")
    st.interests["faith_history"] = Interest(mean=2.0, n=1.0, status="confirmed")
    p = _plan(st, _NOW, _fair(d))
    tags = {s.interest_label for s in p.slots if s.kind == "activity"}
    both = {"湿原・森・花", "歴史・信仰・祭り"} <= tags
    assert both or any("一緒に組める体験がありませんでした" in n for n in p.notes)
