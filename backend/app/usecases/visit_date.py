"""訪問日（visit_date）として受ける日付の範囲（今日から前後 1 年。外は 422）と、保存済みの扱えない日付を読むときに未定へ戻す処理。

9999-12-31 のような日付は日の出・日没の計算（astral）が OverflowError になり、その会話の /plan が以後 500 になった（監査 B9）。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.schemas.plan import DateCond, PlanState
from app.usecases.planning.core.dates import sun_times

JST = ZoneInfo("Asia/Tokyo")
WINDOW = timedelta(days=366)


def today_jst(now: datetime | None = None) -> date:
    return (now or datetime.now(JST)).astimezone(JST).date()


def in_range(day: date, today: date) -> bool:
    return today - WINDOW <= day <= today + WINDOW


def reset_unusable(state: PlanState) -> PlanState:
    """保存済みの状態の訪問日が扱えない日付（日の出・日没の計算が落ちる）なら、未定（unknown）に戻す。

    読む側はここだけ。1 年以上前・先の日付でも計算できれば今までどおり（過去の日付は計画エンジンの「過去の日付」の扱いに任せる）。
    入力の範囲（in_range）は /plan で受けるときだけ。
    """
    day = state.conditions.visit_date.value
    if day is None:
        return state
    try:
        sun_times(day)
    except (OverflowError, ValueError):
        state.conditions.visit_date = DateCond()
    return state
