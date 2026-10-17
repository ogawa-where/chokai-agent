"""計画エンジンが使うデータの読み込みと起動時の検査（crud層。docs/21_stage2_design.md §4.1・§7.5）。

読むもの（chokai_knowledge/data/）:
  activities_seed.json  体験76件         site_geo.json     場所の代表点・地域・標高帯・市町村
  interest_tags.json    関心タグ          gate_rules.json   判定規則（定型文つき）
  access_services.json  車なしの二次交通  check_links.json  確認先の公式 URL
  notices.json          随時情報（クマ）  facilities.json   設備（休止中の施設）
  route_origins.json    ルート検索の出発点の候補（道の駅・主な施設。設計書 2026-10-17 §6.3）

検査（違反があれば DataIntegrityError。起動させない：12編 3.11「警告文の省略を許さない」）:
  - 体験が参照する規則 ID がすべて gate_rules.json にあり、定型文（what・do）を持つ
  - 体験が参照する場所がすべて site_geo.json にあり、座標・地域・標高帯・市町村を持つ
  - 規則・交通が参照する確認先・場所が存在する／全体験に関心タグがある
  - 出発点の候補：名前が空でない・site_id が site_geo.json にある（点はそこから引く）・
    点が東北の範囲（緯度 37.5〜41.5、経度 138.5〜142.5）に入る（§6.3）

鮮度（data_freshness。起動時に警告を出し、/health の data に載せる）:
  - valid_until が今日より前（expired。計画では PLAN-EXPIRED で外れる）か、今日から60日以内（expiring_soon）
  - 年の日付つきの期間しか持たない（例年の期間＝year:null が無い）体験の、最後の期間の終わりが
    今日より前（expired。翌年の日程が未登録で、どの日にも組めない）か、60日以内（expiring_soon）

依存規則: この層は LLM・上位層を一切知らない。参照するのは core.settings のみ。
"""
from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.core.settings import Settings, get_settings

logger = logging.getLogger(__name__)

# 区分の文字列 → 段の数（D1_under1h → 1 など）
_BAND = {"D1": 1, "D2": 2, "D3": 3, "D4": 4, "D5": 5, "D6": 6}
PREF_KEY = {"秋田県": "akita", "山形県": "yamagata"}
PREF_CODE = {"秋田県": "050000", "山形県": "060000"}
JST = ZoneInfo("Asia/Tokyo")
EXPIRY_WARN_DAYS = 60  # これより先に切れるものは「間もなく切れる」として知らせる
TOHOKU_LAT = (37.5, 41.5)  # 出発点の候補の座標の範囲（取り違え・経緯度の入れ替えを起動時に止める）
TOHOKU_LON = (138.5, 142.5)
ORIGIN_KINDS = ("michinoeki", "facility")


class DataIntegrityError(RuntimeError):
    """データの欠け（定型文・座標）。計画の失敗として扱い、起動しない（21編 §4.1）。"""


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


@dataclass(frozen=True)
class RouteOrigin:
    """ルート検索の出発点の候補（§6.3「地名から選ぶ」）。点は site_geo.json から引くか、出典つきで直接持つ。"""

    id: str
    label: str
    kind: str  # michinoeki|facility
    lat: float
    lon: float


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

    @property
    def first_site(self) -> str:
        return self.site_ids[0]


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

    def site_of(self, act: Activity) -> Site:
        return self.sites[act.first_site]


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _level_int(s: str | None, prefix: str, default: int) -> int:
    if not s or not s.startswith(prefix):
        return default
    try:
        return int(s[len(prefix)])
    except (IndexError, ValueError):
        return default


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
    for l in links_raw:
        if not str(l.get("url", "")).startswith(("http://", "https://")):
            errors.append(f"check_links {l['id']}: url が無い")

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
            id=s["id"], name=s.get("name_ja") or s["id"], lat=float(p["lat"]), lon=float(p["lon"]),
            area=s["area"], zone=s["zone"], municipality=s["municipality"], prefecture=s["prefecture"],
        )
    areas = {a["id"]: a["name_ja"] for a in geo["areas"]}
    for s in sites.values():
        if s.area not in areas:
            errors.append(f"site_geo {s.id}: 地域 {s.area} が areas に無い")

    rules: dict[str, Rule] = {}
    for r in rules_raw:
        t = r.get("text") or {}
        rules[r["id"]] = Rule(
            id=r["id"], family=r.get("family", ""), stage=int(r["stage"]), action=r["action"],
            level=r["level"], evaluator=r.get("evaluator"), params=r.get("params") or {},
            months=tuple(r["months"]) if r.get("months") else None,
            what=(t.get("what") or "").strip(), do=(t.get("do") or "").strip(),
            why=(t.get("why") or "").strip(), check_link_id=r.get("check_link_id"),
        )
        if r.get("check_link_id") and r["check_link_id"] not in links:
            errors.append(f"gate_rules {r['id']}: 確認先 {r['check_link_id']} が check_links に無い")
        for lid in ((r.get("params") or {}).get("check_link_ids_by_pref") or {}).values():
            if lid not in links:
                errors.append(f"gate_rules {r['id']}: 確認先 {lid} が check_links に無い")

    tag_labels = {t["id"]: t["label_ja"] for t in tags["tags"]}
    tag_of = tags["activities"]

    activities: dict[str, Activity] = {}
    skipped: list[str] = []
    for a in acts_raw:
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
            id=a["id"], title=a["name"]["ja"], category=a["category"],
            band=_BAND.get((a.get("duration_band") or "D2")[:2], 2),
            dmin=a.get("duration_minutes_min"), dmax=a.get("duration_minutes_max"),
            difficulty=_level_int(a.get("difficulty"), "L", 5),
            fitness=_level_int(a.get("fitness"), "F", 5),
            weather=_level_int(a.get("weather_dependency"), "W", 4),
            indoor_outdoor=a.get("indoor_outdoor", "outdoor"), status=a.get("status", "active"),
            confidence=a.get("confidence", "unverified"), self_guided=bool(a.get("self_guided")),
            site_ids=tuple(a["site_ids"]), rule_ids=tuple(a.get("gating_rule_ids", [])),
            access_modes=tuple(a.get("access_modes", [])), season_tags=tuple(a.get("season_tags", [])),
            narrative_ids=tuple(a.get("narrative_ids", [])), primary_tag=t["primary"],
            secondary_tag=t.get("secondary") if t.get("secondary") in tag_labels else None,
            climbing_notification=bool(a.get("climbing_notification_required")),
            valid_until=a.get("valid_until"), raw=a,
        )
    for alt_src in activities.values():
        for alt in alt_src.raw.get("alternatives", []):
            if alt.get("activity_id") not in {x["id"] for x in acts_raw}:
                errors.append(f"{alt_src.id}: 代わりの体験 {alt.get('activity_id')} が無い")

    for svc in services:
        for sid in svc.get("serves_site_ids") or []:
            if sid not in sites:
                errors.append(f"access_services {svc['id']}: 場所 {sid} が site_geo.json に無い")
        for w in svc.get("walk_access") or []:
            if w.get("site_id") not in sites:
                errors.append(f"access_services {svc['id']}: 徒歩の場所 {w.get('site_id')} が無い")

    origins = _load_origins(_read(data_dir / "route_origins.json").get("origins", []), sites, errors)

    if errors:
        raise DataIntegrityError("計画データの検査に失敗しました:\n  " + "\n  ".join(errors))
    return PlanningData(
        activities=activities, sites=sites, areas=areas, tag_labels=tag_labels, rules=rules,
        links=links, services=services, notices=notices, facilities=facilities, skipped=tuple(skipped),
        origins=tuple(origins),
    )


def _load_origins(raw: list[dict[str, Any]], sites: dict[str, Site], errors: list[str]) -> list[RouteOrigin]:
    """出発点の候補を検査して読む（§6.3）。違反は errors に足す（起動させない）。"""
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
            out.append(RouteOrigin(id=oid, label=label, kind=str(o.get("kind")), lat=lat, lon=lon))
    return out


@lru_cache(maxsize=4)
def _cached(data_dir: str) -> PlanningData:
    return load_planning_data(Path(data_dir))


def get_planning_data(settings: Settings | None = None) -> PlanningData:
    """読み込み・検査は1プロセス1回（lru_cache）。"""
    s = settings or get_settings()
    return _cached(str(s.knowledge_data_dir))


# --- データの鮮度 -------------------------------------------------------------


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


def data_freshness(data: PlanningData, today: dt.date | None = None,
                   warn_days: int = EXPIRY_WARN_DAYS) -> DataFreshness:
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
    key = lambda i: (i.date, i.id)  # noqa: E731
    return DataFreshness(checked_at=today_s, expired=tuple(sorted(expired, key=key)),
                         expiring_soon=tuple(sorted(soon, key=key)))


def log_data_freshness(data: PlanningData, today: dt.date | None = None) -> DataFreshness:
    """起動時に、切れた・間もなく切れるデータを警告として出す（再取得のタスクの目印）。"""
    f = data_freshness(data, today)
    label = {"valid_until": "有効期限", "windows": "年の期間の終わり"}
    for which, head in (("expired", "切れている"), ("expiring_soon", f"{EXPIRY_WARN_DAYS}日以内に切れる")):
        items = getattr(f, which)
        if items:
            logger.warning("データの鮮度: %s %d件（%s時点）: %s", head, len(items), f.checked_at,
                           "、".join(f"{i.id} {i.title}（{label[i.kind]} {i.date}）" for i in items))
    return f


@lru_cache(maxsize=4)
def _cached_freshness(data_dir: str, today: str) -> DataFreshness:
    return data_freshness(_cached(data_dir), dt.date.fromisoformat(today))


def get_data_freshness(settings: Settings | None = None, today: dt.date | None = None) -> DataFreshness:
    """日ごとに1回だけ計算する（/health を軽く保つ）。"""
    s = settings or get_settings()
    day = today or dt.datetime.now(JST).date()
    return _cached_freshness(str(s.knowledge_data_dir), day.isoformat())
