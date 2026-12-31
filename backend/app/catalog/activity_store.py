"""計画エンジンが使うデータ（chokai_knowledge/data/）の読み込みと起動時の検査。

読むもの: activities_seed・site_geo・interest_tags・gate_rules・access_services・check_links・
notices・facilities・route_origins（いずれも .json）

検査（違反は DataIntegrityError で起動させない。警告文の省略を許さないため）:
  - 体験が参照する規則 ID・場所がすべてあり、定型文（what・do）・座標・地域・標高帯・市町村を持つ
  - 規則・交通が参照する確認先・場所が存在する／全体験に関心タグがある
  - 規則の英訳（text_en）: what・do が空でない、why は原文に理由がある規則だけ。
    原文の数（14時・2,236m・11〜12月…）が英訳に認めた書き方で全部ある。text_en の無い規則は検査しない
  - 出発点の候補: 名前が空でない・site_id が site_geo.json にある・点が東北の範囲に入る

鮮度（data_freshness。起動時に警告し、/health の data に載せる）:
  - valid_until が今日より前（expired）か、今日から60日以内（expiring_soon）
  - 年の日付つきの期間しか持たない体験は、最後の期間の終わりで同じく判定する

依存規則: LLM・上位層を知らない。参照するのは core（settings・errors）と schemas.plan のみ。
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.core.errors import ChokaiError
from app.core.settings import Settings, get_settings
from app.schemas.plan import VALUE_IDS, ValueId

logger = logging.getLogger(__name__)

# 区分の文字列 → 段の数（D1_under1h → 1 など）
_BAND = {"D1": 1, "D2": 2, "D3": 3, "D4": 4, "D5": 5, "D6": 6}
PREF_KEY = {"秋田県": "akita", "山形県": "yamagata"}
PREF_CODE = {"秋田県": "050000", "山形県": "060000"}
JST = ZoneInfo("Asia/Tokyo")
EXPIRY_WARN_DAYS = 60  # これより先に切れるものは「間もなく切れる」として知らせる
TOHOKU_LAT = (37.5, 41.5)  # 出発点の候補の座標の範囲（取り違え・経緯度の入れ替えを起動時に止める）
TOHOKU_LON = (138.5, 142.5)
ORIGIN_KINDS = ("michinoeki", "facility", "office", "trailhead", "station")


class DataIntegrityError(ChokaiError, RuntimeError):
    """データの欠け（定型文・座標）。計画の失敗として扱い、起動しない"""


@dataclass(frozen=True)
class Site:
    id: str
    name: str
    lat: float
    lon: float
    area: str
    zone: str  # summit|mountain|foothill|coast|island|town
    municipality: str
    prefecture: str
    name_en: str = ""

    def display_name(self, lang: str = "ja") -> str:
        return (self.name_en or self.name) if lang == "en" else self.name


@dataclass(frozen=True)
class RouteOrigin:
    """ルート検索の出発点の候補。点は site_geo.json から引くか、出典つきで直接持つ"""

    id: str
    label: str
    kind: str  # michinoeki|facility
    lat: float
    lon: float
    name_en: str = ""
    aliases: tuple[str, ...] = ()

    def display_name(self, lang: str = "ja") -> str:
        return (self.name_en or self.label) if lang == "en" else self.label


@dataclass(frozen=True)
class Rule:
    id: str
    family: str
    stage: int
    action: str
    level: str  # stop|caution|check
    evaluator: str | None
    params: dict[str, Any]
    months: tuple[int, ...] | None
    what: str
    do: str
    why: str
    check_link_id: str | None
    text_en: dict[str, str] | None = None  # 英訳 {what, do, why}（無ければ日本語のまま出す）


@dataclass(frozen=True)
class Activity:
    """1件の体験。計画に使う項目を正規化したもの（元のレコードは raw）。"""

    id: str
    title: str
    category: str
    band: int  # 1〜6（D1〜D6）
    dmin: int | None
    dmax: int | None
    difficulty: int  # 1〜5（L1〜L5）
    fitness: int  # 1〜5（F1〜F5）
    weather: int  # 0〜4（W0〜W4）
    indoor_outdoor: str
    status: str
    confidence: str
    self_guided: bool
    site_ids: tuple[str, ...]
    rule_ids: tuple[str, ...]
    access_modes: tuple[str, ...]
    season_tags: tuple[str, ...]
    narrative_ids: tuple[str, ...]
    primary_tag: str
    secondary_tag: str | None
    climbing_notification: bool
    valid_until: str | None
    raw: dict[str, Any] = field(repr=False, compare=False, hash=False)

    title_en: str = ""

    def name(self, lang: str = "ja") -> str:
        return (self.title_en or self.title) if lang == "en" else self.title

    @property
    def first_site(self) -> str:
        return self.site_ids[0]


@dataclass(frozen=True)
class LunchSpot:
    id: str
    name: dict[str, str]
    kind: str
    site_id: str
    activity_ids: list[str]
    experience: dict[str, str]
    food: dict[str, str]
    food_status: str
    hours: list[dict] | None
    closed_rule: dict | None
    hours_status: str
    open_windows: list[dict] | None
    value_tags: dict[str, int]
    sources: list[dict]
    named_only: bool = False  # 名指しされたときだけ選ぶ（申込が要る体験など）


@dataclass(frozen=True)
class PlanningData:
    activities: dict[str, Activity]
    sites: dict[str, Site]
    areas: dict[str, str]  # id → 表示名（site_geo.json の順）
    tag_labels: dict[str, str]
    rules: dict[str, Rule]
    links: dict[str, dict[str, Any]]
    services: list[dict[str, Any]]
    notices: list[dict[str, Any]]
    facilities: list[dict[str, Any]]
    skipped: tuple[str, ...]  # 場所の無い体験（計画に使えない）
    origins: tuple[RouteOrigin, ...] = ()  # ルート検索の出発点の候補（先頭が既定＝実験会場）

    value_tags: dict[str, dict[ValueId, int]] = field(default_factory=dict)
    value_why: dict[str, dict[ValueId, str]] = field(default_factory=dict)
    experience_lines: dict[str, dict[str, str]] = field(default_factory=dict)
    value_labels: dict[ValueId, dict[str, str]] = field(default_factory=dict)
    narratives: dict[str, dict[str, Any]] = field(default_factory=dict)

    travel: dict[tuple[str, str], int] = field(default_factory=dict)
    lunch_spots: dict[str, LunchSpot] = field(default_factory=dict)
    seasonal_foods: list[dict] = field(default_factory=list)

    def site_of(self, act: Activity) -> Site:
        return self.sites[act.first_site]


def _optional_read(path: Path) -> dict:
    if not path.exists():
        logger.warning("Optional planning data missing: %s", path)
        return {}
    return _read(path)


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _level_int(s: str | None, prefix: str, default: int) -> int:
    if not s or not s.startswith(prefix):
        return default
    try:
        return int(s[len(prefix)])
    except (IndexError, ValueError):
        return default


# 規則の英訳の検査（chokai_knowledge/tools/validate_data.py もこれを使う）
# 原文の数を1つずつ取り出し、英訳（what・do・why の連結）に認めた書き方で現れるかを見る。
# 書き方の対応（単位）: 時 ↔ 14:00／2 pm、HH:MM ↔ そのまま／5 pm・8 am、月 ↔ 月の名前（October・Oct）、
# 万 ↔ 1,000,000／1 million、割 ↔ 80%、円 ↔ ¥／yen、m・km・mm・m/s・℃・％ は数のすぐ後に単位、
# 1人・1名 ↔ alone／solo、1日 ↔ per day／daily。英語の数詞 one〜twelve は数字とみなす。
# 漢数字（一〜十）は単位が続くときだけ数とみなす（十分＝sufficient などを数にしない。分は単位に入れない）

_KANJI_NUM = {k: i for i, k in enumerate("一二三四五六七八九十", start=1)}
_JA_NUM = re.compile(
    r"(?<![一二三四五六七八九十])(?P<k>[一二三四五六七八九十])(?=人|名|時|円|か月|ヶ月|月|日|回|件|週間|年|歳|合目|航海|便)"
    r"|(?P<d>\d[\d,.:]*)"
)
# 数の後ろ（〜11・2 のような範囲・並列を飛ばして）に来る単位
_JA_UNIT = re.compile(
    r"(?P<chain>(?:[〜～・、]\d[\d,.:]*)*)"
    r"(?P<u>万|割|時間|時|分|か月|ヶ月|月|m/s|mm|km|m(?![a-zA-Z])|℃|％|%|円|人|名|日)?"
)
# 時のすぐ後の分（「4時25分」「9時半」）。この分は時刻の一部として時の書き方（4:25）で見る
_JA_HOUR_MIN = re.compile(r"(?P<m>\d{1,2})分|(?P<half>半)")
_AM = r"\s*(?:am|a\.m\.)"
_PM = r"\s*(?:pm|p\.m\.)"
_EN_WORDS = {
    w: str(i) for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), start=1)
}
_MONTHS_EN = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
_SUFFIX = {  # 数のすぐ後ろに要る英語の単位
    "m/s": r"\s*(?:m/s|meters? per second)",
    "mm": r"\s*(?:mm|millimet(?:er|re)s?)\b",
    "km": r"\s*(?:km|kilomet(?:er|re)s?)\b",
    "m": r"\s*(?:m|met(?:er|re)s?)\b",
    "℃": r"\s*(?:°c|℃|degrees)",
    "％": r"\s*(?:%|percent)",
    "%": r"\s*(?:%|percent)",
    "分": r"\s*-?\s*(?:min|minutes?)\b",
}


def _num_re(n: str) -> str:
    return rf"(?<![\d.]){re.escape(n)}(?!\d|\.\d)"


def _en_norm(en: str) -> str:
    t = en.replace("\u00a0", " ").replace("–", "-").replace("—", "-").lower()
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    return re.sub(r"\b(" + "|".join(_EN_WORDS) + r")\b", lambda m: _EN_WORDS[m.group(1)], t)


def _hour_forms(n: int, minute: int | None) -> list[str]:
    """「N時（M分）」の英訳の書き方（24時制 N:00 か、12時制の am・pm。am・pm を取り違えない）。

    N<12 は "N am"・"N a.m."・"N:00"（pm を後ろに付けない）。N≥12 は "(N−12) pm"・"N:00"。
    12時は "12 pm"・"noon"、0時・24時は "0:00"・"24:00"・"12 am"・"midnight"。分は ":MM" で（時だけなら ":00" のみ）。
    """
    mm = f"{minute:02d}" if minute is not None else "00"
    lb = r"(?<![\d.:])"
    h24 = [rf"{lb}{n}:{mm}(?!\d)"] + ([rf"{lb}0?{n}:{mm}(?!\d)"] if n < 10 else [])
    if n in (0, 24):
        return (
            h24
            + [rf"{lb}{'0' if n == 0 else '24'}:{mm}(?!\d)", rf"{lb}12(?::{mm})?{_AM}"]
            + ([r"\bmidnight\b"] if minute is None else [])
        )
    if n < 12:
        # 24時制の "9:00" は後ろに pm が付かないこと（"9:00 pm" を9時と認めない）
        return [f"{f}(?!{_PM})" for f in h24] + [rf"{lb}{n}" + (rf":{mm}" if minute else r"(?::00)?") + _AM]
    h12 = n - 12 if n > 12 else 12
    return (
        h24
        + [rf"{lb}{h12}" + (rf":{mm}" if minute else r"(?::00)?") + _PM]
        + ([r"\bnoon\b"] if n == 12 and minute is None else [])
    )


def _ja_forms(num: str, unit: str | None, direct: bool, minute: int | None = None) -> list[str]:
    """原文の数1つが英訳で取り得る書き方（正規化した英文に当てる正規表現）。"""
    if ":" in num:  # 17:00 のような時刻
        h, mm = num.split(":", 1)
        forms = [_num_re(num)]
        hh = int(h)
        if hh > 12:
            forms.append(rf"(?<![\d.]){hh - 12}" + (rf":{mm}" if mm != "00" else r"(?::00)?") + r"\s*(?:pm|p\.m\.)")
        elif mm == "00":
            forms.append(rf"(?<![\d.]){hh}(?::00)?\s*(?:am|a\.m\.)")
        return forms
    plain = num.replace(",", "")
    if unit == "時":
        return _hour_forms(int(float(plain)), minute)
    if unit == "万":
        v = int(float(plain) * 10000)
        forms = [_num_re(str(v))]
        if v >= 1_000_000:
            forms.append(_num_re(f"{v / 1_000_000:g}") + r"\s*million")
        return forms
    if unit == "割":
        return [_num_re(str(int(float(plain) * 10))) + r"\s*(?:%|percent)", _num_re(plain) + r"\s*(?:in|out of)\s*10\b"]
    forms = [_num_re(plain) + (_SUFFIX.get(unit, "") if direct and unit else "")]
    if unit == "円" and direct:
        forms = [_num_re(plain) + r"\s*yen\b", r"¥\s*" + _num_re(plain)]
    if plain == "1" and unit in ("人", "名"):
        forms.append(r"\b(?:alone|solo|by yourself|on your own)\b")
    if plain == "1" and unit == "日":
        forms.append(r"\b(?:per day|a day|daily|each day)\b")
    return forms


def en_number_gaps(text: dict[str, Any], text_en: dict[str, Any]) -> list[str]:
    """原文 text（what・do・why）の数のうち、英訳 text_en の連結に認めた書き方で現れないものを返す。"""
    en_raw = " ".join(str(text_en.get(k) or "") for k in ("what", "do", "why"))
    en = _en_norm(en_raw)
    missing: list[str] = []
    for k in ("what", "do", "why"):
        ja = str(text.get(k) or "")
        skip_until = -1  # 「4時25分」の25分は時刻の一部（時の書き方で見た）
        for m in _JA_NUM.finditer(ja):
            if m.start() < skip_until:
                continue
            num = str(_KANJI_NUM[m.group("k")]) if m.group("k") else m.group("d").rstrip(",.:")
            um = _JA_UNIT.match(ja, m.end())
            unit = um.group("u") if um else None
            direct = bool(um) and not um.group("chain")
            if unit in ("か月", "ヶ月", "時間"):
                unit = None  # 「1か月半」「11〜12時間」は期間（数そのもの）
            minute = None
            if unit == "時" and direct and ":" not in num:
                hm = _JA_HOUR_MIN.match(ja, um.end())
                if hm:
                    minute = 30 if hm.group("half") else int(hm.group("m"))
                    skip_until = hm.end()
                if ja[max(0, m.start() - 2) : m.start()] == "午後" and int(float(num)) < 12:
                    num = str(int(float(num)) + 12)  # 午後2時 → 14時（"2 pm"）
            elif unit == "時" and not direct:
                unit = None  # 「11〜12時」の11は範囲の頭（数そのもの。後ろの12時で時刻を見る）
            if unit == "月":
                n = int(float(num))
                ok = 1 <= n <= 12 and re.search(
                    rf"\b(?:{_MONTHS_EN[n - 1]}|{_MONTHS_EN[n - 1][:3]}{'|Sept' if n == 9 else ''})\b", en_raw
                )
            else:
                ok = any(re.search(f, en) for f in _ja_forms(num, unit, direct, minute))
            if not ok:
                tok = ja[m.start() : um.end()] if um and um.group("u") else num
                missing.append(tok)
    return missing


def text_en_errors(r: dict[str, Any]) -> list[str]:
    """1件の規則（gate_rules.json の生のレコード）の英訳の検査。text_en が無ければ検査しない。"""
    en = r.get("text_en")
    if en is None:
        return []
    rid = r.get("id", "?")
    if not isinstance(en, dict) or set(en) != {"what", "do", "why"} or not all(isinstance(v, str) for v in en.values()):
        return [f"gate_rules {rid}: text_en は what・do・why の文字列にする"]
    t = r.get("text") or {}
    errs = [f"gate_rules {rid}: text_en.{k} が空" for k in ("what", "do") if not en[k].strip()]
    if bool(en["why"].strip()) != bool(str(t.get("why") or "").strip()):
        errs.append(f"gate_rules {rid}: text_en.why は原文に理由があるときだけ書く（原文と空・非空を合わせる）")
    errs += [f"gate_rules {rid}: text_en に原文の数「{tok}」が無い" for tok in en_number_gaps(t, en)]
    return errs


def interest_tag_errors(tags: dict[str, Any]) -> list[str]:
    """関心タグの表示名の検査: label_ja と label_en（画面のチップ）が非空。"""
    return [
        f"interest_tags {tag.get('id')}: {k} が空"
        for tag in tags.get("tags", [])
        for k in ("label_ja", "label_en")
        if not (isinstance(tag.get(k), str) and tag[k].strip())
    ]


def _check_links_errors(links_raw: list[dict[str, Any]], errors: list[str]) -> None:
    """確認先リンクの url と label_en を検査し、違反を errors に足す。"""
    for l in links_raw:
        if not str(l.get("url", "")).startswith(("http://", "https://")):
            errors.append(f"check_links {l['id']}: url が無い")
        if "label_en" in l and not (isinstance(l["label_en"], str) and l["label_en"].strip()):
            errors.append(f"check_links {l['id']}: label_en が空")


def _load_sites(geo: dict[str, Any], errors: list[str]) -> dict[str, Site]:
    """場所の座標・地域を検査して読む。欠けた場所は外して errors に足す。"""
    sites: dict[str, Site] = {}
    for s in geo["sites"]:
        p = s.get("point") or {}
        missing = [k for k in ("area", "zone", "municipality", "prefecture") if not s.get(k)]
        if p.get("lat") is None or p.get("lon") is None:
            missing.append("point")
        if missing:
            errors.append(f"site_geo {s['id']}: {', '.join(missing)} が無い")
            continue
        sites[s["id"]] = Site(
            id=s["id"],
            name=s.get("name_ja") or s["id"],
            lat=float(p["lat"]),
            lon=float(p["lon"]),
            area=s["area"],
            zone=s["zone"],
            municipality=s["municipality"],
            prefecture=s["prefecture"],
            name_en=s.get("name_en", ""),
        )
    return sites


def _load_rules(rules_raw: list[dict[str, Any]], links: dict[str, Any], errors: list[str]) -> dict[str, Rule]:
    """ゲート規則を読み、英文と確認先を検査して errors に足す。"""
    rules: dict[str, Rule] = {}
    for r in rules_raw:
        t = r.get("text") or {}
        rules[r["id"]] = Rule(
            id=r["id"],
            family=r.get("family", ""),
            stage=int(r["stage"]),
            action=r["action"],
            level=r["level"],
            evaluator=r.get("evaluator"),
            params=r.get("params") or {},
            months=tuple(r["months"]) if r.get("months") else None,
            what=(t.get("what") or "").strip(),
            do=(t.get("do") or "").strip(),
            why=(t.get("why") or "").strip(),
            check_link_id=r.get("check_link_id"),
            text_en={k: str(v).strip() for k, v in r["text_en"].items()}
            if isinstance(r.get("text_en"), dict)
            else None,
        )
        errors.extend(text_en_errors(r))
        if r.get("check_link_id") and r["check_link_id"] not in links:
            errors.append(f"gate_rules {r['id']}: 確認先 {r['check_link_id']} が check_links に無い")
        for lid in ((r.get("params") or {}).get("check_link_ids_by_pref") or {}).values():
            if lid not in links:
                errors.append(f"gate_rules {r['id']}: 確認先 {lid} が check_links に無い")
    return rules


def _load_activities(
    acts_raw: list[dict[str, Any]],
    rules: dict[str, Rule],
    sites: dict[str, Site],
    tag_of: dict[str, Any],
    tag_labels: dict[str, str],
    errors: list[str],
) -> tuple[dict[str, Activity], list[str]]:
    """体験を検査して読む。場所の無い体験は外し、その id と一緒に返す。"""
    activities: dict[str, Activity] = {}
    skipped: list[str] = []
    for a in acts_raw:
        en = (a.get("name") or {}).get("en")
        if (
            not isinstance(en, str)
            or not en.strip()
            or re.search(r"[぀-ヿㇰ-ㇿ㐀-鿿豈-﫿ｦ-ﾟ\U00020000-\U000323af々〆〇]", en)
        ):
            errors.append(f"{a['id']}: name.en が空、または日本語を含む")
        for rid in a.get("gating_rule_ids", []):
            rule = rules.get(rid)
            if rule is None:
                errors.append(f"{a['id']}: 規則 {rid} が gate_rules.json に無い")
            elif not (rule.what and rule.do):
                errors.append(f"{a['id']}: 規則 {rid} に定型文（what・do）が無い")
        for sid in a.get("site_ids", []):
            if sid not in sites:
                errors.append(f"{a['id']}: 場所 {sid} が site_geo.json に無い（座標の欠け）")
        t = tag_of.get(a["id"])
        if not t or t.get("primary") not in tag_labels:
            errors.append(f"{a['id']}: 関心タグが無い")
            continue
        if not a.get("site_ids"):
            # 場所の無い体験は計画に使えない（代表点・地域が決まらない）。黙って外して記録だけ残す
            skipped.append(a["id"])
            logger.info("場所の無い体験を計画の候補から外す: %s", a["id"])
            continue
        activities[a["id"]] = Activity(
            id=a["id"],
            title=a["name"]["ja"],
            title_en=a["name"].get("en", ""),
            category=a["category"],
            band=_BAND.get((a.get("duration_band") or "D2")[:2], 2),
            dmin=a.get("duration_minutes_min"),
            dmax=a.get("duration_minutes_max"),
            difficulty=_level_int(a.get("difficulty"), "L", 5),
            fitness=_level_int(a.get("fitness"), "F", 5),
            weather=_level_int(a.get("weather_dependency"), "W", 4),
            indoor_outdoor=a.get("indoor_outdoor", "outdoor"),
            status=a.get("status", "active"),
            confidence=a.get("confidence", "unverified"),
            self_guided=bool(a.get("self_guided")),
            site_ids=tuple(a["site_ids"]),
            rule_ids=tuple(a.get("gating_rule_ids", [])),
            access_modes=tuple(a.get("access_modes", [])),
            season_tags=tuple(a.get("season_tags", [])),
            narrative_ids=tuple(a.get("narrative_ids", [])),
            primary_tag=t["primary"],
            secondary_tag=t.get("secondary") if t.get("secondary") in tag_labels else None,
            climbing_notification=bool(a.get("climbing_notification_required")),
            valid_until=a.get("valid_until"),
            raw=a,
        )
    return activities, skipped


def _check_service_sites(services: list[dict[str, Any]], sites: dict[str, Site], errors: list[str]) -> None:
    """交通手段が指す場所が site_geo にあるかを検査し、違反を errors に足す。"""
    for svc in services:
        for sid in svc.get("serves_site_ids") or []:
            if sid not in sites:
                errors.append(f"access_services {svc['id']}: 場所 {sid} が site_geo.json に無い")
        for w in svc.get("walk_access") or []:
            if w.get("site_id") not in sites:
                errors.append(f"access_services {svc['id']}: 徒歩の場所 {w.get('site_id')} が無い")


def _load_travel(data_dir: Path, travel_ids: set[str], errors: list[str]) -> dict[tuple[str, str], int]:
    """移動時間の表を検査して読む（往復の両方向を入れる）。"""
    travel = {}
    for a, row in _optional_read(data_dir / "travel_times.json").get("pairs", {}).items():
        for b, value in row.items():
            if (
                a not in travel_ids
                or b not in travel_ids
                or not isinstance(value, list)
                or not value
                or type(value[0]) not in (int, float)
                or value[0] < 0
            ):
                errors.append(f"travel_times: invalid pair {a}, {b}")
                continue
            travel[a, b] = travel[b, a] = math.ceil(value[0])
    return travel


def _check_lunch_spot(
    spot: LunchSpot, lunch_spots: dict[str, LunchSpot], sites: dict[str, Site], activity_ids: set[str]
) -> None:
    """昼食先 1 件の中身を検査する。不正なら ValueError・KeyError・TypeError を投げる。"""
    if spot.id in lunch_spots or spot.site_id not in sites or any(a not in activity_ids for a in spot.activity_ids):
        raise ValueError("duplicate id or unknown site/activity")
    if spot.kind not in {
        "michinoeki",
        "visitor_center",
        "farm",
        "lodge",
        "onsen",
        "food_experience",
        "restaurant",
    }:
        raise ValueError("invalid kind")
    if spot.food_status not in {"confirmed", "check"} or spot.hours_status not in {
        "confirmed",
        "check",
        "unconfirmed",
    }:
        raise ValueError("invalid status")
    if any(
        not isinstance(x, dict) or not all(isinstance(x.get(l), str) and x[l] for l in ("ja", "en"))
        for x in (spot.name, spot.food, spot.experience)
    ):
        raise ValueError("missing bilingual text")
    if spot.hours is not None:
        if not isinstance(spot.hours, list):
            raise ValueError("hours must be rows or null")
        for hours in spot.hours:
            opening, closing = dt.time.fromisoformat(hours["open"]), dt.time.fromisoformat(hours["close"])
            if opening >= closing or any(type(m) is not int or not 1 <= m <= 12 for m in hours.get("months") or []):
                raise ValueError("invalid hours")
    if spot.closed_rule is not None and not isinstance(spot.closed_rule, dict):
        raise ValueError("closed_rule must be an object or null")
    if spot.open_windows is not None:
        if not isinstance(spot.open_windows, list):
            raise ValueError("open_windows must be rows or null")
        for window in spot.open_windows:
            for edge in ("start", "end"):
                value = window[edge]
                dt.date.fromisoformat(value if len(value) == 10 else "2000-" + value)
    if not isinstance(spot.value_tags, dict) or any(
        k not in VALUE_IDS or type(v) is not int or not 0 <= v <= 2 for k, v in spot.value_tags.items()
    ):
        raise ValueError("invalid value tags")
    if not isinstance(spot.sources, list) or any(not isinstance(r, dict) or not r.get("id") for r in spot.sources):
        raise ValueError("invalid sources")


def _load_lunch_spots(
    data_dir: Path, sites: dict[str, Site], activity_ids: set[str], errors: list[str]
) -> dict[str, LunchSpot]:
    """昼食先を検査して読む。不正な行は外して errors に足す。"""
    lunch_spots = {}
    for row in _optional_read(data_dir / "lunch_spots.json").get("spots", []):
        try:
            spot = LunchSpot(**{k: row[k] for k in LunchSpot.__dataclass_fields__ if k in row or k != "named_only"})
            _check_lunch_spot(spot, lunch_spots, sites, activity_ids)
            lunch_spots[spot.id] = spot
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"lunch_spots {row.get('id')}: {exc}")
    return lunch_spots


def _load_experience_values(
    experience: dict[str, Any], acts_raw: list[dict[str, Any]], activity_ids: set[str], errors: list[str]
) -> tuple[dict[str, dict[ValueId, int]], dict[str, dict[ValueId, str]], dict[str, dict[str, str]]]:
    """体験価値タグ・理由・文を読み、値の範囲を検査して errors に足す。"""
    # 体験の並びのまま（activity_ids は set なので、それで作ると value_tags の並びが PYTHONHASHSEED で変わる）
    value_tags = {a["id"]: dict.fromkeys(VALUE_IDS, 0) for a in acts_raw} if experience else {}
    value_why, experience_lines = {}, {}
    for aid, row in experience.get("activities", {}).items():
        if aid not in activity_ids:
            errors.append(f"experience_tags: unknown activity {aid}")
        vals = row.get("values", {})
        if any(d not in VALUE_IDS or type(v) is not int or v not in (0, 1, 2) for d, v in vals.items()):
            errors.append(f"experience_tags {aid}: values must be known dimensions with integers 0..2")
        value_tags[aid] = {**dict.fromkeys(VALUE_IDS, 0), **vals}
        value_why[aid] = row.get("why", {})
        experience_lines[aid] = row.get("lines", {})
    return value_tags, value_why, experience_lines


def load_planning_data(data_dir: Path) -> PlanningData:
    """全ファイルを読み、検査してから返す。検査に落ちたら DataIntegrityError。"""
    acts_raw = _read(data_dir / "activities_seed.json")["activities"]
    geo = _read(data_dir / "site_geo.json")
    tags = _read(data_dir / "interest_tags.json")
    rules_raw = _read(data_dir / "gate_rules.json")["rules"]
    links_raw = _read(data_dir / "check_links.json")["links"]
    services = _read(data_dir / "access_services.json")["services"]
    notices = _read(data_dir / "notices.json").get("notices", [])
    facilities = _read(data_dir / "facilities.json").get("facilities", [])

    errors: list[str] = []
    links = {l["id"]: l for l in links_raw}
    _check_links_errors(links_raw, errors)

    sites = _load_sites(geo, errors)
    areas = {a["id"]: a["name_ja"] for a in geo["areas"]}
    for s in sites.values():
        if s.area not in areas:
            errors.append(f"site_geo {s.id}: 地域 {s.area} が areas に無い")

    rules = _load_rules(rules_raw, links, errors)

    errors.extend(interest_tag_errors(tags))
    tag_labels = {t["id"]: t["label_ja"] for t in tags["tags"]}
    tag_of = tags["activities"]

    activities, skipped = _load_activities(acts_raw, rules, sites, tag_of, tag_labels, errors)
    for alt_src in activities.values():
        for alt in alt_src.raw.get("alternatives", []):
            if alt.get("activity_id") not in {x["id"] for x in acts_raw}:
                errors.append(f"{alt_src.id}: 代わりの体験 {alt.get('activity_id')} が無い")

    _check_service_sites(services, sites, errors)

    experience = _optional_read(data_dir / "experience_tags.json")
    narratives = _optional_read(data_dir / "narratives.json").get("narratives", {})
    activity_ids = {a["id"] for a in acts_raw}
    value_tags, value_why, experience_lines = _load_experience_values(experience, acts_raw, activity_ids, errors)
    for nid, row in narratives.items():
        for aid in row.get("phrases", {}):
            if aid not in activity_ids:
                errors.append(f"narratives {nid}: unknown activity {aid}")

    origins = _load_origins(_read(data_dir / "route_origins.json").get("origins", []), sites, errors)
    travel_ids = set(sites) | {o.id for o in origins}
    travel = _load_travel(data_dir, travel_ids, errors)
    lunch_spots = _load_lunch_spots(data_dir, sites, activity_ids, errors)

    if errors:
        raise DataIntegrityError("計画データの検査に失敗しました:\n  " + "\n  ".join(errors))
    return PlanningData(
        activities=activities,
        sites=sites,
        areas=areas,
        tag_labels=tag_labels,
        rules=rules,
        links=links,
        services=services,
        notices=notices,
        facilities=facilities,
        skipped=tuple(skipped),
        travel=travel,
        lunch_spots=lunch_spots,
        seasonal_foods=_optional_read(data_dir / "seasonal_foods.json").get("foods", []),
        origins=tuple(origins),
        value_tags=value_tags,
        value_why=value_why,
        experience_lines=experience_lines,
        value_labels=experience.get("dimensions", {}),
        narratives=narratives,
    )


def _load_origins(raw: list[dict[str, Any]], sites: dict[str, Site], errors: list[str]) -> list[RouteOrigin]:
    """出発点の候補を検査して読む。違反は errors に足す（起動させない）。"""
    out: list[RouteOrigin] = []
    seen: set[str] = set()
    for o in raw:
        oid = str(o.get("id") or "?")
        label = str(o.get("label") or "").strip()
        if oid in seen:
            errors.append(f"route_origins {oid}: id が重複")
        seen.add(oid)
        if not label:
            errors.append(f"route_origins {oid}: label が空")
        if o.get("kind") not in ORIGIN_KINDS:
            errors.append(f"route_origins {oid}: kind {o.get('kind')} は {'|'.join(ORIGIN_KINDS)} のどれでもない")
        aliases = o.get("aliases", [])
        if not isinstance(aliases, list) or any(not isinstance(x, str) for x in aliases):
            errors.append(f"route_origins {oid}: aliases は文字列の配列にしてください")
            continue
        if o.get("site_id"):
            site = sites.get(o["site_id"])
            if site is None:
                errors.append(f"route_origins {oid}: site_id {o['site_id']} が site_geo.json に無い")
                continue
            lat, lon = site.lat, site.lon
        else:
            p = o.get("point") or {}
            if p.get("lat") is None or p.get("lon") is None:
                errors.append(f"route_origins {oid}: site_id も point も無い")
                continue
            if not o.get("sources"):
                errors.append(f"route_origins {oid}: point の出典（sources）が無い")
            lat, lon = float(p["lat"]), float(p["lon"])
        if not (TOHOKU_LAT[0] <= lat <= TOHOKU_LAT[1] and TOHOKU_LON[0] <= lon <= TOHOKU_LON[1]):
            errors.append(f"route_origins {oid}: 点 ({lat}, {lon}) が東北の範囲の外")
            continue
        if label:
            out.append(
                RouteOrigin(
                    id=oid,
                    label=label,
                    name_en=o.get("name_en", ""),
                    kind=str(o.get("kind")),
                    lat=lat,
                    lon=lon,
                    aliases=tuple(aliases),
                )
            )
    return out


@lru_cache(maxsize=4)
def _cached(data_dir: str) -> PlanningData:
    return load_planning_data(Path(data_dir))


def get_planning_data(settings: Settings | None = None) -> PlanningData:
    """読み込み・検査は1プロセス1回（lru_cache）。"""
    s = settings or get_settings()
    return _cached(str(s.knowledge_data_dir))


@dataclass(frozen=True)
class FreshnessItem:
    id: str
    title: str
    kind: str  # valid_until | windows
    date: str  # 切れる日（valid_until／最後の期間の終わり）


@dataclass(frozen=True)
class DataFreshness:
    checked_at: str  # 判定した日（JST）
    expired: tuple[FreshnessItem, ...]
    expiring_soon: tuple[FreshnessItem, ...]

    def ids(self, which: str) -> list[str]:
        return sorted({i.id for i in getattr(self, which)})


def _last_dated_end(raw: dict[str, Any]) -> str | None:
    """年の日付つきの期間しか持たない体験の、最後の期間の終わり。例年の期間があれば None（切れない）。"""
    windows = raw.get("open_windows") or []
    if any(w.get("year") is None for w in windows):
        return None
    ends = [str(w.get("end") or "") for w in windows]
    ends = [e for e in ends if len(e) == 10 and e[4] == "-"]
    return max(ends) if ends else None


def data_freshness(
    data: PlanningData, today: dt.date | None = None, warn_days: int = EXPIRY_WARN_DAYS
) -> DataFreshness:
    """有効期限・年の期間が切れた体験と、warn_days 日以内に切れる体験（計画に使う体験だけ）。"""
    day = today or dt.datetime.now(JST).date()
    today_s, limit_s = day.isoformat(), (day + dt.timedelta(days=warn_days)).isoformat()
    expired: list[FreshnessItem] = []
    soon: list[FreshnessItem] = []
    for a in data.activities.values():
        for kind, date in (("valid_until", a.valid_until), ("windows", _last_dated_end(a.raw))):
            if not date:
                continue
            item = FreshnessItem(id=a.id, title=a.title, kind=kind, date=date)
            if date < today_s:
                expired.append(item)
            elif date <= limit_s:
                soon.append(item)
    gone = {i.id for i in expired}
    soon = [i for i in soon if i.id not in gone]  # 切れたものは「間もなく」に重ねない
    key = lambda i: (i.date, i.id)
    return DataFreshness(
        checked_at=today_s, expired=tuple(sorted(expired, key=key)), expiring_soon=tuple(sorted(soon, key=key))
    )


def log_data_freshness(data: PlanningData, today: dt.date | None = None) -> DataFreshness:
    """起動時に、切れた・間もなく切れるデータを警告として出す（再取得のタスクの目印）。"""
    f = data_freshness(data, today)
    label = {"valid_until": "有効期限", "windows": "年の期間の終わり"}
    for which, head in (("expired", "切れている"), ("expiring_soon", f"{EXPIRY_WARN_DAYS}日以内に切れる")):
        items = getattr(f, which)
        if items:
            logger.warning(
                "データの鮮度: %s %d件（%s時点）: %s",
                head,
                len(items),
                f.checked_at,
                "、".join(f"{i.id} {i.title}（{label[i.kind]} {i.date}）" for i in items),
            )
    return f


@lru_cache(maxsize=4)
def _cached_freshness(data_dir: str, today: str) -> DataFreshness:
    return data_freshness(_cached(data_dir), dt.date.fromisoformat(today))


def get_data_freshness(settings: Settings | None = None, today: dt.date | None = None) -> DataFreshness:
    """日ごとに1回だけ計算する（/health を軽く保つ）。"""
    s = settings or get_settings()
    day = today or dt.datetime.now(JST).date()
    return _cached_freshness(str(s.knowledge_data_dir), day.isoformat())
