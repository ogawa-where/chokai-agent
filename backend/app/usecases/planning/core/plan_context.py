"""計画1回分の文脈（条件・天気・日の入り）と、判定の結果の型（docs/21 §3〜§5）。"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date as Date
from datetime import datetime, timedelta

from app.catalog.activity_store import Activity, PlanningData, Rule
from app.clients.jma_client import forecast_for, is_rainy
from app.schemas.plan import DayShape, Interest, Origin, PlanState
from app.schemas.weather import DayForecast, WeatherContext
from app.usecases.i18n import T as I18N
from app.usecases.i18n import t
from app.usecases.planning.core.dates import JST, SunTimes, is_holiday, sun_times
from app.usecases.planning.core.plan_view import rain_text_basis
from app.usecases.planning.core.progress import stage


def duration_data(data: PlanningData, state: PlanState) -> PlanningData:
    """短縮版は共有データを変えず、組み立てと独立検査の両方に適用する。"""
    if not state.day.short_activities:
        return data
    acts = dict(data.activities)
    for aid in state.day.short_activities:
        a = acts.get(aid)
        if a and a.dmin and a.dmax and a.dmin < a.dmax:
            acts[aid] = replace(a, dmax=a.dmin, band=1 if a.dmin <= 60 else 2 if a.dmin <= 180 else 3)
    return replace(data, activities=acts)

SLOT_NAMES = ("morning", "lunch", "afternoon")
SLOT_LABELS = {k: t(f"slot.{k}") for k in SLOT_NAMES}  # 日本語（英語は t(f"slot.{k}", lang)）
DAY_START = 9 * 60
EARLIEST_START = 6 * 60
LUNCH_START = 12 * 60
LUNCH_END = 13 * 60
DAY_END_MAX = 17 * 60
# 今日の計画: 今の時刻を10分単位に切り上げた時刻から組む。残りがこれより短ければ「今日の行程は終わり」［仮説］
NOW_ROUND_MIN = 10
DAY_OVER_MARGIN_MIN = 60  # D1 の上限（これより短いと何も入らない）

# 体力の段階 → (fitness の上限, difficulty の上限)（§6.2）。L5 はどの段階でも出さない
EFFORT_CAPS = {"easy": (2, 1), "normal": (3, 2), "hard": (5, 4)}
EFFORT_LABELS = {k: t(f"effort.{k}") for k in EFFORT_CAPS}  # らく・ふつう・しっかり
EFFORT_DESC = {k: t(f"effort_desc.{k}") for k in EFFORT_CAPS}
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
    # 判定が組み立てた why の、辞書の key と値（render が lang で文にする。why は同じ日本語の文）。
    # 値は文字列か、i18n.arg_text が読む組（("t", key)・("dt", datetime)・("days", …) など）
    why_key: str | None = None
    why_args: tuple = ()
    what_key: str | None = None  # 同じく what（what は日本語の文。i18n.msg_text(what_key, what_args, lang)）
    what_args: tuple = ()
    do_key: str | None = None  # 同じく do（計画6 Task 4：交通・タクシー・猛暑の do。{rule_do} は規則の do）
    do_args: tuple = ()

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
    origin: Origin | None = None
    destination: Origin | None = None
    day_shape: DayShape = field(default_factory=DayShape)
    # 利用者が「固定」で明示的にピン留めした体験。体験カードで選んだだけのものは含めない。
    explicit_pins: frozenset[str] = frozenset()
    said: frozenset[str] = frozenset()  # この会話で言った関心の語句（PlanState.said）
    values: dict[str, Interest] = field(default_factory=dict)
    preferences: tuple[str, ...] = ()
    chosen_values: list[str] = field(default_factory=list)
    selected_areas: list[str] = field(default_factory=list)
    peak_first: bool | None = None
    avoid_previous: bool | None = None
    previous_activities: tuple[str, ...] = ()
    youngest_status: str = "default"
    has_75plus_status: str = "default"
    wheelchair_status: str = "default"
    effort_status: str = "default"
    earliest: int | None = None  # 今日の計画で、組み始める時刻（分）。今日でなければ None
    start_time: int | None = None  # 出発時刻（分）。None は 9:00（§5.2）
    end_time: int | None = None  # 終了時刻（分）。None は 17:00 と日の入りの早い方（§5.2）

    @staticmethod
    def earliest_for(day: Date, now: datetime) -> int | None:
        """今日の計画なら、今の時刻を10分単位に切り上げた分。6:00 より前・今日以外は None。"""
        now = now.astimezone(JST)
        if day != now.date():
            return None
        m = now.hour * 60 + now.minute + (1 if now.second or now.microsecond else 0)
        m = -(-m // NOW_ROUND_MIN) * NOW_ROUND_MIN
        return m if m > EARLIEST_START else None

    @classmethod
    def build(cls, data: PlanningData, state: PlanState, now: datetime,
              weather: WeatherContext | None) -> "PlanContext":
        data = duration_data(data, state)
        c = state.conditions
        day = c.visit_date.value
        assert day is not None
        if weather is not None:
            stage("weather")
        return cls(
            peak_first=state.peak_first, avoid_previous=state.avoid_previous,
            previous_activities=tuple(state.previous_activities),
            destination=state.destination.model_copy(deep=True) if state.destination else None,
            origin=state.origin.model_copy(deep=True) if state.origin else None,
            selected_areas=list(c.areas.value), day_shape=state.day.model_copy(deep=True), data=data, day=day, now=now.astimezone(JST), party=c.party_size.value,
            youngest=c.youngest.value, has_75plus=c.has_75plus.value, has_car=c.has_car.value,
            pets=c.pets.value, wheelchair=c.wheelchair.value, effort=c.effort.value,
            difficulty_cap=1 if state.difficulty_cap == "L1" else None,
            interests=dict(state.interests),
            values={k: v.model_copy(deep=True) for k, v in state.values.items()},
            chosen_values=list(state.chosen_values), preferences=tuple(state.preferences),
            youngest_status=c.youngest.status, has_75plus_status=c.has_75plus.status,
            wheelchair_status=c.wheelchair.status, effort_status=c.effort.status,
            avoid=frozenset(t for t, i in state.interests.items() if i.avoid),
            dismissed=frozenset(d.id for d in state.dismissed),
            explicit_pins=frozenset(h.target for h in state.history if h.kind == 'pin' and h.target),
            said=frozenset(state.said),
            weather=weather, weather_mode=state.weather_mode, sun=sun_times(day), holiday=is_holiday(day),
            earliest=cls.earliest_for(day, now),
            start_time=c.start_time.value, end_time=c.end_time.value,
        )

    @property
    def day_end(self) -> int:
        """1日の終わり＝17:00 と日の入りの早い方（§3.2 #2）。"""
        return min(DAY_END_MAX, self.sun.sunset)

    @property
    def start(self) -> int:
        """組み始める時刻＝出発時刻（未指定は9:00）・今（今日の計画）の遅い方（設計書 field-experiment-design §5.2）。"""
        start = DAY_START if self.start_time is None else self.start_time
        # Less than 30 minutes in the past is accepted as rounding; older stated times are queried by engine.
        return max(EARLIEST_START, start, 0 if self.earliest is None else self.earliest)

    @property
    def base_end(self) -> int:
        """終わる時刻＝1日の終わり（17:00 と日の入りの早い方）と終了時刻の早い方（§5.2）。

        出発より前になるとき（例: 今日 15:00 に終了 12:30）は出発と同じにする（枠はすべて長さ0）。
        """
        end = self.day_end if self.end_time is None else min(self.day_end, self.end_time)
        return max(self.start, end)

    @property
    def end(self) -> int:
        """延長に同意した日は延長後の窓。ただし終了時刻を超えない。"""
        if self.day_shape.evening_until is None:
            return self.base_end
        end = self.day_shape.evening_until
        if self.end_time is not None:
            end = min(end, self.end_time)
        return max(self.start, end)

    @property
    def base_bounds(self) -> tuple[int, int, int, int]:
        """枠の境目（午前＝出発〜12:00・昼＝12:00〜13:00・午後＝13:00〜終了。§5.2）。

        出発が 12:00 以後なら午前は長さ0、13:00 以後なら昼も長さ0。終了が 13:00 より前なら
        昼・午後とも長さ0（午前だけ。昼の途中で終わる日に昼食の枠を出さない）。
        """
        start, end = self.start, self.end
        a = min(max(start, LUNCH_START), end)
        b = max(start, LUNCH_END)
        if end < b:
            return (start, a, a, a)
        return (start, a, b, end)

    @property
    def bounds(self) -> tuple[int, int, int, int]:
        """枠の境目の唯一の出所（assemble・gates・render・verify がこれを読む）。長さ0の枠は使わない。"""
        return self.base_bounds

    @property
    def passed(self) -> frozenset[int]:
        """長さ0の枠（今日の過ぎた枠・出発より前・終了より後）。プランに出さない。"""
        b = self.bounds
        return frozenset(s for s in range(3) if b[s + 1] <= b[s])

    @property
    def day_over(self) -> bool:
        """組める時間が無い（出発から終わる時刻までが DAY_OVER_MARGIN_MIN 分より短い。§5.2）。

        どの日付でも判定する。今日の計画で今が遅い場合（出発＝今）はその一例で、先の日でも出発が遅すぎれば当たる。
        """
        return self.start + DAY_OVER_MARGIN_MIN > self.end

    def forecast(self, pref_code: str) -> DayForecast | None:
        if self.weather is None:
            return None
        return forecast_for(self.weather, pref_code, self.day)

    def rain_basis(self, pref_code: str) -> str:
        """雨の日版にする理由の言い方。rain=予報の文が雨、snow=雪だけ、likely=くもりで降水確率が高い、asked=利用者が雨の日を選んだ。"""
        fc = self.forecast(pref_code)
        if fc is None:
            return "asked"  # 予報が無いのに雨の日版にするのは、利用者の指定のとき
        kind = rain_text_basis(fc.weather_text)
        if kind != "cloudy":
            return kind
        return "asked" if self.weather_mode == "rain" else "likely"  # plan_view.rain_basis と同じ分け方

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


def tag_label(data, tag: str, lang: str = "ja") -> str:
    """関心の表示名。日本語はデータ（interest_tags.json）、英語は辞書（tag.<id>）。"""
    return data.tag_labels[tag] if lang != "en" else t(f"tag.{tag}", "en")


def area_name(data, area: str, lang: str = "ja") -> str:
    """地域の表示名。日本語はデータ（site_geo.json）、英語は辞書（area.<id>）。知らない id はそのまま。"""
    if lang == "en" and f"area.{area}" in I18N:
        return t(f"area.{area}", "en")
    return data.areas.get(area, area)


def active(state):
    return state.intake and "intake_done" not in state.asked
