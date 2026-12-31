"""計画エンジンのテスト用の材料（固定の現在時刻・作り物の気象）。ネットワークは使わない。"""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime, timedelta

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanState
from app.schemas.weather import DayForecast, VolcanoStatus, WarningItem, WeatherContext
from app.usecases.planning.core.dates import JST

D = get_planning_data()
DATA = D
NOW = datetime(2026, 10, 11, 10, 0, tzinfo=JST)
MUNICIPALITIES = ("にかほ市", "由利本荘市", "遊佐町", "酒田市")
PREFS = ("050000", "060000")


def _fc(day: Date, code: str, text: str, pop: int, temp: float) -> dict[str, list[DayForecast]]:
    return {
        p: [
            DayForecast(
                date=day + timedelta(days=i),
                weather_code=code,
                weather_text=text,
                pop=pop,
                temp_max=temp,
                source_area=p,
            )
            for i in range(-1, 2)
        ]
        for p in PREFS
    }


def fair(day: Date, temp: float = 20.0, now: datetime = NOW) -> WeatherContext:
    return WeatherContext(
        forecasts=_fc(day, "100", "晴れ", 10, temp), fetched_at=now, forecast_ok=True, warnings_ok=True, volcano_ok=True
    )


def rain(day: Date, now: datetime = NOW) -> WeatherContext:
    return WeatherContext(
        forecasts=_fc(day, "300", "雨", 80, 15.0), fetched_at=now, forecast_ok=True, warnings_ok=True, volcano_ok=True
    )


def warning_all(day: Date, level: str = "warning", kind: str = "大雨", now: datetime = NOW) -> WeatherContext:
    w = [WarningItem(municipality=m, kind=kind, level=level, name=f"{kind}{level}") for m in MUNICIPALITIES]
    return WeatherContext(
        forecasts=_fc(day, "300", "大雨", 90, 15.0),
        warnings=w,
        fetched_at=now,
        forecast_ok=True,
        warnings_ok=True,
        volcano_ok=True,
    )


def volcano(day: Date, level: int = 2, now: datetime = NOW) -> WeatherContext:
    return WeatherContext(
        forecasts=_fc(day, "100", "晴れ", 10, 20.0),
        fetched_at=now,
        volcano=VolcanoStatus(level=level, has_warning=True, headline="火口周辺警報"),
        forecast_ok=True,
        warnings_ok=True,
        volcano_ok=True,
    )


def unknown(day: Date | None = None, now: datetime = NOW) -> WeatherContext:
    return WeatherContext(fetched_at=now, errors=["offline"], volcano=VolcanoStatus(level=None))


def state(day: Date | None, **cond) -> PlanState:
    """条件を指定した状態。値を指定した条件は confirmed。"""
    st = PlanState()
    if day is not None:
        st.conditions.visit_date.value = day
        st.conditions.visit_date.status = "confirmed"
    for k, v in cond.items():
        c = getattr(st.conditions, k)
        c.value = v
        c.status = "confirmed"
    return st
