"""気象庁の予報・警報・火山の取得・解析・キャッシュ（clients層。docs/21_stage2_design.md §5.3）。

取得元:
  予報   bosai の予報JSON（秋田 050000 の「沿岸」050010、山形 060000 の「庄内」060030）
  警報   防災情報XML `extra.xml`（無ければ長期フィード `extra_l.xml`）の気象警報・注意報（H27 = VPWW54）
  火山   防災情報XML `eqvol_l.xml` の鳥海山の噴火警報・解説情報。平常時は配信されない

3つは独立に取得し、どれかが失敗しても例外は投げない（errors に記録し *_ok=False。
呼び出し側は「不明」として安全側に倒す：21編 §4.3）。

依存規則: この層は LLM・LangChain を一切知らない。参照するのは schemas と core.settings のみ。
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from datetime import date as Date
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.settings import Settings, get_settings
from app.schemas.weather import (
    DayForecast,
    VolcanoStatus,
    WarningItem,
    WarningLevel,
    WeatherContext,
)

JST = timezone(timedelta(hours=9))

FORECAST_URL = "https://www.jma.go.jp/bosai/forecast/data/forecast/{pref}.json"
EXTRA_FEED_URL = "https://www.data.jma.go.jp/developer/xml/feed/extra.xml"
EXTRA_LONG_FEED_URL = "https://www.data.jma.go.jp/developer/xml/feed/extra_l.xml"
EQVOL_FEED_URL = "https://www.data.jma.go.jp/developer/xml/feed/eqvol_l.xml"

# 県コード → (3日予報の区域コード, 3日予報の気温の地点名)。週間予報は県の先頭の区域・地点を使う
FORECAST_AREAS: dict[str, tuple[str, str]] = {
    "050000": ("050010", "秋田"),  # 秋田県 沿岸（にかほ・由利本荘）
    "060000": ("060030", "酒田"),  # 山形県 庄内（遊佐・酒田）
}
# 警報を見る市町村 → 発表官署（フィードの author）
TARGET_MUNICIPALITIES: dict[str, str] = {
    "にかほ市": "秋田地方気象台",
    "由利本荘市": "秋田地方気象台",
    "遊佐町": "山形地方気象台",
    "酒田市": "山形地方気象台",
}
VOLCANO_NAME = "鳥海山"

# TTL（秒）。失敗は短く覚えておき、気象庁が落ちている間に毎回5秒待たないようにする
TTL_FORECAST = 600.0
TTL_WARNINGS = 300.0
TTL_VOLCANO = 600.0
TTL_FAILURE = 60.0

_ATOM = "{http://www.w3.org/2005/Atom}"
_HEAD = "{http://xml.kishou.go.jp/jmaxml1/informationBasis1/}"
_MET = "{http://xml.kishou.go.jp/jmaxml1/body/meteorology1/}"
_USER_AGENT = "chokai-agent/0.1 (+https://github.com/; JMA open data client)"

# ---------------------------------------------------------------------------
# 天気コード → 文（週間予報は文が無いのでコードから引く）。気象庁の天気予報ページが使う全 118 コード（TELOPS）。
# 表記は日本語の文に合わせ「晴」→「晴れ」「曇」→「くもり」。表にないコードだけ百の位で丸める
# ---------------------------------------------------------------------------

_WEATHER_TEXT = {
    "100": "晴れ", "101": "晴れ時々くもり", "102": "晴れ一時雨", "103": "晴れ時々雨", "104": "晴れ一時雪", "105": "晴れ時々雪",
    "106": "晴れ一時雨か雪", "107": "晴れ時々雨か雪", "108": "晴れ一時雨か雷雨", "110": "晴れ後時々くもり", "111": "晴れ後くもり",
    "112": "晴れ後一時雨", "113": "晴れ後時々雨", "114": "晴れ後雨", "115": "晴れ後一時雪", "116": "晴れ後時々雪", "117": "晴れ後雪",
    "118": "晴れ後雨か雪", "119": "晴れ後雨か雷雨", "120": "晴れ朝夕一時雨", "121": "晴れ朝の内一時雨", "122": "晴れ夕方一時雨",
    "123": "晴れ山沿い雷雨", "124": "晴れ山沿い雪", "125": "晴れ午後は雷雨", "126": "晴れ昼頃から雨", "127": "晴れ夕方から雨", "128": "晴れ夜は雨",
    "130": "朝の内霧後晴れ", "131": "晴れ明け方霧", "132": "晴れ朝夕くもり", "140": "晴れ時々雨で雷を伴う", "160": "晴れ一時雪か雨",
    "170": "晴れ時々雪か雨", "181": "晴れ後雪か雨",
    "200": "くもり", "201": "くもり時々晴れ", "202": "くもり一時雨", "203": "くもり時々雨", "204": "くもり一時雪", "205": "くもり時々雪",
    "206": "くもり一時雨か雪", "207": "くもり時々雨か雪", "208": "くもり一時雨か雷雨", "209": "霧", "210": "くもり後時々晴れ",
    "211": "くもり後晴れ", "212": "くもり後一時雨", "213": "くもり後時々雨", "214": "くもり後雨", "215": "くもり後一時雪", "216": "くもり後時々雪",
    "217": "くもり後雪", "218": "くもり後雨か雪", "219": "くもり後雨か雷雨", "220": "くもり朝夕一時雨", "221": "くもり朝の内一時雨",
    "222": "くもり夕方一時雨", "223": "くもり日中時々晴れ", "224": "くもり昼頃から雨", "225": "くもり夕方から雨", "226": "くもり夜は雨",
    "228": "くもり昼頃から雪", "229": "くもり夕方から雪", "230": "くもり夜は雪", "231": "くもり海上海岸は霧か霧雨", "240": "くもり時々雨で雷を伴う",
    "250": "くもり時々雪で雷を伴う", "260": "くもり一時雪か雨", "270": "くもり時々雪か雨", "281": "くもり後雪か雨",
    "300": "雨", "301": "雨時々晴れ", "302": "雨時々止む", "303": "雨時々雪", "304": "雨か雪", "306": "大雨", "308": "雨で暴風を伴う",
    "309": "雨一時雪", "311": "雨後晴れ", "313": "雨後くもり", "314": "雨後時々雪", "315": "雨後雪", "316": "雨か雪後晴れ",
    "317": "雨か雪後くもり", "320": "朝の内雨後晴れ", "321": "朝の内雨後くもり", "322": "雨朝晩一時雪", "323": "雨昼頃から晴れ",
    "324": "雨夕方から晴れ", "325": "雨夜は晴れ", "326": "雨夕方から雪", "327": "雨夜は雪", "328": "雨一時強く降る", "329": "雨一時みぞれ",
    "340": "雪か雨", "350": "雨で雷を伴う", "361": "雪か雨後晴れ", "371": "雪か雨後くもり",
    "400": "雪", "401": "雪時々晴れ", "402": "雪時々止む", "403": "雪時々雨", "405": "大雪", "406": "風雪強い", "407": "暴風雪",
    "409": "雪一時雨", "411": "雪後晴れ", "413": "雪後くもり", "414": "雪後雨", "420": "朝の内雪後晴れ", "421": "朝の内雪後くもり",
    "422": "雪昼頃から雨", "423": "雪夕方から雨", "425": "雪一時強く降る", "426": "雪後みぞれ", "427": "雪一時みぞれ", "450": "雪で雷を伴う",
}
_WEATHER_FALLBACK = {"1": "晴れ", "2": "くもり", "3": "雨", "4": "雪"}


def weather_text_for(code: str) -> str:
    return _WEATHER_TEXT.get(code) or _WEATHER_FALLBACK.get(code[:1], "不明")


# ---------------------------------------------------------------------------
# 予報JSONの解析
# ---------------------------------------------------------------------------


def _parse_dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(JST)


def _int_or_none(s: Any) -> int | None:
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


def _float_or_none(s: Any) -> float | None:
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _at(lst: list | None, i: int) -> Any:
    return lst[i] if lst and i < len(lst) else None


def _area(ts: dict, code: str | None = None, name: str | None = None) -> dict | None:
    """timeSeries の areas から区域コードか地点名で選ぶ。どちらも無ければ先頭。"""
    areas = ts.get("areas") or []
    for a in areas:
        info = a.get("area", {})
        if (code and info.get("code") == code) or (name and info.get("name") == name):
            return a
    return areas[0] if (areas and not code and not name) else None


def parse_forecast(data: list, pref_code: str) -> list[DayForecast]:
    """予報JSON（[0]=3日予報 区域別、[1]=週間予報 県単位）を日付ごとの DayForecast に統合する。

    3日予報が覆う日はその値（降水確率は6時間ごとの最大）を優先し、欠けた項目は週間予報で補う。
    夕方の発表では「今日＋週間予報7日」の8日分になる（気象庁が出す範囲をそのまま返す）。
    """
    area_code, station = FORECAST_AREAS[pref_code]
    # date → {"code","text","pop","temp","area"}。後から入れた週間予報は空欄だけを埋める
    days: dict[Date, dict[str, Any]] = {}

    short = data[0] if data else {}
    sts = short.get("timeSeries") or []
    if len(sts) >= 1 and (a := _area(sts[0], code=area_code)):
        for i, t in enumerate(sts[0]["timeDefines"]):
            if not (code := _at(a.get("weatherCodes"), i)):
                continue
            # 「晴れ　時々　くもり」の全角空白を詰める
            text = re.sub(r"\s+", "", _at(a.get("weathers"), i) or "")
            d = days.setdefault(_parse_dt(t).date(), {})
            d.update(code=code, text=text or weather_text_for(code), area=area_code)
    if len(sts) >= 2 and (a := _area(sts[1], code=area_code)):
        for t, p in zip(sts[1]["timeDefines"], a.get("pops", [])):
            if (v := _int_or_none(p)) is None:
                continue
            d = days.setdefault(_parse_dt(t).date(), {})
            d["pop"] = max(d.get("pop", v), v)
            hour = _parse_dt(t).hour
            d.setdefault("periods", {})[f"{hour:02d}–{hour + 6:02d}"] = v
    if len(sts) >= 3 and (a := _area(sts[2], name=station)):
        for t, v in zip(sts[2]["timeDefines"], a.get("temps", [])):
            dt = _parse_dt(t)
            # 9時の値が日中の最高気温（0時は最低気温）
            if (tv := _float_or_none(v)) is not None and dt.hour in (0, 9):
                days.setdefault(dt.date(), {})["temp" if dt.hour == 9 else "min"] = tv

    weekly = data[1] if len(data) > 1 else {}
    wts = weekly.get("timeSeries") or []
    if len(wts) >= 1 and (a := _area(wts[0])):
        for i, t in enumerate(wts[0]["timeDefines"]):
            d = days.setdefault(_parse_dt(t).date(), {})
            code = _at(a.get("weatherCodes"), i)
            if "code" not in d and code:
                d.update(code=code, text=weather_text_for(code), area=pref_code)
            if "pop" not in d and (v := _int_or_none(_at(a.get("pops"), i))) is not None:
                d["pop"] = v
    if len(wts) >= 2 and (a := _area(wts[1])):
        for t, v in zip(wts[1]["timeDefines"], a.get("tempsMax", [])):
            d = days.setdefault(_parse_dt(t).date(), {})
            if "temp" not in d and (tv := _float_or_none(v)) is not None:
                d["temp"] = tv

    if len(wts) >= 2 and (a := _area(wts[1])):
        for t, v in zip(wts[1]["timeDefines"], a.get("tempsMin", [])):
            if (tv := _float_or_none(v)) is not None:
                days.setdefault(_parse_dt(t).date(), {}).setdefault("min", tv)

    return [
        DayForecast(
            date=day, weather_code=d["code"], weather_text=d["text"], pop=d.get("pop"),
            temp_max=d.get("temp"), temp_min=d.get("min"),
            pop_periods=d.get("periods", {}), source_area=d["area"],
        )
        for day, d in sorted(days.items())
        if "code" in d  # 天気の無い日（夜間の降水確率だけ等）は予報として扱わない
    ]


def forecast_report_time(data: list) -> datetime | None:
    try:
        return _parse_dt(data[0]["reportDatetime"])
    except (IndexError, KeyError, TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# 防災情報XML（Atom フィード・気象警報・注意報）の解析
# ---------------------------------------------------------------------------

# 長いものから順に照合する（暴風雪 を 暴風 より先に、土砂災害 を 土砂 より先に）
_HAZARDS = (
    "暴風雪", "土砂災害", "大雨", "洪水", "暴風", "大雪", "波浪", "高潮", "強風", "風雪",
    "濃霧", "乾燥", "なだれ", "着氷", "着雪", "融雪", "低温", "霜", "氾濫", "雷",
)
_INACTIVE_STATUSES = ("解除", "発表警報・注意報はなし", "なし")


def classify_warning(name: str) -> tuple[str, WarningLevel] | None:
    """発表名から (現象名, 段階) を取り出す。警報・注意報でない名前は None。

    2026-05-29 からの新しい防災気象情報（「レベル4土砂災害危険警報」など）と従来名の両方を、
    部分一致で同じ段階に写す: 特別警報→special、危険警報・警報→warning、注意報→advisory。
    """
    n = unicodedata.normalize("NFKC", name)
    if "特別警報" in n:
        level: WarningLevel = "special"
    elif "警報" in n:
        level = "warning"
    elif "注意報" in n:
        level = "advisory"
    else:
        return None
    kind = next((h for h in _HAZARDS if h in n), None)
    if kind is None:
        kind = re.sub(r"^レベル\d+|(特別警報|危険警報|警報|注意報)$", "", n).strip() or n
    return kind, level


def parse_feed(xml_text: str | bytes) -> list[dict[str, Any]]:
    """Atom フィードの entry を {title, author, url, updated, content} の辞書にする（新しい順）。"""
    root = ET.fromstring(xml_text)
    entries = []
    for e in root.findall(f"{_ATOM}entry"):
        link = e.find(f"{_ATOM}link")
        updated = e.findtext(f"{_ATOM}updated") or ""
        entries.append({
            "title": e.findtext(f"{_ATOM}title") or "",
            "author": (e.findtext(f"{_ATOM}author/{_ATOM}name") or "").strip(),
            "url": link.get("href") if link is not None else "",
            "updated": _parse_dt(updated) if updated else None,
            "content": e.findtext(f"{_ATOM}content") or "",
        })
    entries.sort(key=lambda x: x["updated"] or datetime.min.replace(tzinfo=JST), reverse=True)
    return entries


def pick_warning_entry(entries: list[dict[str, Any]], office: str) -> dict[str, Any] | None:
    """官署の最新の気象警報・注意報を選ぶ。市町村単位の H27（VPWW54）を優先し、無ければ VPWW53。"""
    mine = [e for e in entries if e["author"] == office and "気象警報・注意報" in e["title"]]
    for pred in (lambda e: "VPWW54" in e["url"], lambda e: "VPWW53" in e["url"]):
        hit = next((e for e in mine if pred(e)), None)
        if hit:
            return hit
    return None


def parse_warnings_xml(
    xml_text: str | bytes, municipalities: tuple[str, ...] | list[str] | None = None
) -> list[WarningItem]:
    """気象警報・注意報XMLの「市町村等」の欄から、指定市町村に出ている警報・注意報を取り出す。

    解除・発表なしは含めない。municipalities=None なら全市町村。
    """
    root = ET.fromstring(xml_text)
    issued = root.findtext(f"{_HEAD}Head/{_HEAD}ReportDateTime")
    issued_at = _parse_dt(issued) if issued else None
    targets = set(municipalities) if municipalities is not None else None
    out: list[WarningItem] = []
    for w in root.iter(f"{_MET}Warning"):
        if w.get("type") != "気象警報・注意報（市町村等）":
            continue
        for item in w.findall(f"{_MET}Item"):
            muni = (item.findtext(f"{_MET}Area/{_MET}Name") or "").strip()
            if targets is not None and muni not in targets:
                continue
            for k in item.findall(f"{_MET}Kind"):
                name = (k.findtext(f"{_MET}Name") or "").strip()
                status = (k.findtext(f"{_MET}Status") or "").strip()
                if not name or any(s in status for s in _INACTIVE_STATUSES):
                    continue
                if (c := classify_warning(name)) is None:
                    continue
                out.append(WarningItem(
                    municipality=muni, kind=c[0], level=c[1], name=name, issued_at=issued_at,
                ))
    return out


# ---------------------------------------------------------------------------
# 火山（eqvol_l.xml のフィード本文から読む。平常時は鳥海山の配信が無い）
# ---------------------------------------------------------------------------

_VOLCANO_TITLES = ("噴火警報", "噴火速報", "火山の状況に関する解説情報")


def parse_volcano(entries: list[dict[str, Any]], volcano: str = VOLCANO_NAME) -> VolcanoStatus:
    """フィードから対象火山の最新の噴火警報・解説情報を探し、状況を返す。無ければレベル1。"""
    for e in entries:  # 新しい順
        content = unicodedata.normalize("NFKC", e["content"])
        if not any(t in e["title"] for t in _VOLCANO_TITLES):
            continue
        if not re.search(r"火山名\s*" + re.escape(volcano), content):
            continue
        raw = e["content"].strip()
        headline = raw.splitlines()[0] if raw else None
        m = re.search(r"噴火警戒レベル\s*(\d)", content)
        level = int(m.group(1)) if m else None
        if "警報解除" in content or level == 1 or ("噴火予報" in content and "警報" not in content):
            return VolcanoStatus(level=level or 1, has_warning=False, headline=headline, issued_at=e["updated"])
        if "噴火警報" in content or "火口周辺警報" in content or (level or 0) >= 2:
            if level is None:
                # 数字が無い警報は警報の範囲から下限を当てる（居住地域=4、火口周辺=2）
                level = 4 if "居住地域" in content else 2 if "火口周辺" in content else None
            return VolcanoStatus(level=level, has_warning=True, headline=headline, issued_at=e["updated"])
    return VolcanoStatus(level=1, has_warning=False, headline=None, issued_at=None)


# ---------------------------------------------------------------------------
# TTL キャッシュ（プロセス内）。テストは set_clock / clear_cache で差し替える
# ---------------------------------------------------------------------------

_clock: Callable[[], float] = time.monotonic
_cache: dict[str, tuple[float, Any]] = {}
_locks: dict[str, asyncio.Lock] = {}


def set_clock(fn: Callable[[], float] | None) -> None:
    """キャッシュの時計を差し替える（None で既定の monotonic に戻す）。"""
    global _clock
    _clock = fn or time.monotonic


def clear_cache() -> None:
    _cache.clear()
    _locks.clear()


async def _cached(key: str, ttl: float, loader: Callable[[], Awaitable[tuple[bool, Any]]]) -> Any:
    """loader は (成功したか, 値) を返す。成功は ttl、失敗は TTL_FAILURE だけ覚える。"""
    hit = _cache.get(key)
    if hit and hit[0] > _clock():
        return hit[1]
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        hit = _cache.get(key)  # 待っている間に別のリクエストが埋めたかもしれない
        if hit and hit[0] > _clock():
            return hit[1]
        ok, value = await loader()
        _cache[key] = (_clock() + (ttl if ok else TTL_FAILURE), value)
        return value


# ---------------------------------------------------------------------------
# 取得
# ---------------------------------------------------------------------------


async def _get(client: httpx.AsyncClient, url: str, timeout: float) -> bytes:
    r = await client.get(url, timeout=timeout)
    r.raise_for_status()
    return r.content


def _err(part: str, e: BaseException) -> str:
    return f"{part}: {type(e).__name__}: {e}"[:300]


async def _load_forecasts(
    client: httpx.AsyncClient, timeout: float
) -> tuple[bool, tuple[dict[str, list[DayForecast]], dict[str, datetime], list[str], bool]]:
    forecasts: dict[str, list[DayForecast]] = {}
    issued: dict[str, datetime] = {}
    errors: list[str] = []
    for pref in FORECAST_AREAS:
        try:
            data = json.loads(await _get(client, FORECAST_URL.format(pref=pref), timeout))
            forecasts[pref] = parse_forecast(data, pref)
            if (t := forecast_report_time(data)) is not None:
                issued[pref] = t
        except Exception as e:  # noqa: BLE001 — 取得の失敗は「予報なし」として扱う
            errors.append(_err(f"forecast {pref}", e))
    ok = not errors
    return ok, (forecasts, issued, errors, ok)


async def _load_warnings(
    client: httpx.AsyncClient, timeout: float
) -> tuple[bool, tuple[list[WarningItem], list[str], bool]]:
    try:
        offices = sorted(set(TARGET_MUNICIPALITIES.values()))
        entries = parse_feed(await _get(client, EXTRA_FEED_URL, timeout))
        picked = {o: pick_warning_entry(entries, o) for o in offices}
        if any(v is None for v in picked.values()):
            # 高頻度フィードは直近分だけ。最新の発表が載っていなければ長期フィード（数日分）を見る
            long_entries = parse_feed(await _get(client, EXTRA_LONG_FEED_URL, timeout * 2))
            for o in offices:
                picked[o] = picked[o] or pick_warning_entry(long_entries, o)
        items: list[WarningItem] = []
        errors: list[str] = []
        for office, entry in picked.items():
            if entry is None:
                errors.append(f"warnings: {office} の気象警報・注意報がフィードに無い")
                continue
            munis = [m for m, o in TARGET_MUNICIPALITIES.items() if o == office]
            items += parse_warnings_xml(await _get(client, entry["url"], timeout), munis)
        ok = not errors
        return ok, (items, errors, ok)
    except Exception as e:  # noqa: BLE001
        return False, ([], [_err("warnings", e)], False)


async def _load_volcano(
    client: httpx.AsyncClient, timeout: float
) -> tuple[bool, tuple[VolcanoStatus, list[str], bool]]:
    try:
        entries = parse_feed(await _get(client, EQVOL_FEED_URL, timeout))
        return True, (parse_volcano(entries), [], True)
    except Exception as e:  # noqa: BLE001
        return False, (VolcanoStatus(level=None, has_warning=False), [_err("volcano", e)], False)


async def _guard(coro: Awaitable[Any], limit: float, fallback: Any, part: str) -> tuple[Any, list[str]]:
    """部分ごとの上限時間。超えても例外は外に出さない。"""
    try:
        return await asyncio.wait_for(coro, limit), []
    except Exception as e:  # noqa: BLE001
        return fallback, [_err(part, e)]


async def fetch_weather_context(
    client: httpx.AsyncClient | None = None, settings: Settings | None = None
) -> WeatherContext:
    """予報・警報・火山をまとめて取得する（各部分はキャッシュつき・独立に失敗する）。例外は投げない。"""
    s = settings or get_settings()
    now = datetime.now(JST)
    if not s.jma_enabled:
        return WeatherContext(
            fetched_at=now, errors=["jma disabled"], volcano=VolcanoStatus(level=None)
        )
    own_client = client is None
    client = client or httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}, follow_redirects=True)
    t = s.jma_timeout_s
    try:
        (fc, fc_err), (wn, wn_err), (vo, vo_err) = await asyncio.gather(
            _guard(_cached("forecast", TTL_FORECAST, lambda: _load_forecasts(client, t)),
                   t * 3, ({}, {}, [], False), "forecast"),
            _guard(_cached("warnings", TTL_WARNINGS, lambda: _load_warnings(client, t)),
                   t * 4, ([], [], False), "warnings"),
            _guard(_cached("volcano", TTL_VOLCANO, lambda: _load_volcano(client, t)),
                   t * 2, (VolcanoStatus(level=None), [], False), "volcano"),
        )
    finally:
        if own_client:
            await client.aclose()
    forecasts, issued, f_errs, f_ok = fc
    warnings, w_errs, w_ok = wn
    volcano, v_errs, v_ok = vo
    return WeatherContext(
        forecasts=forecasts, forecast_issued=issued, warnings=warnings, volcano=volcano,
        fetched_at=now, errors=[*f_errs, *fc_err, *w_errs, *wn_err, *v_errs, *vo_err],
        forecast_ok=f_ok and not fc_err, warnings_ok=w_ok and not wn_err, volcano_ok=v_ok and not vo_err,
    )


# ---------------------------------------------------------------------------
# 参照（計画エンジンが使う）
# ---------------------------------------------------------------------------


def forecast_for(ctx: WeatherContext, pref_code: str, day: Date) -> DayForecast | None:
    """県・日付の予報。8日以上先や取得失敗なら None（21編 §5.3「予報はまだ出ていません」）。"""
    return next((f for f in ctx.forecasts.get(pref_code, []) if f.date == day), None)


# 曇り（2xx）の日を雨の予報とみなす降水確率（%）。気象庁の降水確率は「所定の時間内に1mm以上の降水のある
# 確率（予報区内の地点確率の平均）」（予報用語「予報の基礎資料に関する用語」）。50%は「降る方が降らないより
# 確からしい」境目。3日予報の6時間ごとの最大を日の値にしている（parse_forecast）。取得した予報（秋田・山形、
# 2026-10-11 17時・10-12 11時の発表、32日分）では、曇り（200）は40%、曇り一時雨（202）は50%、曇り時々雨
# （203）は70〜80%で、50%は天気の文に雨のある曇りの日とない曇りの日をちょうど分けた（docs/21 §19）
RAIN_POP_CLOUDY = 50


def is_rainy(day: DayForecast | None) -> bool:
    """雨の予報か: 天気コードが雨・雪（3xx・4xx）、または曇り（2xx）で降水確率 RAIN_POP_CLOUDY% 以上。"""
    if day is None or not day.weather_code:
        return False
    head = day.weather_code[0]
    if head in ("3", "4"):
        return True
    return head == "2" and day.pop is not None and day.pop >= RAIN_POP_CLOUDY


def warnings_for(ctx: WeatherContext, municipality: str) -> list[WarningItem]:
    return [w for w in ctx.warnings if w.municipality == municipality]
