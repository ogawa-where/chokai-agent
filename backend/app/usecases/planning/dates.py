"""日付の解釈・曜日・祝日・日の出／日の入り（docs/21_stage2_design.md §3.2 #2・§6.5）。

日付は LLM に計算させない。発話の語句（date_text）を、今日の日付からコードが解く。
日の入り・市民薄明は酒田（38.9137N 139.8436E）で計算し、09編 10.3 の表と±2分以内で一致する
ことをテストで確かめる（tests/test_planning_dates.py）。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date as Date
from datetime import datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import jpholiday
from astral import Observer
from astral.sun import sun

JST = ZoneInfo("Asia/Tokyo")
# 09編 10.3 の基準点（酒田）
SAKATA = Observer(latitude=38.9137, longitude=139.8436, elevation=0.0)

WEEKDAY_JA = ("月", "火", "水", "木", "金", "土", "日")
_WD = {c: i for i, c in enumerate(WEEKDAY_JA)}


def weekday_ja(d: Date) -> str:
    return WEEKDAY_JA[d.weekday()]


def is_holiday(d: Date) -> bool:
    """国民の祝日・振替休日（jpholiday）。"""
    return jpholiday.is_holiday(d)


def is_weekend_or_holiday(d: Date) -> bool:
    return d.weekday() >= 5 or is_holiday(d)


def md_label(d: Date) -> str:
    """「10月18日（日）」。"""
    return f"{d.month}月{d.day}日（{weekday_ja(d)}）"


# ---------------------------------------------------------------------------
# 日の出・日の入り（分＝0時からの分。JST）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SunTimes:
    dawn: int  # 市民薄明の始まり
    sunrise: int
    sunset: int
    dusk: int  # 市民薄明の終わり


def _minutes(dt: datetime) -> int:
    t = dt.astimezone(JST)
    return t.hour * 60 + t.minute + (1 if t.second >= 30 else 0)


@lru_cache(maxsize=1024)
def sun_times(d: Date) -> SunTimes:
    s = sun(SAKATA, date=d, tzinfo=JST)  # dawn/dusk は既定で太陽高度 -6°（市民薄明）
    return SunTimes(
        dawn=_minutes(s["dawn"]), sunrise=_minutes(s["sunrise"]),
        sunset=_minutes(s["sunset"]), dusk=_minutes(s["dusk"]),
    )


def hm(minutes: int) -> str:
    return f"{minutes // 60}:{minutes % 60:02d}"


def parse_hm(s: str | None) -> int | None:
    m = re.match(r"^\s*(\d{1,2}):(\d{2})", s or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


# ---------------------------------------------------------------------------
# 日付の語句の解釈
# ---------------------------------------------------------------------------

_REL = {"今日": 0, "本日": 0, "きょう": 0, "明日": 1, "あした": 1, "あす": 1, "明後日": 2, "あさって": 2}


def _next_weekday(today: Date, wd: int, include_today: bool) -> Date:
    delta = (wd - today.weekday()) % 7
    if delta == 0 and not include_today:
        delta = 7
    return today + timedelta(days=delta)


def _md(today: Date, month: int, day: int) -> Date | None:
    """年の無い月日。今日より前なら来年とみなす。"""
    for y in (today.year, today.year + 1):
        try:
            d = Date(y, month, day)
        except ValueError:
            return None
        if d >= today:
            return d
    return None


def parse_date_text(text: str | None, today: Date) -> Date | None:
    """発話の日付の語句を日付にする。解けなければ None（日付だけを聞く：§3.2 #1）。

    解くもの: 今日／明日／明後日、（今度の・次の・この・今週の・来週の・再来週の）◯曜（日）、週末、
    M月D日、M/D、YYYY-MM-DD、YYYY/M/D、YYYY年M月D日。
    - 「今度の・次の◯曜」は今日より後の最初の◯曜（今日が◯曜なら1週間後）
    - 「この・今週の◯曜」は今週（月曜始まり）の◯曜。過ぎていれば次の◯曜
    - 「◯曜」だけなら今日を含めて最初の◯曜
    - 「来週の◯曜」は次の週（月曜始まり）の◯曜
    """
    if not text:
        return None
    t = unicodedata.normalize("NFKC", text).strip()
    t = re.sub(r"\s+", "", t)

    m = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?", t)
    if m:
        try:
            return Date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})月(\d{1,2})日", t) or re.search(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", t)
    if m:
        return _md(today, int(m.group(1)), int(m.group(2)))

    for word, n in sorted(_REL.items(), key=lambda x: -len(x[0])):
        if word in t:
            return today + timedelta(days=n)

    m = re.search(r"(再来週|来週|今週|今度|次|この)?の?([月火水木金土日])曜", t)
    if m:
        prefix, wd = m.group(1), _WD[m.group(2)]
        monday = today - timedelta(days=today.weekday())
        if prefix == "来週":
            return monday + timedelta(days=7 + wd)
        if prefix == "再来週":
            return monday + timedelta(days=14 + wd)
        if prefix in ("今週", "この"):
            d = monday + timedelta(days=wd)
            return d if d >= today else _next_weekday(today, wd, include_today=False)
        if prefix in ("今度", "次"):
            return _next_weekday(today, wd, include_today=False)
        return _next_weekday(today, wd, include_today=True)
    if "週末" in t:
        return _next_weekday(today, 5, include_today=True)
    return None


def date_chip_candidates(today: Date) -> list[tuple[str, Date]]:
    """日付の候補チップ（今日・明日・今度の土曜・今度の日曜）。同じ日は1つにまとめる。"""
    out: list[tuple[str, Date]] = []
    for label, d in (
        ("今日", today),
        ("明日", today + timedelta(days=1)),
        ("今度の土曜", _next_weekday(today, 5, include_today=False)),
        ("今度の日曜", _next_weekday(today, 6, include_today=False)),
    ):
        if all(d != x for _, x in out):
            out.append((label, d))
    return out
