"""出発地の問いに登山口を並べる（研究者 2026-11-01：現在地 → 登山口 → 道の駅の順。冬期閉鎖の登山口は出さない）。"""
from datetime import date, datetime

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanState
from app.usecases.planning.core.origin import origin_question
from app.usecases.planning.core.plan_context import PlanContext


def labels(day):
    data = get_planning_data()
    st = PlanState()
    ctx = None
    if day is not None:
        st.conditions.visit_date.value = day
        ctx = PlanContext.build(data, st, datetime(day.year, day.month, day.day, 8, 0).astimezone(), None)
    return [o.label for o in origin_question(st, data, "ja", ctx=ctx).options]


def test_summer_order_here_trailheads_then_michinoeki():
    got = labels(date(2026, 8, 10))
    assert got[0] == "現在地"
    assert got[1:5] == ["象潟口（鉾立・5合目）", "矢島口（祓川・5合目）", "湯ノ台口（滝ノ小屋）", "吹浦口（大平）"]
    assert got[5:] == ["道の駅おおうち", "道の駅象潟", "道の駅鳥海"]


def test_winter_hides_closed_trailheads():
    assert labels(date(2026, 11, 2)) == ["現在地", "道の駅おおうち", "道の駅象潟", "道の駅鳥海"]


def test_late_spring_hides_late_opening_roads_only():
    got = labels(date(2026, 5, 20))
    assert "矢島口（祓川・5合目）" not in got and "湯ノ台口（滝ノ小屋）" not in got
    assert "象潟口（鉾立・5合目）" in got
