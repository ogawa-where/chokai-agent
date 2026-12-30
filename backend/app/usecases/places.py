"""オフラインの正規化済み場所検索（route UI とチャットの場所解決で共有する）。"""

import json
import re
import unicodedata
from functools import lru_cache

from app.catalog.activity_store import get_planning_data
from app.core.settings import get_settings
from app.usecases.planning.core.travel import distance_km


def fold_kana_drop_symbols(value):
    value = unicodedata.normalize("NFKC", value).lower()
    value = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in value)
    return re.sub(r"[\s・･()（）「」『』\[\]【】]", "", value)


def category(kind):
    key = kind.split("=")[-1]
    for keys, label in [
        ({"trailhead"}, "登山口"),
        ({"michinoeki"}, "道の駅"),
        ({"office", "townhall"}, "役所"),
        ({"station", "bus_station"}, "駅"),
        ({"university", "school", "college", "kindergarten"}, "大学・学校"),
        ({"peak", "waterfall", "wood", "beach", "water"}, "自然"),
    ]:
        if key in keys:
            return label
    if kind.startswith("tourism="):
        return "観光"
    if kind.startswith("place="):
        return "地名"
    if kind.startswith("natural="):
        return "自然"
    return "施設"


@lru_cache(maxsize=4)
def _osm(directory):
    from pathlib import Path

    base = Path(directory)

    def read(name, key):
        path = base / name
        return json.loads(path.read_text())[key] if path.exists() else []

    return read("places_osm.json", "places"), read("place_aliases.json", "aliases")


def search_places(q, limit=10, lang="ja", data=None):
    query = fold_kana_drop_symbols(q)
    if len(query) < 2:
        return []
    data = data or get_planning_data()
    osm, aliases = _osm(str(get_settings().knowledge_data_dir))
    rows = [
        dict(
            id=o.id,
            label=o.label,
            name_en=o.name_en,
            kind=o.kind,
            lat=o.lat,
            lon=o.lon,
            names=[o.label, o.name_en, *o.aliases],
            priority=0,
        )
        for o in data.origins
    ]
    rows += [
        dict(
            id="osm:" + o["osm"],
            label=o["name"],
            name_en=o.get("name_en", ""),
            kind=o["kind"],
            lat=o["lat"],
            lon=o["lon"],
            municipality=o.get("municipality", ""),
            names=[o["name"], o.get("name_kana", ""), o.get("name_en", "")],
            priority=1,
        )
        for o in osm
    ]
    matches = []
    for row in rows:
        names = list(row["names"])
        for alias in aliases:
            if alias["target"] in (row["id"], row["label"]):
                names += alias["alias"]
                row["label"] = alias["label"]
        normalized = [fold_kana_drop_symbols(s) for s in [row["label"], *names] if s]
        if q == row["id"] or any(query in s for s in normalized):
            label = fold_kana_drop_symbols(row["label"])
            # 別名・読みの先頭一致（「カダ」→ 別名カダーレ）も表示名の先頭一致と同格に扱い、
            # 施設の種類（weight）で駐車場より本体を上にする
            quality = (
                0
                if q == row["id"] or query == label
                else 1
                if any(s.startswith(query) for s in normalized)
                else 2
                if query in label
                else 3
            )
            key = row["kind"].split("=")[-1]
            weight = (
                0
                if key in {"townhall", "university", "station", "community_centre", "viewpoint", "peak"}
                or row["kind"].startswith("tourism=")
                else 2
                if key in {"clinic", "fire_station", "hamlet"}
                else 1
            )
            matches.append(((quality, row["priority"], weight, len(row["label"]), row["id"]), row))
    # 順位づけの前に、出典をまたぐ重複を解く：OSM の表示名が完全一致でも、
    # 近くにある、より長い表示名の手持ちの出発点に譲る
    origins = [row for _, row in matches if row["priority"] == 0]
    result = []
    for _, row in sorted(matches, key=lambda item: item[0]):
        if row["priority"] == 1:
            label = fold_kana_drop_symbols(row["label"])
            if any(
                (label in fold_kana_drop_symbols(o["label"]) or fold_kana_drop_symbols(o["label"]) in label)
                and distance_km(row["lat"], row["lon"], o["lat"], o["lon"]) <= 1
                for o in origins
            ):
                continue
            if any(
                r["id"].startswith("osm:")
                and label == fold_kana_drop_symbols(r["label"])
                and distance_km(row["lat"], row["lon"], r["lat"], r["lon"]) <= 0.5
                for r in result
            ):
                continue
        result.append(
            {k: row[k] for k in ("id", "label", "kind", "lat", "lon")}
            | {
                "category": category(row["kind"]),
                "municipality": row.get("municipality", ""),
                "name_en": row["name_en"] or "",
            }
        )
    for row in result:
        if lang == "en" and row["name_en"]:
            row["label"] += f" / {row['name_en']}"
    return result[: max(1, min(limit, 50))]
