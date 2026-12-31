"""好みを足すのは「足し算」。

「もう少しお寺や神社も入れて」で、それまでの湿原の体験が全部入れ替わった。好みの関心が2つ以上あるときは、
件数より先に「好みの種類がいくつ入っているか」（assemble.pref_coverage）で比べる。
どの地域でも両方は入らない日（10/17 の既定の条件など）は、件数の比べ方に戻る（入れ替わることがある）。
"""

from __future__ import annotations

from datetime import date as Date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Interest, PlanAction
from app.usecases.planning.core.assemble import Item, pref_coverage
from app.usecases.planning.core.gates import evaluate
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import NOW, fair, state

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
    from app.usecases.planning.run.engine import plan as _plan
    from tests.support.planning_fakes import NOW as _NOW
    from tests.support.planning_fakes import fair as _fair
    from tests.support.planning_fakes import state as _state

    d = _D(2026, 10, 17)
    st = _state(d)
    st.interests["wetland_forest"] = Interest(mean=2.0, n=1.0, status="confirmed")
    st.interests["faith_history"] = Interest(mean=2.0, n=1.0, status="confirmed")
    p = _plan(st, _NOW, _fair(d))
    tags = {s.interest_label for s in p.slots if s.kind == "activity"}
    both = {"湿原・森・花", "歴史・信仰・祭り"} <= tags
    assert both or any("一緒に組める体験がありませんでした" in n for n in (d.text for d in p.decisions))


# 「◯◯を中心に」のチップ（好みを同じ地域で一緒に組めない日）


def _uncombinable(tags, d=None):
    from datetime import date as _D

    from app.usecases.planning.apply.preferences import observe
    from app.usecases.planning.run.engine import plan as _plan
    from tests.support.planning_fakes import NOW as _NOW
    from tests.support.planning_fakes import fair as _fair
    from tests.support.planning_fakes import state as _state

    d = d or _D(2026, 10, 17)
    st = _state(d)
    for t in tags:
        observe(st, t, 2, 1, status="confirmed")
    return d, _plan(st, _NOW, _fair(d))


def test_focus_chips_offered_when_liked_tags_cannot_be_combined():
    _, p = _uncombinable(("wetland_forest", "faith_history"))
    note = next(n for n in (d.text for d in p.decisions) if "一緒に組める体験がありませんでした" in n)
    ids = [c.id for c in p.chips]
    assert {"focus:wetland_forest", "focus:faith_history"} <= set(ids)
    labels = {c.id: c.label for c in p.chips}
    assert labels["focus:wetland_forest"] == "湿原・森・花を中心に"
    assert "「湿原・森・花を中心に」" in note and "「歴史・信仰・祭りを中心に」" in note
    # 注記が名指しする「ほかの地域で」も4つの上限で落ちない
    if "ほかの地域で" in note:
        assert "other_area" in ids
    assert len(ids) <= 4


def test_focus_chips_include_the_tag_that_was_left_out():
    """好みが3つでも、入らなかった関心を中心に選べる。"""
    from datetime import date as _D

    _, p = _uncombinable(("onsen", "snow", "faith_history"), _D(2026, 10, 18))
    note = next(n for n in (d.text for d in p.decisions) if "一緒に組める体験がありませんでした" in n)
    missing_label = note.split("は、")[0]
    focus = [c for c in p.chips if c.id.startswith("focus:")]
    assert len(focus) == 2
    assert any(c.label == f"{missing_label}を中心に" for c in focus)


def test_no_focus_chips_when_liked_tags_combine():
    from datetime import date as _D

    _, p = _uncombinable(("wetland_forest", "water"), _D(2026, 10, 18))
    assert not any("一緒に組める" in n for n in (d.text for d in p.decisions))
    assert not any(c.id.startswith("focus:") for c in p.chips)


def test_focus_chip_makes_the_tag_dominant_and_lowers_the_other():
    from app.schemas.plan import PlanAction
    from app.usecases.planning.core.assemble import LIKED_MIN
    from app.usecases.planning.run.engine import plan as _plan
    from tests.support.planning_fakes import NOW as _NOW
    from tests.support.planning_fakes import fair as _fair

    d, p = _uncombinable(("wetland_forest", "faith_history"))
    p2 = _plan(p.plan_state, _NOW, _fair(d), PlanAction(kind="chip", chip_id="focus:faith_history"))
    it = p2.plan_state.interests
    assert it["faith_history"].mean == 2.0 and it["faith_history"].status == "confirmed"
    assert 0 < it["wetland_forest"].mean < LIKED_MIN and it["wetland_forest"].status == "confirmed"
    assert p2.change_note.startswith("歴史・信仰・祭りを中心にしました（湿原・森・花は控えめに）")
    labels = [s.interest_label for s in p2.slots if s.kind == "activity"]
    assert "歴史・信仰・祭り" in labels
    assert not any("一緒に組める" in n for n in (d.text for d in p2.decisions))  # 好みが1つになったので注記は出ない
    assert p2.plan_state.history[-1].target == "focus:faith_history"
    assert "wetland_forest" in p2.plan_state.history[-1].change


def test_focus_chip_rejects_unknown_tag_and_clears_avoid():
    from datetime import date as _D

    from app.catalog.activity_store import get_planning_data
    from app.schemas.plan import Interest, PlanAction
    from app.usecases.planning.apply.preferences import ActionError, apply_action
    from tests.support.planning_fakes import state as _state

    data = get_planning_data()
    st = _state(_D(2026, 10, 17))
    st.interests["water"] = Interest(mean=0.0, n=1.0, status="confirmed", avoid=True)
    st.interests["food"] = Interest(mean=2.0, n=1.0, status="confirmed", avoid=True)  # 外した関心は下げない
    kw = dict(today=_D(2026, 10, 11), data=data, current_area=None, current_slots={})
    with pytest.raises(ActionError):
        apply_action(st, PlanAction(kind="chip", chip_id="focus:nope"), **kw)
    r = apply_action(st, PlanAction(kind="chip", chip_id="focus:water"), **kw)
    assert r.state.interests["water"].avoid is False and r.state.interests["water"].mean > 0
    assert r.state.interests["food"].mean == 2.0
    assert st.interests["water"].avoid is True  # 元の状態は変えない
