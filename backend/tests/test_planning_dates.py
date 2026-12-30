"""日付の解釈・日の入り。日の入りは公表の表と±2分以内。"""

from __future__ import annotations

from datetime import date as Date

import pytest

from app.usecases.planning.core.dates import (
    date_chip_candidates,
    hm,
    is_holiday,
    parse_date_text,
    sun_times,
    weekday_ja,
)

SUN = Date(2026, 10, 11)  # 日曜
WED = Date(2026, 10, 14)  # 水曜


@pytest.mark.parametrize(
    "text,today,expected",
    [
        ("tomorrow", "2026-10-18", "2026-10-19"),
        ("Tomorrow.", "2026-10-18", "2026-10-19"),
        ("the day after tomorrow", "2026-10-18", "2026-10-20"),
        ("today", "2026-10-18", "2026-10-18"),
        ("tonight", "2026-10-18", "2026-10-18"),
        ("this Saturday", "2026-10-20", "2026-10-24"),
        ("on Saturday", "2026-10-20", "2026-10-24"),
        ("Saturday", "2026-10-20", "2026-10-24"),
        ("this weekend", "2026-10-20", None),
        ("the weekend", "2026-10-20", None),  # 週末は土日どちらか聞く
        ("in 3 days", "2026-10-18", "2026-10-21"),
        ("Oct 25", "2026-10-18", "2026-10-25"),
        ("October 25", "2026-10-18", "2026-10-25"),
        ("Oct. 25th", "2026-10-18", "2026-10-25"),
        ("25 Oct", "2026-10-18", "2026-10-25"),
        ("10/25", "2026-10-18", "2026-10-25"),
        ("2026-10-25", "2026-10-18", "2026-10-25"),
        ("Jan 5", "2026-10-18", "2027-01-05"),
        ("I want to go on a trip tomorrow, please make a plan.", "2026-10-18", "2026-10-19"),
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
        ("週末", WED, None),  # 週末は土日どちらか聞く
        ("10月18日", SUN, Date(2026, 10, 18)),
        ("１０月１８日", SUN, Date(2026, 10, 18)),
        ("10/18", SUN, Date(2026, 10, 18)),
        ("1月16日", SUN, Date(2027, 1, 16)),  # 過ぎた月日は来年
        ("2026-10-18", SUN, Date(2026, 10, 18)),
        ("2027/1/16", SUN, Date(2027, 1, 16)),
        ("2027年5月3日", SUN, Date(2027, 5, 3)),
    ],
)
def test_parse_date_text(text, today, expected):
    if isinstance(today, str):
        today = Date.fromisoformat(today)
        expected = Date.fromisoformat(expected) if expected else None
    assert parse_date_text(text, today) == expected


@pytest.mark.parametrize(
    "text", ["そのうち", "", None, "2月30日", "紅葉のころ", "25th", "the 25th", "late October", "next week", "someday"]
)
def test_parse_date_text_unresolvable(text):
    assert parse_date_text(text, SUN) is None


@pytest.mark.parametrize(
    "day,sunrise,sunset,dawn,dusk",
    [
        # 酒田
        (Date(2026, 7, 15), "4:27", "19:06", "3:56", "19:37"),
        (Date(2026, 8, 15), "4:54", "18:36", "4:25", "19:04"),
        (Date(2026, 9, 15), "5:22", "17:50", "4:55", "18:16"),
        (Date(2026, 10, 15), "5:50", "17:03", "5:23", "17:30"),
    ],
)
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


# 月の語句（「1月の第3土曜」が「今度の土曜」になった）


@pytest.mark.parametrize(
    "text,expected",
    [
        ("1月の第3土曜に家族で雪遊びをしたい", Date(2027, 1, 16)),  # 過ぎた月は来年
        ("1月第3土曜", Date(2027, 1, 16)),
        ("一月の第三土曜日", Date(2027, 1, 16)),
        ("11月の第1日曜", Date(2026, 11, 1)),
        ("来月の第2日曜", Date(2026, 11, 8)),
        ("今月の第3土曜", Date(2026, 10, 17)),
        ("来年の1月の第3土曜", Date(2027, 1, 16)),
        ("2027年1月の第3土曜", Date(2027, 1, 16)),
        ("来年の1月16日", Date(2027, 1, 16)),
        ("十月十八日", Date(2026, 10, 18)),
    ],
)
def test_month_expressions(text, expected):
    assert parse_date_text(text, SUN) == expected


@pytest.mark.parametrize(
    "text",
    [
        "1月中旬に雪遊び",
        "11月上旬",
        "来月の土曜",
        "来月",
        "今月の第1土曜",  # 第1土曜（10/3）は過ぎた
        "1月の第6土曜",
        "1月の土曜に",
        "GWに",
        "来年の夏休み",
        "1月中旬の土曜",
    ],
)
def test_vague_month_expressions_never_fall_back_to_another_date(text):
    """月の語句が解けなければ、中の「土曜」などを拾って別の日にしない（日付を聞く）。"""
    assert parse_date_text(text, SUN) is None


def test_find_date_phrases_english():
    from app.usecases.planning.core.dates import find_date_phrases
    from app.usecases.planning.read.date_proposals import resolve_date

    today = Date(2026, 10, 18)
    assert find_date_phrases("tomorrow or Saturday", today) == [
        ("tomorrow", Date(2026, 10, 19)),
        ("saturday", Date(2026, 10, 24)),
    ]
    assert resolve_date("tomorrow", "I want to go tomorrow", today) == Date(2026, 10, 19)


@pytest.mark.parametrize(
    "text,japanese",
    [
        ("late October", "10月下旬"),
        ("early November", "11月上旬"),
        ("mid October", "10月中旬"),
        ("next week", "来週"),
        ("this week", "今週"),
        ("this month", "今月"),
        ("next month", "来月"),
    ],
)
def test_find_period_english(text, japanese):
    from app.usecases.planning.core.dates import find_period

    today = Date(2026, 10, 18)
    english = find_period(text, today)
    expected = find_period(japanese, today)
    assert english is not None and expected is not None
    assert (english.start, english.end) == (expected.start, expected.end)
    assert english.label == text.lower()


@pytest.mark.parametrize("text", ["this weekend", "the weekend", "Oct 25", "next Saturday"])
def test_english_dates_are_not_periods(text):
    from app.usecases.planning.core.dates import find_period

    assert find_period(text, Date(2026, 10, 20)) is None


@pytest.mark.parametrize(
    "text,expected",
    [
        ("from 2 pm", True),
        ("Saturday?", True),
        ("Oct 25", True),
        ("the 25th", True),
        ("in 2 days", True),
        ("14時", True),
        ("25日", True),
        ("We're 3 people", False),
        ("onsen", False),
        ("I know the way", False),
        ("2", False),
        ("2p.m.", True),
        ("2 a.m.", True),
        ("14:30", True),
        ("o'clock", True),
        ("tonight", True),
        ("10月25日", True),
        ("月曜", True),
        (None, False),
    ],
)
def test_looks_like_datetime(text, expected):
    from app.usecases.planning.core.dates import looks_like_datetime

    assert looks_like_datetime(text) is expected


@pytest.mark.parametrize("text", ["sunshine", "someday", "I know the way", "afternoon", "Octopus"])
def test_english_date_word_boundaries(text):
    from app.usecases.planning.core.dates import find_date_phrases, find_period

    assert find_date_phrases(text, SUN) == []
    assert find_period(text, SUN) is None


def test_english_date_masking_and_normalization():
    from app.usecases.planning.core.dates import find_date_phrases

    assert find_date_phrases("Ｏｃｔ． ２５ｔｈ と明日", Date(2026, 10, 18)) == [
        ("oct. 25th", Date(2026, 10, 25)),
        ("明日", Date(2026, 10, 19)),
    ]
    assert find_date_phrases("the 25th", SUN) == [("the 25th", None)]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("I sat down", []),
        ("sun hat", []),
        ("on sat", [("on sat", Date(2026, 10, 24))]),
        ("Sat.", [("sat", Date(2026, 10, 24))]),
        ("Sun,", [("sun", Date(2026, 10, 18))]),
        ("in 1 day", [("in 1 day", Date(2026, 10, 19))]),
    ],
)
def test_fix_round_1_date_phrases(text, expected):
    from app.usecases.planning.core.dates import find_date_phrases

    assert find_date_phrases(text, Date(2026, 10, 18)) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("I may go", False),
        ("mar", False),
        ("sat", False),
        ("sun", False),
        ("on sat", True),
        ("next sun", True),
        ("this mar", False),
        ("Oct 25", True),
        ("March 25", True),
        ("in 1 day", True),
        ("mid-October", True),
    ],
)
def test_fix_round_1_datetime_detector(text, expected):
    from app.usecases.planning.core.dates import looks_like_datetime

    assert looks_like_datetime(text) is expected


def test_fix_round_1_hyphenated_period():
    from app.usecases.planning.core.dates import find_period

    today = Date(2026, 10, 18)
    actual = find_period("mid-October", today)
    expected = find_period("10月中旬", today)
    assert actual is not None and expected is not None
    assert (actual.start, actual.end) == (expected.start, expected.end)


@pytest.mark.parametrize(
    "text",
    [
        "We're 3 people",
        "2 adults",
        "route 7",
        "it costs 2000 yen",
        "in 2 hours",
        "I may go",
        "I sat down",
        "march",
        "in may",
        "the sun",
        "Wed",
        "from 2 adults",
        "at 7 people",
        "2.5 hours",
        "I know",
        "snow",
        "afternoon",
        "I want to relax in the sun. Please make a plan.",
        "relax in the sun.",
        "We sat, then left",
        "We want to hike 1 to 2 hours",
        "1 to 2 hours",
        "2 to 3 hours",
        "between 2 and 3 hours",
        "we have 2 to 4 people",
        "2 to 4 people",
        "early evening",
        "early night",
        "not too early please",
        "no need to start early",
        "too early",
        "a.m. 9",
        "9-5",
    ],
)
def test_english_must_not_be_dates_or_times(text):
    """数え名詞・通常の散文を日付や時刻にしない。"""
    from app.usecases.planning.core.dates import find_date_phrases, parse_time_text

    assert find_date_phrases(text, SUN) == []
    assert parse_date_text(text, SUN) is None
    assert parse_time_text(text, sun_times(SUN)) is None


@pytest.mark.parametrize("text", ["25/10", "13/10", "2026-10-05", "25 Oct"])
def test_final_review_numeric_datetime_markers(text):
    """数値の日付表記にも未解決時の案内を用意する。"""
    from app.usecases.planning.core.dates import looks_like_datetime

    assert looks_like_datetime(text)


@pytest.mark.parametrize(
    "text,offset",
    [
        ("Plan for 3 days from now please", 3),
        ("three days from today", 3),
        ("2 days later", 2),
        ("seven days later", 7),
        ("in 3 days", 3),
        ("the day after tomorrow", 2),
        ("2 days", None),
    ],
)
def test_round2_relative_days(text, offset):
    from datetime import timedelta

    assert parse_date_text(text, SUN) == (None if offset is None else SUN + timedelta(days=offset))


def test_plan52_approximate_time():
    """逐語の時刻指定 around も既存の時刻解決器で読む。"""
    from app.usecases.planning.core.dates import parse_time_text

    assert parse_time_text("around 10", sun_times(SUN)) == (600, None)
