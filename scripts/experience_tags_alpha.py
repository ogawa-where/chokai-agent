"""レビューCSVの Krippendorff α（既定: ordinal、欠測可、標準ライブラリのみ）。

使い方（リポジトリのルートから）:
 python3 scripts/experience_tags_alpha.py docs/research/experience_tags_review.csv docs/research/experience_tags_coder2.csv
 python3 scripts/experience_tags_alpha.py --level nominal review.csv coder2.csv
 --level は nominal / ordinal / interval。空欄は欠測、0 は有効値。
 各次元と全判断をまとめた参考値について、人同士のαと、LLM下書き対各人の
 α・単純一致率・比較件数をJSONで出力。未記入なら null（未測定）。
 全体αは異なる次元をプールした参考値で、次元ごとの判断を優先する。

計算法・検証例: Krippendorff (2011), Computing Krippendorff's Alpha-Reliability,
 §§C–E: https://www.asc.upenn.edu/sites/default/files/2021-03/Computing%20Krippendorff%27s%20Alpha-Reliability.pdf
 単独評定の単位は周辺度数からも除外。順序距離はペア可能値の周辺度数による。
 完全一致（定数を含む）は1、比較可能な単位が無ければNone。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path

DIMENSIONS = ("view", "learn", "move", "rest", "local", "unique")


def alpha(coders, level="ordinal"):
    """Coder-by-unit rectangular matrix; None/NaN are missing. Return float or None."""
    if level not in {"nominal", "ordinal", "interval"}:
        raise ValueError(f"Unknown level: {level}")
    rows = [list(row) for row in coders]
    if not rows:
        return None
    if len({len(row) for row in rows}) != 1:
        raise ValueError("Coders must rate the same number of units")
    units = []
    for column in zip(*rows):
        unit = [v for v in column if v is not None and not (isinstance(v, float) and math.isnan(v))]
        if len(unit) >= 2:
            units.append(unit)
    counts = Counter(v for unit in units for v in unit)
    n = sum(counts.values())
    if not n:
        return None
    categories = sorted(counts)
    rank = {v: i for i, v in enumerate(categories)}

    def distance(a, b):
        if a == b:
            return 0.0
        if level == "nominal":
            return 1.0
        if level == "interval":
            return (a - b) ** 2
        lo, hi = sorted((rank[a], rank[b]))
        return (sum(counts[v] for v in categories[lo : hi + 1]) - (counts[a] + counts[b]) / 2) ** 2

    observed = (
        sum(
            sum(distance(a, b) for i, a in enumerate(unit) for j, b in enumerate(unit) if i != j) / (len(unit) - 1)
            for unit in units
        )
        / n
    )
    expected = sum(counts[a] * counts[b] * distance(a, b) for a in categories for b in categories) / (n * (n - 1))
    return 1.0 if observed == 0 else 1 - observed / expected


def read_reviews(paths):
    records = {}
    for path in paths:
        with Path(path).open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not {"activity_id", "dimension"} <= set(reader.fieldnames or []):
                raise ValueError(f"{path}: missing activity_id/dimension columns")
            seen = set()
            for row in reader:
                key = (row["activity_id"], row["dimension"])
                if key[1] not in DIMENSIONS or key in seen:
                    raise ValueError(f"{path}: invalid or duplicate key {key}")
                seen.add(key)
                record = records.setdefault(key, {})
                for field in ("draft_value", "coder1_value", "coder2_value"):
                    raw = (row.get(field) or "").strip()
                    if raw:
                        if raw not in {"0", "1", "2"}:
                            raise ValueError(f"{path}: {key} invalid {field}: {raw!r}")
                        value = int(raw)
                        if field in record and record[field] != value:
                            raise ValueError(f"{path}: conflicting {field} for {key}")
                        record[field] = value
    return records


def agreement(records, left, right, level):
    pairs = [(r[left], r[right]) for r in records if left in r and right in r]
    return {
        "n": len(pairs),
        "alpha": alpha(list(zip(*pairs)), level) if pairs else None,
        "exact_agreement": sum(a == b for a, b in pairs) / len(pairs) if pairs else None,
    }


def report(records, level="ordinal"):
    output = {"level": level, "groups": {}}
    for dim in (*DIMENSIONS, "overall"):
        group = [r for (_, d), r in sorted(records.items()) if dim == "overall" or d == dim]
        output["groups"][dim] = {
            "coder1_vs_coder2": agreement(group, "coder1_value", "coder2_value", level),
            "draft_vs_coder1": agreement(group, "draft_value", "coder1_value", level),
            "draft_vs_coder2": agreement(group, "draft_value", "coder2_value", level),
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csvs", nargs="+", type=Path)
    parser.add_argument("--level", choices=["nominal", "ordinal", "interval"], default="ordinal")
    args = parser.parse_args()
    try:
        result = report(read_reviews(args.csvs), args.level)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
