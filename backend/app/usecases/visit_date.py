"""訪問日（visit_date）として受ける日付の範囲（今日から前後 1 年）。範囲の外は 422、保存済みの外れた値は読むときに未定へ戻す。

9999-12-31 のような日付は日の出・日没の計算（astral）が OverflowError になり、その会話の /plan が以後 500 になった（監査 B9）。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.schemas.plan import DateCond, PlanState

JST = ZoneInfo("Asia/Tokyo")
WINDOW = timedelta(days=366)


def today_jst(now: datetime | None = None) -> date:
    return (now or datetime.now(JST)).astimezone(JST).date()


def in_range(day: date, today: date) -> bool:
    return today - WINDOW <= day <= today + WINDOW


def reset_out_of_range(state: PlanState, today: date | None = None) -> PlanState:
    """保存済みの状態の訪問日が範囲の外なら、未定（unknown）に戻す。範囲内ならそのまま返す。"""
    day = state.conditions.visit_date.value
    if day is not None and not in_range(day, today or today_jst()):
        state.conditions.visit_date = DateCond()
    return state
