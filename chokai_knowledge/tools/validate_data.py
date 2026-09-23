"""data/ のマスタを検証する（HANDOVER T4）。

1. 各マスタを JSON Schema（Draft 2020-12）で検証
2. ID の重複、参照（OPR-/CNT-/SITE-）のダングリングを検査
3. 出典ID（S番号／N編-番号）が 14編の台帳または各編「## 出典」に実在するか
4. 随時情報の鮮度：notices の checked_at と、毎年・随時の値の valid_until が今日より古いものを警告

使い方: python3 tools/validate_data.py [--today YYYY-MM-DD]   （要 jsonschema）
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


def known_source_ids() -> set[str]:
    ids: set[str] = set()
    for p in ROOT.glob("[0-9][0-9]_*.md"):
        ids |= set(re.findall(r"S\d+|N\d\d-\d{2,3}", "".join(re.findall(r"^\s*[-*] ［([^］]+)］", p.read_text(encoding="utf-8"), re.M))))
    ids |= set(re.findall(r"^\|\s*(S\d+)\s*\|", (ROOT / "14_文献サーベイと出典台帳.md").read_text(encoding="utf-8"), re.M))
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
        doc = json.loads((DATA / name).read_text(encoding="utf-8"))
        schema = json.loads((DATA / schema_name).read_text(encoding="utf-8"))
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

    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    counts = ", ".join(f"{k.split('.')[0]}={len(v)}" for k, v in docs.items())
    print(f"{'NG' if errors else 'OK'}  {counts}  （警告 {len(warnings)}）")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
