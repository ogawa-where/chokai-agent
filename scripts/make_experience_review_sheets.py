"""体験価値のレビュー表と盲検表を作る（UTF-8 BOM付き）。

 python3 scripts/make_experience_review_sheets.py
 python3 scripts/make_experience_review_sheets.py --out-dir /tmp/review

既存の表は上書きしない。再生成が必要な場合だけ --overwrite を明示する。
研究者の記入はJSONに自動反映しない。
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

REVIEW_FIELDS = [
    "activity_id",
    "name_ja",
    "dimension",
    "dimension_ja",
    "draft_value",
    "draft_why",
    "draft_source",
    "coder1_value",
    "coder1_note",
    "final_value",
    "decision_note",
]
BLIND_FIELDS = ["activity_id", "name_ja", "summary_ja", "dimension", "dimension_ja", "coder2_value", "coder2_note"]


def generate(root, out_dir=None, overwrite=False):
    root = Path(root)
    data = root / "chokai_knowledge/data"
    tags = json.loads((data / "experience_tags.json").read_text(encoding="utf-8"))
    seed = json.loads((data / "activities_seed.json").read_text(encoding="utf-8"))["activities"]
    activities = {a["id"]: a for a in seed}
    out_dir = Path(out_dir) if out_dir is not None else root / "docs/research"
    paths = [out_dir / "experience_tags_review.csv", out_dir / "experience_tags_coder2.csv"]
    if not overwrite and any(path.exists() for path in paths):
        raise FileExistsError("Review sheets already exist; use a new --out-dir or --overwrite")
    review, blind = [], []
    for aid, entry in sorted(tags["activities"].items()):
        activity = activities[aid]
        for dim, labels in tags["dimensions"].items():
            common = {
                "activity_id": aid,
                "name_ja": activity["name"]["ja"],
                "dimension": dim,
                "dimension_ja": labels["ja"],
            }
            review.append(
                {
                    **common,
                    "draft_value": entry["values"][dim],
                    "draft_why": entry["why"].get(dim, ""),
                    "draft_source": entry["source"][dim],
                }
            )
            blind.append({**common, "summary_ja": activity["summary"]["ja"]})
    out_dir.mkdir(parents=True, exist_ok=True)
    for path, fields, rows in zip(paths, (REVIEW_FIELDS, BLIND_FIELDS), (review, blind)):
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    for path in generate(args.root, args.out_dir, args.overwrite):
        print(path)


if __name__ == "__main__":
    main()
