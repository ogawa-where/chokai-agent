"""T5 日付の解釈・日の入り（docs/21 §9.1）。日の入りは09編 10.3 の表と±2分以内。"""
from __future__ import annotations

from datetime import date as Date

import pytest

from app.usecases.planning.dates import (
    date_chip_candidates,
    hm,
    is_holiday,
    parse_date_text,
    sun_times,
    weekday_ja,
)

SUN = Date(2026, 10, 11)  # 日曜
WED = Date(2026, 10, 14)  # 水曜


@pytest.mark.parametrize("text,today,expected", [
    ("今日", SUN, Date(2026, 10, 11)),
    ("明日、子どもと", SUN, Date(2026, 10, 12)),
    ("あさって", SUN, Date(2026, 10, 13)),
    ("明後日", SUN, Date(2026, 10, 13)),
    ("今度の土曜", SUN, Date(2026, 10, 17)),
    ("今度の日曜", SUN, Date(2026, 10, 18)),  # 今日が日曜なら1週間後
    ("次の日曜日", SUN, Date(2026, 10, 18)),
    ("この日曜", SUN, Date(2026, 10, 11)),  # 今週の日曜＝今日
    ("土曜", SUN, Date(2026, 10, 17)),
    ("来週の日曜", SUN, Date(2026, 10, 18)),  # 週は月曜始まり
    ("来週の土曜", WED, Date(2026, 10, 24)),
    ("今度の土曜", WED, Date(2026, 10, 17)),
    ("この土曜", WED, Date(2026, 10, 17)),
    ("今週の月曜", WED, Date(2026, 10, 19)),  # 過ぎていれば次の月曜
    ("再来週の水曜", WED, Date(2026, 10, 28)),
    ("週末", WED, Date(2026, 10, 17)),
    ("10月18日", SUN, Date(2026, 10, 18)),
    ("１０月１８日", SUN, Date(2026, 10, 18)),
    ("10/18", SUN, Date(2026, 10, 18)),
    ("1月16日", SUN, Date(2027, 1, 16)),  # 過ぎた月日は来年
    ("2026-10-18", SUN, Date(2026, 10, 18)),
    ("2027/1/16", SUN, Date(2027, 1, 16)),
    ("2027年5月3日", SUN, Date(2027, 5, 3)),
])
def test_parse_date_text(text, today, expected):
    assert parse_date_text(text, today) == expected


@pytest.mark.parametrize("text", ["そのうち", "", None, "2月30日", "紅葉のころ"])
def test_parse_date_text_unresolvable(text):
    assert parse_date_text(text, SUN) is None


@pytest.mark.parametrize("day,sunrise,sunset,dawn,dusk", [
    # 09編 10.3（酒田）
    (Date(2026, 7, 15), "4:27", "19:06", "3:56", "19:37"),
    (Date(2026, 8, 15), "4:54", "18:36", "4:25", "19:04"),
    (Date(2026, 9, 15), "5:22", "17:50", "4:55", "18:16"),
    (Date(2026, 10, 15), "5:50", "17:03", "5:23", "17:30"),
])
def test_sun_times_match_table_within_2_minutes(day, sunrise, sunset, dawn, dusk):
    def m(s: str) -> int:
        h, mm = s.split(":")
        return int(h) * 60 + int(mm)

    t = sun_times(day)
    for got, want in ((t.sunrise, sunrise), (t.sunset, sunset), (t.dawn, dawn), (t.dusk, dusk)):
        assert abs(got - m(want)) <= 2, (day, hm(got), want)


def test_holidays_and_weekday():
    assert is_holiday(Date(2026, 10, 12))  # スポーツの日
    assert is_holiday(Date(2026, 11, 3))  # 文化の日
    assert not is_holiday(Date(2026, 10, 13))
    assert weekday_ja(Date(2026, 10, 18)) == "日"


def test_date_chips_are_unique_and_upcoming():
    chips = date_chip_candidates(SUN)
    days = [d for _, d in chips]
    assert days == [Date(2026, 10, 11), Date(2026, 10, 12), Date(2026, 10, 17), Date(2026, 10, 18)]
    sat = date_chip_candidates(Date(2026, 10, 16))  # 金曜: 明日＝土曜は1つにまとめる
    assert [l for l, _ in sat] == ["今日", "明日", "今度の日曜"]
