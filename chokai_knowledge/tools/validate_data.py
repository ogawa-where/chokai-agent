"""data/ のマスタを検証する。

1. 各マスタと activities_seed.json を JSON Schema（Draft 2020-12）で検証
2. ID の重複、参照（OPR-/CNT-/SITE-）のダングリングを検査。体験・規則・場所・関心タグ・
   確認先・二次交通・施設の間の参照（gating_rule_ids、alternatives、affects_activity_ids など）も検査
3. 出典ID（S番号／N編-番号）が 14編の台帳または各編「## 出典」に実在するか
4. 随時情報の鮮度：notices の checked_at と、毎年・随時の値の valid_until が今日より古いものを警告。
   体験の valid_until が今日から60日以内に切れるものも警告（backend の /health の data と同じ考え方）
5. ルート検索の出発点の候補（route_origins.json）：label が空でない・kind・
   site_id が site_geo.json にある・点が東北の範囲・直接の point に出典がある（backend の起動時の検査と同じ）
6. 判定規則の英訳（text_en）と確認先の英語名（label_en）：英訳の what・do が空でない、原文の数（14時・2,236m・
   11〜12月…）が英訳に全部ある。backend の起動時の検査と同じ関数（app.catalog.activity_store.text_en_errors）を使う

使い方: make validate   または   backend/.venv/bin/python tools/validate_data.py [--today YYYY-MM-DD]
（jsonschema は backend の dev 依存。終了コード: 0=OK、1=エラーあり）
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
MASTERS = {  # ファイル: (スキーマ, 配列キー)
    "operators.json": ("operator_schema.json", "operators"),
    "sites.json": ("site_schema.json", "sites"),
    "facilities.json": ("facility_schema.json", "facilities"),
    "transport.json": ("transport_schema.json", "routes"),
    "notices.json": ("notice_schema.json", "notices"),
}
ACTIVITIES = ("activities_seed.json", "activity_schema.json", "activities")
sys.path.insert(0, str(ROOT.parent / "backend"))  # 英訳の検査は backend と同じ関数を使う（二重に持たない）
from app.catalog.activity_store import interest_tag_errors, text_en_errors  # noqa: E402

EXPIRY_WARN_DAYS = 60
TOHOKU_LAT = (37.5, 41.5)
TOHOKU_LON = (138.5, 142.5)


def load(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def check_activities(today: str, errors: list[str], warnings: list[str]) -> int:
    """体験データのスキーマ検証と、ほかのデータファイルとの参照の検査。件数を返す。"""
    name, schema_name, key = ACTIVITIES
    acts = load(name)[key]
    v = jsonschema.Draft202012Validator(load(schema_name), format_checker=jsonschema.FormatChecker())
    for a in acts:
        for e in v.iter_errors(a):
            errors.append(f"{name} {a.get('id')}: {'/'.join(map(str, e.absolute_path))}: {e.message}")
    act_ids = [a["id"] for a in acts]
    for i in sorted({i for i in act_ids if act_ids.count(i) > 1}):
        errors.append(f"{name}: ID重複 {i}")
    act_set = set(act_ids)
    gate_ids = {r["id"] for r in load("gate_rules.json")["rules"]}
    link_ids = {link["id"] for link in load("check_links.json")["links"]}
    geo = load("site_geo.json")
    geo_sites = {g["id"] for g in geo["sites"]}
    areas = {a["id"] for a in geo["areas"]}
    tags = load("interest_tags.json")
    tag_ids = {t["id"] for t in tags["tags"]}
    for a in acts:
        aid = a["id"]
        for g in a.get("gating_rule_ids") or []:
            if g not in gate_ids:
                errors.append(f"{name} {aid}: gating_rule_ids に gate_rules.json に無い {g}")
        for alt in a.get("alternatives") or []:
            if alt.get("activity_id") and alt["activity_id"] not in act_set:
                errors.append(f"{name} {aid}: alternatives に存在しない体験 {alt['activity_id']}")
        for s_id in a.get("site_ids") or []:
            if s_id not in geo_sites:
                errors.append(f"{name} {aid}: site_ids の {s_id} が site_geo.json に無い")
        limit = (dt.date.fromisoformat(today) + dt.timedelta(days=EXPIRY_WARN_DAYS)).isoformat()
        windows = a.get("open_windows") or []
        ends = (
            []
            if any(w.get("year") is None for w in windows)
            else [w["end"] for w in windows if len(str(w.get("end") or "")) == 10]
        )
        for label, date in (("valid_until", a.get("valid_until")), ("年の期間の終わり", max(ends) if ends else None)):
            if date and date < today:
                warnings.append(f"{name} {aid}: {label} {date} を過ぎている（再取得が必要）")
            elif date and date <= limit:
                warnings.append(f"{name} {aid}: {label} {date} が{EXPIRY_WARN_DAYS}日以内に切れる（再取得の準備）")
    for g in geo["sites"]:
        if g.get("area") not in areas:
            errors.append(f"site_geo.json {g['id']}: area {g.get('area')} が areas に無い")
    errors.extend(interest_tag_errors(tags))
    tagged = set(tags["activities"])
    for aid in sorted(act_set - tagged):
        errors.append(f"interest_tags.json: 体験 {aid} にタグが無い")
    for aid, t in tags["activities"].items():
        if aid not in act_set:
            errors.append(f"interest_tags.json: 存在しない体験 {aid}")
        for k in ("primary", "secondary"):
            if t.get(k) is not None and t[k] not in tag_ids:
                errors.append(f"interest_tags.json {aid}: {k} の {t[k]} が tags に無い")
    for r in load("gate_rules.json")["rules"]:
        if r.get("check_link_id") and r["check_link_id"] not in link_ids:
            errors.append(f"gate_rules.json {r['id']}: check_link_id {r['check_link_id']} が check_links.json に無い")
        errors.extend(f"gate_rules.json {e.removeprefix('gate_rules ')}" for e in text_en_errors(r))
    for link in load("check_links.json")["links"]:
        if "label_en" in link and not (isinstance(link["label_en"], str) and link["label_en"].strip()):
            errors.append(f"check_links.json {link['id']}: label_en が空")
    for svc in load("access_services.json")["services"]:
        for s_id in svc.get("serves_site_ids") or []:
            if s_id not in geo_sites:
                errors.append(f"access_services.json {svc['id']}: serves_site_ids の {s_id} が site_geo.json に無い")
    for f in load("facilities.json")["facilities"]:
        for aid in f.get("affects_activity_ids") or []:
            if aid not in act_set:
                errors.append(f"facilities.json {f['id']}: affects_activity_ids に存在しない体験 {aid}")
    return len(acts)


def check_origins(errors: list[str]) -> int:
    """route_origins.json（出発点の候補）。backend の activity_store._load_origins と同じ検査。"""
    geo = {g["id"]: g for g in load("site_geo.json")["sites"]}
    origins = load("route_origins.json")["origins"]
    seen: set[str] = set()
    for o in origins:
        oid = o.get("id", "?")
        if oid in seen:
            errors.append(f"route_origins.json: ID重複 {oid}")
        seen.add(oid)
        if not str(o.get("label") or "").strip():
            errors.append(f"route_origins.json {oid}: label が空")
        if o.get("kind") not in ("michinoeki", "facility", "office", "trailhead", "station"):
            errors.append(f"route_origins.json {oid}: kind {o.get('kind')} が不正")
        if o.get("site_id"):
            if o["site_id"] not in geo:
                errors.append(f"route_origins.json {oid}: site_id {o['site_id']} が site_geo.json に無い")
                continue
            p = geo[o["site_id"]].get("point") or {}
        else:
            p = o.get("point") or {}
            if not o.get("sources"):
                errors.append(f"route_origins.json {oid}: point の出典（sources）が無い")
        lat, lon = p.get("lat"), p.get("lon")
        if lat is None or lon is None:
            errors.append(f"route_origins.json {oid}: 座標が無い")
        elif not (TOHOKU_LAT[0] <= lat <= TOHOKU_LAT[1] and TOHOKU_LON[0] <= lon <= TOHOKU_LON[1]):
            errors.append(f"route_origins.json {oid}: 点 ({lat}, {lon}) が東北の範囲の外")
    return len(origins)


def known_source_ids() -> set[str]:
    ids: set[str] = set()
    for p in ROOT.glob("[0-9][0-9]_*.md"):
        ids |= set(
            re.findall(
                r"S\d+|N\d\d-\d{2,3}",
                "".join(re.findall(r"^\s*[-*] ［([^］]+)］", p.read_text(encoding="utf-8"), re.M)),
            )
        )
    ids |= set(
        re.findall(r"^\|\s*(S\d+)\s*\|", (ROOT / "14_文献サーベイと出典台帳.md").read_text(encoding="utf-8"), re.M)
    )
    return ids


def registry_site_ids() -> set[str]:
    return set(re.findall(r"SITE-\d{4}", (DATA / "README.md").read_text(encoding="utf-8")))


def walk(obj, path=""):
    if isinstance(obj, dict):
        yield path, obj
        for k, v in obj.items():
            yield from walk(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk(v, f"{path}[{i}]")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", default=dt.date.today().isoformat())
    today = ap.parse_args().today
    errors: list[str] = []
    warnings: list[str] = []
    docs = {}
    for name, (schema_name, key) in MASTERS.items():
        doc = load(name)
        schema = load(schema_name)
        v = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
        for e in v.iter_errors(doc):
            errors.append(f"{name}: {'/'.join(map(str, e.absolute_path))}: {e.message}")
        docs[name] = doc[key]

    ids: dict[str, str] = {}
    for name, items in docs.items():
        for _, node in walk(items):
            i = node.get("id")
            if isinstance(i, str) and re.match(r"^[A-Z]{3,4}-\d{4}$", i):
                if i in ids:
                    errors.append(f"ID重複: {i}（{ids[i]} と {name}）")
                ids[i] = name
    sites = registry_site_ids() | {s["id"] for s in docs["sites.json"]}
    sources = known_source_ids()
    for name, items in docs.items():
        for path, node in walk(items):
            for k, val in node.items():
                refs = val if isinstance(val, list) else [val]
                for r in refs:
                    if not isinstance(r, str):
                        continue
                    if re.fullmatch(r"(OPR|CNT)-\d{4}", r) and k != "id" and r not in ids:
                        errors.append(f"{name}{path}.{k}: 未定義の参照 {r}")
                    if re.fullmatch(r"SITE-\d{4}", r) and r not in sites:
                        errors.append(f"{name}{path}.{k}: レジストリにない {r}")
                    if k == "sources" and r not in sources:
                        errors.append(f"{name}{path}.sources: 出典IDが見つからない {r}")
            if node.get("freshness") in ("毎年", "随時") and node.get("valid_until") and node["valid_until"] < today:
                warnings.append(f"{name}{path}: valid_until {node['valid_until']} を過ぎている（再取得が必要）")
    for n in docs["notices.json"]:
        if n["recheck"].startswith("毎日") and n["checked_at"] < today:
            warnings.append(f"notices.json {n['id']}: checked_at {n['checked_at']}（毎日取り直す項目）")
        end = (n.get("period") or {}).get("end")
        if n["status"] == "active" and end and end[:10] < today:
            warnings.append(f"notices.json {n['id']}: status=active だが期間終了 {end}")

    n_acts = check_activities(today, errors, warnings)
    n_origins = check_origins(errors)

    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    counts = (
        ", ".join(f"{k.split('.')[0]}={len(v)}" for k, v in docs.items())
        + f", activities={n_acts}, route_origins={n_origins}"
    )
    print(f"{'NG' if errors else 'OK'}  {counts}  （警告 {len(warnings)}）")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
