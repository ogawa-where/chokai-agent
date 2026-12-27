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
from typing import cast
from zoneinfo import ZoneInfo

import jpholiday
from astral import Observer
from astral.sun import sun

from app.usecases.i18n import t
from app.usecases.text import nfkc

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


def md_label(d: Date, lang: str = "ja") -> str:
    """「10月18日（日）」。英語は "Sun, Oct 18"。"""
    return t("date.md", lang, mon=t(f"month.{d.month}", lang), d=d.day, wd=t(f"wd.{d.weekday()}", lang))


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


def _day_only(today: Date, anchor: Date, day: int) -> Date | None:
    """月を言わない日付（「21日にして」）。今の日付（anchor）と同じ月のその日。その月に無い日・過ぎた日は None
    （過ぎた日は ambiguous_date_choices が来月のその日を聞き返す）。"""
    d = _ymd_or_none(anchor.year, anchor.month, day)
    return d if d is not None and d >= today else None


def _md(today: Date, month: int, day: int) -> Date | None:
    """年の無い月日。月ごと過ぎていれば来年とみなす。今月で過ぎた日は None（ambiguous_date_choices が聞き返す）。"""
    for y in (today.year, today.year + 1):
        try:
            d = Date(y, month, day)
        except ValueError:
            return None
        if d >= today:
            return d
        if (y, month) == (today.year, today.month):
            return None
    return None


_KANJI_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def kanji_to_int(k: str) -> int:
    if "十" not in k:
        return _KANJI_NUM[k]
    hi, _, lo = k.partition("十")
    return (_KANJI_NUM[hi] if hi else 1) * 10 + (_KANJI_NUM[lo] if lo else 0)


# 単独の「一日」は、月のすぐ後（「十二月一日」「来月一日」）だけ日付の 1 日。それ以外の「一日」（一日のんびり・一日で）は終日の意味で、日付にしない
_KANJI_MD = re.compile(r"(?<=第)[一二三四五]|(?:[一二三]?十[一二三四五六七八九]?|[二三四五六七八九])(?=月|日(?!本))|一(?=月)|(?<=月)一(?=日(?!本))")


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).strip()
    t = re.sub(r"\s+", "", t)
    # 漢数字の月・日・第◯（「一月の第三土曜」）
    return _KANJI_MD.sub(lambda m: str(kanji_to_int(m.group(0))), t)


def _nth_weekday(year: int, month: int, nth: int, wd: int) -> Date | None:
    first = Date(year, month, 1)
    d = first + timedelta(days=(wd - first.weekday()) % 7 + 7 * (nth - 1))
    return d if d.month == month else None


def _month_of(word: str, today: Date) -> tuple[int, int] | None:
    """「1月」「今月」「来月」「再来月」→（年, 月）。数字の月は今日より前なら来年（日まで見て決める）。"""
    if word == "今月":
        return today.year, today.month
    if word in ("来月", "再来月"):
        k = today.month - 1 + (1 if word == "来月" else 2)
        return today.year + k // 12, k % 12 + 1
    m = int(word.rstrip("月"))
    return (today.year, m) if 1 <= m <= 12 else None


_MONTH = r"(\d{1,2}月|今月|来月|再来月)"
_YMD = re.compile(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?")
_MONTH_NTH = re.compile(r"(?:(\d{4})年|(来年)の?)?" + _MONTH + r"の?(?:第([1-5])(?:週目?)?の?|最初の)([月火水木金土日])曜(?:日)?")
_REL_MD = re.compile(r"(今月|来月|再来月)の?(\d{1,2})日")  # 「来月の10日」「来月10日の日曜」（後ろの曜日は _WD_TAIL。日で決める）
# 日の後ろの曜日の添え書き（「24日の日曜日」「24日(日)」「24日、日曜」）。日と曜日が両方あるときは日で決め、曜日が合わなければ聞き返す
_WD_TAIL = re.compile(r"(?:[、,]?の?([月火水木金土日])曜日?|[(（]([月火水木金土日])[)）])")
_WD_HEAD = re.compile(r"([月火水木金土日])曜日?の$")  # 「日曜日の24日」の「日曜日の」
_WD_TAIL_END = re.compile(r"(?<=日)" + _WD_TAIL.pattern + r"$")
_MD = re.compile(r"(?:(来年)の?)?(?:(\d{1,2})月(\d{1,2})日|(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/]))")
# 解けない（幅のある）日付の語句。これがあれば別の日付に読み替えず、日付を聞く
_VAGUE = re.compile(
    r"(?:\d{4}年)?" + _MONTH +
    r"(?:の?(?:上旬|中旬|下旬|初旬|初め|はじめ|頭|末|終わり|半ば|中|ごろ|頃|週末|連休|土日|第[1-5]週目?|[月火水木金土日]曜日?))*"
    r"|\d{4}年|来年|再来年|正月|お盆|ゴールデンウィーク|GW|年末|年始|夏休み|冬休み|春休み|連休|上旬|中旬|下旬"
)
_WEEKDAY = re.compile(r"(再来週|来週|今週|今度|次|この)?の?([月火水木金土日])曜")
# 月を言わない日付（「21日にして」）。「3日間」「2日目」「1日で回れる」のような日数・順番は拾わないよう、日の後ろが日付の言い方のときだけ
_DAY_JA = re.compile(r"(?<![\d月/第年.:\-＿泊])(?<!もう)(?<!あと)(?<!まる)(?<!丸)(?<!約)(?<!ほぼ)(?<!たった)(\d{1,2})日(?=$|[、。,.!！?？]|に|は|が|へ|から|なら|だと|です|のまま|で(?:お願い|いい|いけ|組|大丈夫|きる)|の?[月火水木金土日]曜|[(（][月火水木金土日][)）])")
# 月を言わない 1 日（「1日にして」）は、日付の言い方（に・なら・だと・へ・曜日つき）のときだけ。「1日でお願い」「一日、夫婦で」の 1 日は終日の意味
_DAY_ONE_DATE = re.compile(r"に|なら|だと|へ|の?[月火水木金土日]曜|[(（][月火水木金土日][)）]")


# 英語は空白を消す前に単語境界で照合する（設計書 2026-10-18 §4.1）。
_REL_EN = {"today": 0, "tonight": 0, "tomorrow": 1, "the day after tomorrow": 2}
_MONTH_NAMES_EN = (
    "jan(?:uary)?", "feb(?:ruary)?", "mar(?:ch)?", "apr(?:il)?", "may", "jun(?:e)?",
    "jul(?:y)?", "aug(?:ust)?", "sep(?:t(?:ember)?)?", "oct(?:ober)?", "nov(?:ember)?", "dec(?:ember)?",
)
_MONTH_EN = "(?:" + "|".join(_MONTH_NAMES_EN) + ")"
_WEEKDAY_NAMES_EN = ("mon(?:day)?", "tue(?:s(?:day)?)?", "wed(?:nesday)?", "thu(?:rs(?:day)?)?", "fri(?:day)?", "sat(?:urday)?", "sun(?:day)?")
_WEEKDAY_FULL_EN = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_WEEKDAY_WORD_EN = "(?:" + "|".join(_WEEKDAY_NAMES_EN) + ")"
_WEEKDAY_EN = re.compile(r"\b(?:(this|next|coming|on)\s+)?(" + _WEEKDAY_WORD_EN + r")\b")
_MD_EN = re.compile(
    r"\b(?:(?P<month>" + _MONTH_EN + r")\.?\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?"
    r"|(?P<day_first>\d{1,2})(?:st|nd|rd|th)?\s+(?P<month_last>" + _MONTH_EN + r")\.?)(?:,?\s+(?P<year>\d{4}))?\b",
)
_NTH_NAMES_EN = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5}
_NTH_EN = re.compile(
    r"\b(?:the\s+)?(?P<nth>" + "|".join(_NTH_NAMES_EN) + r")\s+(?P<wd>" + _WEEKDAY_WORD_EN + r")\s+(?:of|in)\s+(?P<month>" + _MONTH_EN
    + r")\b\.?(?:\s+(?P<year>\d{4})\b)?"
)
_DAY_EN = re.compile(r"(?:\bthe\s+|(?<=\bon\s)|(?<=\bit\s)|(?<=\bto\s))(?P<day>\d{1,2})(?:st|nd|rd|th)\b(?=\s*(?:$|[.,!?]|please\b|instead\b|then\b|ok(?:ay)?\b|if\b|rather\b|for\b))")
_VAGUE_EN = re.compile(
    r"\b(?:(?P<part>late|early|mid)[\s-]+(?P<month>" + _MONTH_EN + r")"
    r"|(?P<relative>next|this)\s+(?P<unit>week|month)|(?:the\s+)?\d{1,2}(?:st|nd|rd|th))\b"
)
_DAY_COUNTS_EN = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
_REL_PATTERN_EN = re.compile(
    r"\b(?:the day after tomorrow|today|tonight|tomorrow|(?:this|the)\s+weekend|in\s+(?P<days>\d+)\s+days?"
    r"|(?P<days_after>\d{1,2}|two|three|four|five|six|seven)\s+days?\s+(?:from\s+(?:now|today)|later))\b"
)


def _nth_en(m: re.Match, today: Date, *, next_year: bool = False) -> Date | None:
    """"the first Saturday of December" を日付に（日本語の「12月の第1土曜」と同じ読み方。月ごと過ぎていれば来年、今月で過ぎたものは None）。"""
    month = next(i for i, name in enumerate(_MONTH_NAMES_EN, 1) if re.fullmatch(name, m.group("month")))
    wd = next(i for i, name in enumerate(_WEEKDAY_NAMES_EN) if re.fullmatch(name, m.group("wd")))
    nth = _NTH_NAMES_EN[m.group("nth")]
    if m.group("year"):
        d = _nth_weekday(int(m.group("year")), month, nth, wd)
    else:
        d = _nth_weekday(today.year + int(next_year), month, nth, wd)
        if d is not None and d < today and not next_year and month != today.month:
            d = _nth_weekday(today.year + 1, month, nth, wd)
    return d if d is not None and d >= today else None


def _english_date_pass(text: str, today: Date, anchor: Date | None = None) -> tuple[list[tuple[str, Date | None]], str]:
    """英語の語句を解き、同じ長さで伏せた残りを返す（設計書 2026-10-18 §4.1）。月を言わない "the 21st" は、今の日付（anchor）があるときだけ解く。"""
    remaining = unicodedata.normalize("NFKC", text)
    out: list[tuple[str, Date | None]] = []
    for pattern in (_NTH_EN, _MD_EN, *((_DAY_EN,) if anchor is not None else ()), _VAGUE_EN, _REL_PATTERN_EN, _WEEKDAY_EN):
        for m in list(pattern.finditer(remaining.lower())):
            word = m.group(0)
            d = None
            if pattern is _NTH_EN:
                d = _nth_en(m, today)
            elif pattern is _MD_EN:
                month = m.group("month") or m.group("month_last")
                mo = next(i for i, name in enumerate(_MONTH_NAMES_EN, 1) if re.fullmatch(name, month))
                day = int(m.group("day") or m.group("day_first"))
                if m.group("year"):  # 年を言っていればその年（過ぎていれば決めない）
                    d = _ymd_or_none(int(m.group("year")), mo, day)
                    d = d if d is not None and d >= today else None
                else:
                    d = _md(today, mo, day)
            elif pattern is _DAY_EN:
                d = _day_only(today, cast(Date, anchor), int(m.group("day")))
            elif pattern is _REL_PATTERN_EN:
                if m.group("days") is not None or m.group("days_after") is not None:
                    count = m.group("days") or m.group("days_after")
                    try:
                        d = today + timedelta(days=_DAY_COUNTS_EN[count] if count in _DAY_COUNTS_EN else int(count))
                    except OverflowError:
                        d = None
                elif word in _REL_EN:
                    d = today + timedelta(days=_REL_EN[word])
                else:
                    d = _next_weekday(today, 5, include_today=True)
            elif pattern is _WEEKDAY_EN:
                # 通常の散文と混同しないよう、句読点つき略記は大文字だけ（設計書 2026-10-18 §4.1）。
                if (m.group(1) is None and m.group(2) not in _WEEKDAY_FULL_EN
                        and (remaining[m.end():m.end() + 1] not in (".", ",")
                             or not remaining[m.start()].isupper())):
                    continue
                wd = next(i for i, name in enumerate(_WEEKDAY_NAMES_EN) if re.fullmatch(name, m.group(2)))
                if m.group(1) == "next":
                    d = None if wd > today.weekday() else _next_weekday(today, wd, include_today=False)
                else:
                    d = _next_weekday(today, wd, include_today=m.group(1) != "coming")
            out.append((word, d))
            remaining = remaining[:m.start()] + "＿" * len(word) + remaining[m.end():]
    return out, remaining


_DATETIME_EN = re.compile(
    r"\b(?:\d+\s*[ap]\.?\s*m\.?|\d{1,2}:\d{2}|o'clock|"
    + "|".join(_WEEKDAY_FULL_EN)
    + r"|(?:this|next|coming|on)\s+" + _WEEKDAY_WORD_EN
    + "|" + _MONTH_EN + r"\.?\s+\d+"
    + r"|\d{1,2}/\d{1,2}|\d{4}-\d{1,2}-\d{1,2}"
    + r"|\d{1,2}(?:st|nd|rd|th)?\s+" + _MONTH_EN
    + r"|today|tonight|tomorrow|weekend|in\s+\d+\s+days?)\b"
)
_DATETIME_JA = re.compile(r"\d+時|\d+月\d+日|曜|\d+日")


def looks_like_datetime(text: str | None) -> bool:
    """日付・時刻らしい目印の有無を正規表現で返す（設計書 2026-10-18 §4.1）。"""
    normalized = nfkc(text).lower()
    return bool(_DATETIME_EN.search(normalized) or _VAGUE_EN.search(normalized) or _DATETIME_JA.search(normalized))


def find_date_phrases(text: str | None, today: Date, anchor: Date | None = None) -> list[tuple[str, Date | None]]:
    """発話の中の日付の語句と、解いた日付（解けない・幅のある語句は None）。

    長い語句から順に取り出し、取り出した部分は伏せる。「1月の第3土曜」の中の「土曜」を
    「今度の土曜」として別に拾わないため。並びは優先の順（日付の明示 → 月の第◯曜 → 月日 →
    幅のある語句 → 今日・明日 → 曜日 → 週末）。
    月を言わない日（「21日」「the 21st」）は、今の日付（anchor。表示中のプランや決まっている日付）があるときだけ、その月の日として読む。
    日の後ろに曜日があれば（「24日の日曜日」）一つの語句にして日で決める。曜日が合わなければ None（聞き返しは ambiguous_date_choices）。
    """
    return _find_date_phrases(text, today, anchor, [])


def _find_date_phrases(text: str | None, today: Date, anchor: Date | None, conflicts: list[tuple[Date, int]]) -> list[tuple[str, Date | None]]:
    """find_date_phrases の本体。日と曜日が食い違った語句は、（日の読み, 曜日）を conflicts に積む。"""
    if not text:
        return []
    out, remaining = _english_date_pass(text, today, anchor)
    t = _normalize(remaining)

    def take(m: re.Match, d: Date | None, *, weekday_tail: bool = False, head: re.Match | None = None) -> None:
        nonlocal t
        start, end = (head.start() if head else m.start()), m.end()
        tail = _WD_TAIL.match(t, end) if weekday_tail else None
        wd = _WD[head.group(1)] if head else None
        if tail:
            end = tail.end()
            wd = _WD[tail.group(1) or tail.group(2)]
        if wd is not None and d is not None and d.weekday() != wd:
            conflicts.append((d, wd))
            d = None
        out.append((t[start:end], d))
        t = t[:start] + "＿" * (end - start) + t[end:]

    for m in list(_YMD.finditer(t)):
        try:
            d = Date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            d = None
        take(m, d, weekday_tail=True)
    for m in list(_MONTH_NTH.finditer(t)):
        year, next_year, month, nth, wd = m.group(1), m.group(2), m.group(3), int(m.group(4) or 1), _WD[m.group(5)]
        d = None
        ym = _month_of(month, today)
        if ym and (year or next_year):
            ym = (int(year) if year else today.year + 1, ym[1]) if month[0].isdigit() else None
            d = _nth_weekday(*ym, nth, wd) if ym else None
        elif ym:
            d = _nth_weekday(*ym, nth, wd)
            if d is not None and d < today and month[0].isdigit() and ym[1] != today.month:
                d = _nth_weekday(ym[0] + 1, ym[1], nth, wd)  # 月ごと過ぎていれば来年のその月。今月で過ぎたものは聞き返す
        if d is not None and d < today:
            d = None  # 今月の第1土曜が過ぎている、など（ambiguous_date_choices が来年のその日を聞き返す）
        take(m, d)
    for m in list(_REL_MD.finditer(t)):
        ym = _month_of(m.group(1), today)
        d = _ymd_or_none(ym[0], ym[1], int(m.group(2))) if ym else None
        take(m, d if d is not None and d >= today else None, weekday_tail=True)
    for m in list(_MD.finditer(t)):
        mo, dd = (m.group(2), m.group(3)) if m.group(2) else (m.group(4), m.group(5))
        if m.group(1):  # 来年の1月16日
            try:
                d = Date(today.year + 1, int(mo), int(dd))
            except ValueError:
                d = None
        else:
            d = _md(today, int(mo), int(dd))
        take(m, d, weekday_tail=True)
    for m in list(_DAY_JA.finditer(t)):
        if int(m.group(1)) == 1 and not _DAY_ONE_DATE.match(t, m.end()):
            continue
        head = _WD_HEAD.search(t[:m.start()])  # 「日曜日の24日」：曜日が先に来る言い方
        tailed = head is not None or _WD_TAIL.match(t, m.end()) is not None
        if anchor is None and not tailed:
            continue
        take(m, _day_only(today, anchor or today, int(m.group(1))), weekday_tail=True, head=head)
    for m in list(_VAGUE.finditer(t)):
        take(m, None)
    for word, n in sorted(_REL.items(), key=lambda x: -len(x[0])):
        for m in list(re.finditer(re.escape(word), t)):
            take(m, today + timedelta(days=n))
    for m in list(_WEEKDAY.finditer(t)):
        prefix, wd = m.group(1), _WD[m.group(2)]
        monday = today - timedelta(days=today.weekday())
        if prefix == "来週":
            d = monday + timedelta(days=7 + wd)
        elif prefix == "再来週":
            d = monday + timedelta(days=14 + wd)
        elif prefix in ("今週", "この"):
            d = monday + timedelta(days=wd)
            d = d if d >= today else _next_weekday(today, wd, include_today=False)
        elif prefix == "次" and wd > today.weekday():
            d = None
        elif prefix in ("今度", "次"):
            d = _next_weekday(today, wd, include_today=False)
        else:
            d = _next_weekday(today, wd, include_today=True)
        take(m, d)
    for m in list(re.finditer("(再来週|来週|今週)末", t)):
        # 「来週末」の中の「週末」を今週末として拾わない。その週（月曜始まり）の土曜
        monday = today - timedelta(days=today.weekday())
        d = monday + timedelta(days={"今週": 0, "来週": 7, "再来週": 14}[m.group(1)] + 5)
        take(m, d if d >= today else None)
    for m in list(re.finditer("週末", t)):
        take(m, _next_weekday(today, 5, include_today=True))
    return out


def weekend_choices(text: str | None, today: Date) -> list[Date]:
    """「週末」（今度の・今週末・来週末も）は土曜と日曜のどちらか分からないので両方を返す。
    「週末の土曜」「土日の日曜」のように曜日まで言っていれば決めない（研究者 2026-11-08）。"""
    t = text or ""
    m = re.search(r"(再来週|来週|今週)?末|週末|土日|\b(?:this|the|next)\s+weekend\b", t, re.I)
    if not m or ("週末" not in t and "土日" not in t and "weekend" not in t.lower()) or re.search(r"[土日]曜|saturday|sunday", t, re.I):
        return []
    monday = today - timedelta(days=today.weekday())
    prefix = re.search(r"(再来週|来週|今週)末", t)
    if prefix:
        sat = monday + timedelta(days={"今週": 0, "来週": 7, "再来週": 14}[prefix.group(1)] + 5)
    elif re.search(r"\bnext\s+weekend\b", t, re.I):
        sat = monday + timedelta(days=12)
    else:
        sat = _next_weekday(today, 5, include_today=True) if today.weekday() != 6 else today + timedelta(days=6)
    if prefix and prefix.group(1) == "今週" and today.weekday() == 6:
        sat += timedelta(days=7)
    days = [d for d in (sat, sat + timedelta(days=1)) if d >= today]
    return days if len(days) == 2 else []


def _ymd_or_none(year: int, month: int, day: int) -> Date | None:
    try:
        return Date(year, month, day)
    except ValueError:
        return None


def _past_next_year(phrase: str, today: Date, anchor: Date | None = None) -> Date | None:
    """今月の中で、もう過ぎた日（第N◯曜・月日）の言い方のとき、来年のその日。年を言っていない語句だけ。
    1年先に黙って飛ばさず聞き返す。月ごと過ぎている語句は find_date_phrases が来年に読むのでここには来ない。"""
    tail = _WD_TAIL_END.search(phrase)
    if tail:  # 「12月1日の日曜」：曜日の添え書きは外して日を見る。来年のその日が同じ曜日のときだけ提案する
        wd = _WD[tail.group(1) or tail.group(2)]
        suggested = _past_next_year(phrase[:tail.start()], today, anchor)
        return suggested if suggested is not None and suggested.weekday() == wd else None
    day = re.fullmatch(r"(\d{1,2})日", phrase) or re.fullmatch(r"(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)", phrase.lower())
    if day:  # 月を言わない日付で、その月のその日はもう過ぎている。次の月のその日
        if anchor is None:
            return None
        year, month0 = divmod(anchor.year * 12 + anchor.month, 12)
        return _ymd_or_none(year, month0 + 1, int(day.group(1)))
    m = _MONTH_NTH.fullmatch(phrase)
    if m:
        if m.group(1) or m.group(2) or _month_of(m.group(3), today) != (today.year, today.month):
            return None
        return _nth_weekday(today.year + 1, today.month, int(m.group(4) or 1), _WD[m.group(5)])
    m = _MD.fullmatch(phrase)
    if m and not m.group(1):
        month, day = int(m.group(2) or m.group(4)), int(m.group(3) or m.group(5))
        return _ymd_or_none(today.year + 1, month, day) if month == today.month and day < today.day else None
    low = phrase.lower()
    n = _NTH_EN.fullmatch(low)
    if n and not n.group("year") and _nth_en(n, today) is None:
        month = next(i for i, name in enumerate(_MONTH_NAMES_EN, 1) if re.fullmatch(name, n.group("month")))
        return _nth_en(n, today, next_year=True) if month == today.month else None
    e = _MD_EN.fullmatch(low)
    if e and not e.group("year"):
        month = next(i for i, name in enumerate(_MONTH_NAMES_EN, 1) if re.fullmatch(name, e.group("month") or e.group("month_last")))
        day = int(e.group("day") or e.group("day_first"))
        return _ymd_or_none(today.year + 1, month, day) if month == today.month and day < today.day else None
    return None


_DAY_PAIR_JA = re.compile(r"(?:(\d{1,2})月)?(\d{1,2})日(?:か|または|もしくは|あるいは|or)(\d{1,2})日")
_DAY_PAIR_EN = re.compile(r"\b(" + _MONTH_EN + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?\s+(?:or|and)\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\b")


def _day_pair(text: str | None, today: Date, anchor: Date | None) -> list[Date]:
    """「4月17日か18日」「April 17th or 18th」：同じ月の 2 つの日の候補。2 つとも決まるときだけ、どちらかを聞き返す候補にする（2 つ目の日を今の月の日と読まない）。"""
    folded = unicodedata.normalize("NFKC", text or "").lower()
    m = _DAY_PAIR_JA.search(_normalize(folded)) if text else None
    if m:
        month = int(m.group(1)) if m.group(1) else None
        days = [int(m.group(2)), int(m.group(3))]
    else:
        e = _DAY_PAIR_EN.search(folded)
        if not e:
            return []
        month = next(i for i, name in enumerate(_MONTH_NAMES_EN, 1) if re.fullmatch(name, e.group(1)))
        days = [int(e.group(2)), int(e.group(3))]
    found = [_md(today, month, d) if month else _day_only(today, anchor or today, d) for d in days]
    return sorted({d for d in found if d is not None}) if len(set(found)) == 2 and None not in found else []


def ambiguous_date_choices(text: str | None, today: Date, anchor: Date | None = None) -> list[Date]:
    """Return both readings only for an unresolved next weekday in the current week, or a day whose weekday does not match."""
    weekend = weekend_choices(text, today)
    if weekend:
        return weekend
    pair = _day_pair(text, today, anchor)
    if pair:
        return pair
    conflicts: list[tuple[Date, int]] = []
    phrases = _find_date_phrases(text, today, anchor, conflicts)
    for reading, wd in conflicts:  # 「25日の日曜日」：25日（月）と、その日に一番近い日曜のどちらか
        near = reading + timedelta(days=(wd - reading.weekday() + 3) % 7 - 3)
        if near < today:
            near += timedelta(days=7)
        return sorted([reading, near])
    for phrase, day in phrases:
        if day is not None:
            continue
        past = _past_next_year(phrase, today, anchor)
        if past:
            return [past]
        en = _WEEKDAY_EN.fullmatch(phrase)
        ja = _WEEKDAY.fullmatch(phrase.removesuffix("日"))
        wd = None
        if en and en.group(1) == "next":
            wd = next(i for i, name in enumerate(_WEEKDAY_NAMES_EN) if re.fullmatch(name, en.group(2)))
        elif ja and ja.group(1) == "次":
            wd = _WD[ja.group(2)]
        if wd is not None and wd > today.weekday():
            coming = _next_weekday(today, wd, include_today=False)
            return [coming, coming + timedelta(days=7)]
    return []


def date_choice_question(days: list[Date], lang: str = "ja", today: Date | None = None) -> str:
    if len(days) == 1:  # 過ぎた日の言い方（今月の第1土曜など）。来年のその日（月を言わない日付なら来月のその日）だけを提案する
        first = md_label(days[0], lang)
        when = ("next month's" if lang == "en" else "来月の") if today is not None and (days[0].year * 12 + days[0].month) - (today.year * 12 + today.month) == 1 \
            else ("next year's" if lang == "en" else "来年の")
        return (f"That date has already passed. Would you like {when} {first}?" if lang == "en"
                else f"その日は過ぎています。{when}{first}にしますか？")
    first, second = (md_label(day, lang) for day in days)
    return (f"Do you mean {first} or {second}?" if lang == "en"
            else f"{first}と{second}のどちらですか？")


def parse_date_text(text: str | None, today: Date, anchor: Date | None = None) -> Date | None:
    """発話の日付の語句を日付にする。解けなければ None（日付だけを聞く：§3.2 #1）。

    解くもの: 今日／明日／明後日、（今度の・次の・この・今週の・来週の・再来週の）◯曜（日）、週末、
    M月D日、M/D、YYYY-MM-DD、YYYY/M/D、YYYY年M月D日、M月（の）第K◯曜（今月・来月・再来月も）。
    - 「今度の◯曜」は今日より後の最初の◯曜（今日が◯曜なら1週間後）
    - 「次の◯曜」・next weekday は今週の未来の曜日なら曖昧なので None
    - 「この・今週の◯曜」は今週（月曜始まり）の◯曜。過ぎていれば次の◯曜
    - 「◯曜」だけなら今日を含めて最初の◯曜
    - 「来週の◯曜」は次の週（月曜始まり）の◯曜
    - 月の語句（M月・来月）は今日より前なら来年。「1月中旬」「来月の土曜」「2月30日」のように
      解けない語句が1つでもあれば None。中の「土曜」などを拾って別の日にしない（ライブ試験の誤り）
    """
    found = find_date_phrases(text, today, anchor)
    if not found or any(d is None for _, d in found) or weekend_choices(text, today):
        return None
    return found[0][1]


def date_chip_candidates(today: Date, lang: str = "ja") -> list[tuple[str, Date]]:
    """日付の候補チップ（今日・明日・今度の土曜・今度の日曜）。同じ日は1つにまとめる。"""
    out: list[tuple[str, Date]] = []
    for label, d in (
        (t("date.today", lang), today),
        (t("date.tomorrow", lang), today + timedelta(days=1)),
        (t("date.next_sat", lang), _next_weekday(today, 5, include_today=False)),
        (t("date.next_sun", lang), _next_weekday(today, 6, include_today=False)),
    ):
        if all(d != x for _, x in out):
            out.append((label, d))
    return out


# ---------------------------------------------------------------------------
# 幅のある日付の語句（「1月中旬」「来月」「年末」）→ 期間。日付の候補チップに使う（実装メモ §17）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Period:
    label: str  # 発話の語句（「1月中旬」）
    start: Date
    end: Date  # この日を含む


_PART = {
    "上旬": (1, 10), "初旬": (1, 10), "初め": (1, 10), "はじめ": (1, 10), "頭": (1, 10),
    "中旬": (11, 20), "半ば": (11, 20), "中ごろ": (11, 20), "中頃": (11, 20),
    "下旬": (21, 31), "末": (21, 31), "終わり": (21, 31),
}
_PERIOD_MONTH = re.compile(
    r"(?:(\d{4})年|(来年)の?)?" + _MONTH + r"の?(上旬|初旬|初め|はじめ|頭|中旬|半ば|中ごろ|中頃|下旬|末|終わり)?"
)
_PERIOD_WEEK = re.compile(r"(再来週|来週|今週)(?!末|の?[月火水木金土日]曜)")
# (語句, 開始の月日, 終了の月日)。終了が開始より前なら年をまたぐ
_SEASONS: tuple[tuple[str, tuple[int, int], tuple[int, int]], ...] = (
    ("年末年始", (12, 28), (1, 4)),
    ("ゴールデンウィーク", (4, 29), (5, 6)),
    ("GW", (4, 29), (5, 6)),
    ("お盆", (8, 13), (8, 16)),
    ("夏休み", (7, 20), (8, 31)),
    ("冬休み", (12, 25), (1, 7)),
    ("春休み", (3, 25), (4, 7)),
    ("年末", (12, 26), (12, 31)),
    ("お正月", (1, 1), (1, 5)),
    ("正月", (1, 1), (1, 5)),
    ("年始", (1, 1), (1, 5)),
)


def _month_end(y: int, m: int) -> int:
    return ((Date(y + (m == 12), m % 12 + 1, 1)) - timedelta(days=1)).day


def find_period(text: str | None, today: Date) -> Period | None:
    """発話の中の幅のある日付の語句を、今日以降の期間にする。無ければ None。

    解くもの: M月（上旬・中旬・下旬・初め・半ば・末…）、今月・来月・再来月（同）、来年のM月、
    今週・来週・再来週（曜日の無いもの）、年末・年始・正月・年末年始・GW・お盆・夏休み・冬休み・春休み。
    数字の月・季節の語句は、期間の終わりが今日より前なら来年。期間が今日をまたげば今日から。
    1日に決まる語句（「1月16日」「1月の第3土曜」）はここでは扱わない（parse_date_text）。
    """
    if not text:
        return None
    english, remaining = _english_date_pass(text, today)
    for word, d in english:
        m = _VAGUE_EN.fullmatch(word)
        if d is not None or m is None:
            continue
        japanese = None
        if m.group("part"):
            mo = next(i for i, name in enumerate(_MONTH_NAMES_EN, 1) if re.fullmatch(name, m.group("month")))
            japanese = f"{mo}月" + {"late": "下旬", "early": "上旬", "mid": "中旬"}[m.group("part")]
        elif m.group("relative"):
            japanese = {"this": "今", "next": "来"}[m.group("relative")] + {"week": "週", "month": "月"}[m.group("unit")]
        if japanese:
            period = find_period(japanese, today)
            if period is not None:
                return Period(word, period.start, period.end)
    t = _normalize(remaining)
    # 1日に決まる語句・曜日つきの語句は伏せる（「1月の第3土曜」の「1月」を期間にしない）
    for pat in (_YMD, _MONTH_NTH, _MD):
        t = pat.sub(lambda m: "＿" * len(m.group(0)), t)

    for word, (m1, d1), (m2, d2) in _SEASONS:
        if word not in t:
            continue
        for y in (today.year - 1, today.year, today.year + 1):
            start = Date(y, m1, d1)
            end = Date(y + (1 if (m2, d2) < (m1, d1) else 0), m2, d2)
            if end >= today:
                return Period(word, max(start, today), end)

    m = _PERIOD_MONTH.search(t)
    if m:
        year, next_year, month, part = m.group(1), m.group(2), m.group(3), m.group(4)
        ym = _month_of(month, today)
        if ym is not None:
            y, mo = ym
            if year:
                y = int(year)
            elif next_year and month[0].isdigit():
                y = today.year + 1
            lo, hi = _PART.get(part or "", (1, 31))
            last = _month_end(y, mo)
            start, end = Date(y, mo, lo), Date(y, mo, min(hi, last))
            if end < today and month[0].isdigit() and not year and not next_year:
                last = _month_end(y + 1, mo)
                start, end = Date(y + 1, mo, lo), Date(y + 1, mo, min(hi, last))
            if end >= today:
                return Period(m.group(0).rstrip("の"), max(start, today), end)
            return None

    w = _PERIOD_WEEK.search(t)
    if w:
        monday = today - timedelta(days=today.weekday())
        start = monday + timedelta(days={"今週": 0, "来週": 7, "再来週": 14}[w.group(1)])
        end = start + timedelta(days=6)
        return Period(w.group(1), max(start, today), end)
    return None


_BARE_MONTH_EN = re.compile(r"\b(?:in|during|of|for)\s+(" + _MONTH_EN + r")\b")
# 季節の語 → 最初の月・最後の月（気象庁の区分）。知識の質問（「冬にできることは？」）だけで使う
_SEASON_MONTHS = (
    (re.compile(r"春(?!休み)|\bspring\b"), 3, 5), (re.compile(r"夏(?!休み)|\bsummer\b"), 6, 8),
    (re.compile(r"秋(?!田)|\b(?:autumn|fall)\b"), 9, 11), (re.compile(r"冬(?!休み)|\bwinter\b"), 12, 2),
)


def question_period(text: str | None, today: Date) -> Period | None:
    """知識の質問（「10月の見どころは？」）で聞かれている期間。find_period に、英語の「in October」と季節の語を足したもの。

    find_period は計画の日付の聞き返しにも使うので、そちらの読み方は変えない。
    "May I …" の may は月ではない（in・during などの前置詞が前にあるときだけ月とみなす）。
    季節の最中なら今日から、そうでなければ次の季節（冬は12〜2月）。
    """
    period = find_period(text, today)
    if period is not None or not text:
        return period
    lowered = unicodedata.normalize("NFKC", text).lower()
    m = _BARE_MONTH_EN.search(lowered)
    if m is not None:
        month = next(i for i, name in enumerate(_MONTH_NAMES_EN, 1) if re.fullmatch(name, m.group(1)))
        found = find_period(f"{month}月", today)
        return Period(m.group(0), found.start, found.end) if found else None
    for pattern, first, last in _SEASON_MONTHS:
        word = pattern.search(lowered)
        if word is None:
            continue
        begin, end = find_period(f"{first}月", today), find_period(f"{last}月", today)
        if begin is None or end is None:
            return None
        return Period(word.group(0), today if end.end < begin.start else begin.start, end.end)
    return None


def short_label(d: Date, lang: str = "ja") -> str:
    """「1/16（土）」。祝日は「1/11（月・祝）」。英語は "Sat 1/16"・"Mon 1/11 (holiday)"。"""
    hol = t("date.holiday", lang) if is_holiday(d) and d.weekday() < 5 else ""
    return t("date.short", lang, m=d.month, d=d.day, wd=t(f"wd.{d.weekday()}", lang), hol=hol)


PERIOD_CHIPS_MAX = 4


def period_chip_candidates(period: Period, first: Date, lang: str = "ja") -> list[tuple[str, Date]]:
    """期間の中の候補日（first 以降）。土日・祝日を先に、日付の順に4つまで。

    土日・祝日が2日に満たない（お盆・来週の平日など）ときは、期間の早い日で4つまで埋める。
    """
    days = []
    d = max(period.start, first)
    while d <= period.end:
        days.append(d)
        d += timedelta(days=1)
    off = [x for x in days if is_weekend_or_holiday(x)]
    picked = off[:PERIOD_CHIPS_MAX]
    if len(picked) < 2:
        picked = sorted({*picked, *days[: PERIOD_CHIPS_MAX - len(picked)]})
    return [(short_label(x, lang), x) for x in sorted(picked)[:PERIOD_CHIPS_MAX]]


# ---------------------------------------------------------------------------
# 出発・終了の語句の解釈（設計書 field-experiment-design §5.2。LLM に計算させない）
# ---------------------------------------------------------------------------

NOW = -1  # 「今から」。呼び出し側が今の時刻（今日のとき）か 9:00 に読み替える

_KANJI_HOUR = re.compile(r"(?:[一二]?十[一二三四]?|[一二三四五六七八九])(?=時(?!間))")
_START_WORDS: tuple[tuple[re.Pattern, int], ...] = (
    (re.compile(r"今から|いまから"), NOW),
    (re.compile(r"早朝"), 6 * 60),
    (re.compile(r"朝早(?:く|め|い)|早起き"), 7 * 60),
    (re.compile(r"朝イチ|朝いち|朝一"), 8 * 60),
    (re.compile(r"朝から|朝だけ|午前(?:中)?から|午前中に(?!帰|戻|終|は)"), 9 * 60),
    (re.compile(r"お?昼過ぎ|お?昼すぎ"), 13 * 60),
    (re.compile(r"お?昼(?=まで)"), 12 * 60),
    (re.compile(r"お?昼から|ひるから|お?昼(?:ごろ|頃|くらい|ぐらい)?に?(?=着|出発|スタート)"), 12 * 60),
    (re.compile(r"午後から|午後に|午後だけ"), 13 * 60),
)
# お昼の時刻（「お昼を12時にして」「lunch at noon」）。出発・終了の時刻ではないので読まない
LUNCH_TIME = re.compile(
    r"(?:お昼|おひる|昼食|昼ご飯|昼ごはん|ランチ)(?:タイム)?(?:の(?:時間|時刻))?(?:は|を|も|が|に)?(?:午前|午後|昼)?(?:\d{1,2}(?:時(?:半|\d{1,2}分)?|:\d{2})|正午)"
    r"|\b(?:lunch|lunchtime)(?:\s+time)?\s+(?:at|to|around|by|for|from)?\s*(?:noon|midday|\d{1,2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?)(?![\w:])"
    # 「Make lunch later, around 1 pm」「Move lunch earlier, around 11:30」：lunch と時刻のあいだに語があっても、出発・帰りの語が挟まらなければお昼の時刻
    r"|\b(?:lunch|lunchtime)\b(?:(?!\b(?:start|leave|depart|back|return|finish|end|until|till|by)\b)[^.!?\n]){0,40}?\b(?:at|to|around|about)\s+(?:noon|midday|\d{1,2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?)(?![\w:])")
# 「午前中だけ」は 9時から13時まで（滞在の問いの「午前だけ（9時〜13時）」と同じ）
_MORNING_ONLY = re.compile(r"午前(?:中)?(?:だけ|のみ)")
_MORNING_START, _MORNING_END = 9 * 60, 13 * 60
_END_WORDS = re.compile(r"夕方まで|日没まで|日暮れまで|暗くなる(?:前|まで)|夜まで")
# 「午後2時」「10時半」「10時15分」「10:30」。「3時間」は時刻ではない
_CLOCK = re.compile(r"(午前|午後|朝|昼|夕方)?(\d{1,2})(?:時(?!間)(半|(\d{1,2})分)?|:(\d{2}))")
# 範囲の区切り（「13:00-16:00」「13時〜16時」）。あとの時刻は終了
_RANGE_DASH = "-~〜～–—"
# 時刻の前に終わりを表す語がある（「終わりを3時に」「帰りは4時」「終了時刻を15時に」）
_END_BEFORE = re.compile(r"(?:終わり|終了|帰り|帰着|戻り|帰宅|解散)(?:時刻|時間)?(?:を|は|も|が)?$")
# 時刻のあとが終わりを表す（「15時まで」「15時までに帰る」「15時には戻る」）
_END_AFTER = re.compile(r"^(?:(?:くらい|ぐらい|ごろ|頃)?(?:まで|には(?=帰|戻|終))|(?:に|には|頃に|ごろに|頃には|ごろには)?(?:戻(?!して|そう|したい)|帰|終))")


# 英語は空白を消す前に照合する（設計書 2026-10-18 §4.2）。
_CUE_EN = r"end\s+at|finish\s+at|be\s+back\s+at|starting\s+at|start\s+at|leave\s+at|depart\s+at|back\s+by|return\s+by|finish\s+by|around|from|at|by|before|until|till"
_END_CUE_EN = re.compile(r"(?:end\s+at|finish\s+at|by|before|until|till|back\s+by|return\s+by|finish\s+by|be\s+back\s+at)\Z")
_TIME_EN = r"(?P<{0}hour>\d{{1,2}})(?::(?P<{0}minute>\d{{2}}))?(?:\s*(?P<{0}marker>[ap]\.?m\.?|o'clock))?(?![\w:])"
_COUNT_EN = re.compile(r"\s+(?:people|persons?|adults?|kids?|children|hours?|days?|minutes?|nights?|cars?)\b")
_CLOCK_EN = re.compile(r"\b(?:(?P<cue>" + _CUE_EN + r")\s+)?" + _TIME_EN.format(""))
_RANGE_EN = re.compile(
    r"\b(?:(?:from|between)\s+)?" + _TIME_EN.format("left_")
    + r"\s*(?P<separator>to\b|and\b|[-~〜～–—])\s*" + _TIME_EN.format("right_")
)
_START_WORDS_EN = (
    (re.compile(r"\b(?:right\s+now|now)\b"), NOW),
    (re.compile(r"\b(?:this\s+morning|in\s+the\s+morning|early(?!\s+(?:afternoon|evening|night)\b)(?!\s+(?:(?:in|on)\s+)?" + _MONTH_EN + r"\b))\b"), 540),
    (re.compile(r"\b(?:early\s+afternoon|this\s+afternoon|in\s+the\s+afternoon|after\s+lunch)\b"), 780),
    (re.compile(r"\b(?:from\s+)?(?:noon|midday)\b"), 720),
)
_MORNING_ONLY_EN = re.compile(r"\b(?:morning\s+only|only\s+(?:in\s+)?the\s+morning|just\s+(?:in\s+)?the\s+morning|(?:in\s+)?the\s+morning\s+only)\b")
_END_WORDS_EN = re.compile(r"\b(?:until|till|before|to)\s+(?:sunset|dark|evening|night)\b")


def _english_time_pass(text: str, sun: SunTimes) -> tuple[int | None, int | None, str]:
    """英語の時刻を解き、同じ長さで伏せた残りを返す（設計書 2026-10-18 §4.2）。"""
    remaining = unicodedata.normalize("NFKC", text).lower()
    start = end = None

    def blank(m: re.Match) -> None:
        nonlocal remaining
        remaining = remaining[:m.start()] + "＿" * (m.end() - m.start()) + remaining[m.end():]

    def minutes(m: re.Match, prefix: str = "", inherit_pm: bool = False, is_end: bool = False) -> int | None:
        h = int(m.group(prefix + "hour"))
        minute = int(m.group(prefix + "minute") or 0)
        marker = (m.group(prefix + "marker") or "").replace(".", "")
        if minute >= 60 or h > 24 or (marker in ("am", "pm") and not 1 <= h <= 12):
            return None
        if marker == "am":
            h %= 12
        elif marker == "pm":
            h = h % 12 + 12
        elif (1 <= h <= 4 or ((is_end or inherit_pm) and 1 <= h <= 6)) and marker in ("", "o'clock"):
            h += 12
        return h * 60 + minute

    for m in list(_RANGE_EN.finditer(remaining)):
        # 人数・所要時間を時刻の範囲にしない（設計書 2026-10-18 §2・§4.2）。
        if _COUNT_EN.match(remaining, m.end()):
            blank(m)
            continue
        # and は between と組み合わせたときだけ範囲の目印にする。
        if m.group("separator") == "and" and not m.group(0).startswith("between"):
            continue
        if not (m.group(0).startswith(("from", "between")) or m.group("separator") == "to"
                or m.group("left_marker") or m.group("right_marker")):
            continue
        left = minutes(m, "left_", (m.group("right_marker") or "").replace(".", "") == "pm")
        right = minutes(m, "right_", is_end=True)
        if left is not None and right is not None:
            start = left if start is None else start
            end = right if end is None else end
        blank(m)
    # コロンだけの時刻は日本語と共通なので、既存の処理に任せる。
    for m in list(_CLOCK_EN.finditer(remaining)):
        if not (m.group("cue") or m.group("marker")):
            continue
        if _COUNT_EN.match(remaining, m.end()):
            blank(m)
            continue
        v = minutes(m, is_end=bool(m.group("cue") and _END_CUE_EN.fullmatch(m.group("cue"))))
        if v is not None:
            if m.group("cue") and _END_CUE_EN.fullmatch(m.group("cue")):
                end = v if end is None else end
            else:
                start = v if start is None else start
        blank(m)
    for m in list(_MORNING_ONLY_EN.finditer(remaining)):
        start, end = _MORNING_START if start is None else start, _MORNING_END if end is None else end
        blank(m)
    for pattern, value in _START_WORDS_EN:
        for m in list(pattern.finditer(remaining)):
            # 否定・程度の early を出発時刻にしない（設計書 2026-10-18 §2・§4.2）。
            if m.group(0) == "early" and re.search(
                    r"\b(?:too|not|no\s+need\s+to(?:\s+start)?)\s+$", remaining[:m.start()]):
                continue
            if re.search(r"(?:back|return|finish)\s+(?:by|at)\s*$", remaining[:m.start()]):
                end = value if end is None else end
            else:
                start = value if start is None else start
            blank(m)
    for m in list(_END_WORDS_EN.finditer(remaining)):
        end = sun.sunset if end is None else end
        blank(m)
    return start, end, remaining


def parse_time_text(text: str | None, sun: SunTimes) -> tuple[int | None, int | None] | None:
    """出発・終了の語句を（出発, 終了）の分にする。言っていない側は None。何も解けなければ None。

    英語は目印つきの時刻・範囲・語句を先に読む（設計書 2026-10-18 §4.2）。
    解くもの（§5.2 の表）: 今から → NOW、朝イチ・朝一・朝から・午前中に出る → 9:00、
    お昼過ぎ・昼から・午後から・午後に → 13:00、N時（半・M分）・N:MM → その時刻（あとに「まで」
    「までに帰る・戻る」が続けば終了）、夕方まで・日没まで・暗くなる前・夜まで → 終了 日の入り。
    午後・夕方の指定と、指定のない1〜4時・終了の5〜6時は午後とみなす。
    出発の5〜6時は朝として読み、下限の判定は条件の側（preferences._set_time）でする。
    """
    if not text:
        return None
    text = LUNCH_TIME.sub(lambda m: "＿" * len(m.group(0)), unicodedata.normalize("NFKC", text).lower())
    start, end, remaining = _english_time_pass(text, sun)
    t = _KANJI_HOUR.sub(lambda m: str(kanji_to_int(m.group(0))), _normalize(remaining))
    range_end = re.search(r"(?:\d{1,2}時(?:半|\d{1,2}分)?|\d{1,2}:\d{2})から(?P<end>(?:午後|午前)?\d{1,2}(?:時|:))", t)
    for m in _CLOCK.finditer(t):
        prefix, h = m.group(1), int(m.group(2))
        mins = 30 if m.group(3) == "半" else int(m.group(4) or m.group(5) or 0)
        is_end = bool(_END_AFTER.match(t[m.end():]) or _END_BEFORE.search(t[:m.start()]) or (m.start() > 0 and t[m.start() - 1] in _RANGE_DASH)
                      or (range_end and m.start() == range_end.start("end")))
        if (prefix in ("午後", "昼", "夕方") and h < 12) or (prefix is None and (1 <= h <= 4 or (is_end and 1 <= h <= 6))):
            h += 12
        if h > 24 or mins >= 60:
            continue
        v = h * 60 + mins
        if is_end:
            end = v if end is None else end
        else:
            start = v if start is None else start
        t = t[: m.start()] + "＿" * (m.end() - m.start()) + t[m.end():]
    morning_only = _MORNING_ONLY.search(t)
    if morning_only:
        start = _MORNING_START if start is None else start  # 終わりは、所要の語句（「3時間くらい」）が無いときだけ13時（下）
        t = t[: morning_only.start()] + "＿" * (morning_only.end() - morning_only.start()) + t[morning_only.end():]
    if start is None:
        for pat, v in _START_WORDS:
            m = pat.search(t)
            if m:
                if _END_AFTER.match(t[m.end():]):
                    end = (14 * 60 if re.search(r"過ぎ|すぎ", m.group(0)) else v) if end is None else end
                else:
                    start = v
                break
    if end is None and _END_WORDS.search(t):
        end = sun.sunset  # 「夜まで」も日の入りで切る（17:00 との早い方は条件の側）
    duration = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)時間(?:くらい|ぐらい|程度|だけ)", t)
    if duration and start is not None and start >= 0 and end is None:
        minutes = int(float(duration[1]) * 60)
        if 0 < minutes <= 24 * 60:
            end = start + minutes
    if morning_only and end is None:
        end = _MORNING_END
    if start is None and end is None:
        return None
    return start, end


def clock_label(n, lang):
    if lang == "en":
        return hm(n)
    return f"{n//60}時" + ("半" if n%60 == 30 else f"{n%60}分" if n%60 else "")
