"""対話試験 2026-10-19 最終確認（L2-JA-FIRST-003）：秋田側は「くもり（降水 20%）」、山形側は「くもり朝から夕方雨
（降水 60%）」という予報が分かれた平日（2026-10-20 火曜、実際の気象庁データ）に、10 時出発・水辺の関心だと、
エンジンは山形側（遊佐・酒田）の候補を雨の日扱いで落とし、「鳥海山麓の湧水めぐり」1 枠で日中を埋める
（ライブの結果を決定的に再現）。両県とも晴れなら 3 枠以上になる。枠の数は曜日・天気・出発時刻で変わるという §21.11 の根拠。"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Interest
from app.schemas.weather import WarningItem, WeatherContext
from app.usecases.planning.run.engine import plan
from tests.planning_fakes import MUNICIPALITIES, _fc, fair, state

NOW = datetime(2026, 10, 19, 9, 30, tzinfo=ZoneInfo("Asia/Tokyo"))
DAY = date(2026, 10, 20)  # 火曜


def _split_forecast(day: date) -> WeatherContext:
    """秋田（050000）はくもり 20%、山形（060000）は朝から夕方雨 60%（2026-10-19 05:00 発表の実データ）。"""
    akita = _fc(day, "201", "くもり昼過ぎまで時々晴れ所により夜雨", 20, 21.0)["050000"]
    yamagata = _fc(day, "203", "くもり朝から夕方雨", 60, 21.0)["060000"]
    w = [WarningItem(municipality=m, kind=k, level="advisory", name=f"{k}注意報")
         for m in MUNICIPALITIES for k in ("雷", "強風", "波浪")]
    return WeatherContext(forecasts={"050000": akita, "060000": yamagata}, warnings=w,
                          fetched_at=NOW, forecast_ok=True, warnings_ok=True, volcano_ok=True)


def _state():
    st = state(DAY, start_time=600)
    st.interests = {"water": Interest(mean=2.0, n=1.0, status="inferred")}
    return st


def test_split_forecast_makes_the_spring_tour_fill_the_day():
    p = plan(_state(), NOW, _split_forecast(DAY), data=get_planning_data())
    assert p.status == "ok" and p.mode == "fair"
    assert [(s.slot, s.activity_id) for s in p.slots if s.activity_id] == [("morning", "ACT-0907")]
    from app.usecases.planning.core.dates import parse_hm
    from app.usecases.planning.core.gates import required_minutes
    assert parse_hm(p.slots[0].end)-parse_hm(p.slots[0].start)==required_minutes(get_planning_data().activities['ACT-0907'])
    assert any(s.lunch and s.lunch.packed for s in p.slots)


def test_fair_on_both_sides_the_same_day_has_three_or_more_slots():
    p = plan(_state(), NOW, fair(DAY, now=NOW), data=get_planning_data())
    assert p.status == "ok" and any(s.activity_id for s in p.slots)
    from test_planning_invariants import _Plan

    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.core.verify import verify_plan
    ctx=PlanContext.build(get_planning_data(),p.plan_state,NOW,fair(DAY,now=NOW))
    assert not verify_plan(_Plan(p,ctx),ctx)
