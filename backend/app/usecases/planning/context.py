"""計画1回分の文脈（条件・天気・日の入り）と、判定の結果の型（docs/21 §3〜§5）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as Date
from datetime import datetime, timedelta

from app.crud.activity_store import Activity, PlanningData, Rule
from app.crud.jma_client import forecast_for, is_rainy
from app.schemas.plan import Interest, PlanState
from app.schemas.weather import DayForecast, WeatherContext
from app.usecases.planning.dates import JST, SunTimes, is_holiday, sun_times

SLOT_NAMES = ("morning", "lunch", "afternoon")
SLOT_LABELS = {"morning": "午前", "lunch": "昼", "afternoon": "午後"}
DAY_START = 9 * 60
LUNCH_START = 12 * 60
LUNCH_END = 13 * 60
DAY_END_MAX = 17 * 60

# 体力の段階 → (fitness の上限, difficulty の上限)（§6.2）。L5 はどの段階でも出さない
EFFORT_CAPS = {"easy": (2, 1), "normal": (3, 2), "hard": (5, 4)}
EFFORT_LABELS = {"easy": "らく", "normal": "ふつう", "hard": "しっかり"}
EFFORT_DESC = {"easy": "木道や遊歩道を1〜2時間", "normal": "山道を3〜5時間", "hard": "6時間以上の登山"}
# 区分の上限（§5.2「無ければ区分の上限」）。D4 は「1日を占有する」ので6時間とした（実装メモ §13）
BAND_DEFAULT_MINUTES = {1: 60, 2: 180, 3: 360, 4: 360}


@dataclass(frozen=True)
class Hit:
    """規則1件の結果。block=True は除外、False は注意・確認として添える。"""

    rule: Rule
    block: bool = False
    what: str | None = None
    do: str | None = None
    why: str | None = None
    link_id: str | None = None

    @property
    def level(self) -> str:
        return self.rule.level

    @property
    def text_what(self) -> str:
        return self.what if self.what is not None else self.rule.what


@dataclass
class Evaluated:
    """体験1件の判定結果。placements は置ける (開始枠, 枠数) → その置き方の時刻つき注意。"""

    act: Activity
    block: Hit | None = None
    notices: list[Hit] = field(default_factory=list)
    access: list[Hit] = field(default_factory=list)
    placements: dict[tuple[int, int], list[Hit]] = field(default_factory=dict)


@dataclass
class PlanContext:
    data: PlanningData
    day: Date
    now: datetime
    party: int
    youngest: str
    has_75plus: bool
    has_car: bool
    pets: bool
    wheelchair: bool
    effort: str
    difficulty_cap: int | None
    interests: dict[str, Interest]
    avoid: frozenset[str]
    dismissed: frozenset[str]
    weather: WeatherContext | None
    weather_mode: str
    sun: SunTimes
    holiday: bool

    @classmethod
    def build(cls, data: PlanningData, state: PlanState, now: datetime,
              weather: WeatherContext | None) -> "PlanContext":
        c = state.conditions
        day = c.visit_date.value
        assert day is not None
        return cls(
            data=data, day=day, now=now.astimezone(JST), party=c.party_size.value,
            youngest=c.youngest.value, has_75plus=c.has_75plus.value, has_car=c.has_car.value,
            pets=c.pets.value, wheelchair=c.wheelchair.value, effort=c.effort.value,
            difficulty_cap=1 if state.difficulty_cap == "L1" else None,
            interests=dict(state.interests),
            avoid=frozenset(t for t, i in state.interests.items() if i.avoid),
            dismissed=frozenset(d.id for d in state.dismissed),
            weather=weather, weather_mode=state.weather_mode, sun=sun_times(day), holiday=is_holiday(day),
        )

    @property
    def day_end(self) -> int:
        """1日の終わり＝17:00 と日の入りの早い方（§3.2 #2）。"""
        return min(DAY_END_MAX, self.sun.sunset)

    @property
    def bounds(self) -> tuple[int, int, int, int]:
        return (DAY_START, LUNCH_START, LUNCH_END, self.day_end)

    def forecast(self, pref_code: str) -> DayForecast | None:
        if self.weather is None:
            return None
        return forecast_for(self.weather, pref_code, self.day)

    def rainy(self, pref_code: str) -> bool:
        return is_rainy(self.forecast(pref_code))

    @property
    def warnings_apply(self) -> bool:
        """今出ている警報・注意報は、今日・明日の計画にだけ当てる（それより先は当日に確認）。"""
        return self.day <= self.now.date() + timedelta(days=1)

    @property
    def warnings_known(self) -> bool:
        return self.weather is not None and self.weather.warnings_ok

    def volcano_level(self) -> int | None:
        """噴火警戒レベル。不明は None。警報中で数字が読めなければ2とみなす（安全側）。"""
        w = self.weather
        if w is None or not w.volcano_ok:
            return None
        v = w.volcano
        if v.level is None:
            return 2 if v.has_warning else None
        return v.level
