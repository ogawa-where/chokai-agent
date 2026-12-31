"""Offline value_mentions evaluation; optional labels neither help nor hurt scores.

Run from the repo root: backend/.venv/bin/python eval/stage2/value_keyword_eval.py --run-name before
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.schemas.plan import VALUE_IDS
from app.usecases.planning.read.value_mentions import value_mentions


def metrics(counts):
    tp, fp, fn = (counts[k] for k in ("tp", "fp", "fn"))
    return {**counts, "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None}


def evaluate(items, *, broad=False):
    totals = {p: {v: dict(tp=0, fp=0, fn=0) for v in VALUE_IDS} for p in ("like", "dislike")}
    rows = []
    for item in items:
        likes, dislikes = value_mentions(item["text"], item.get("lang", "ja"), broad=broad)
        predicted = {(v, p) for p, vs in [("like", likes), ("dislike", dislikes)] for v in vs}
        gold = {tuple(x) for x in item["gold"]["values"]}
        optional = {tuple(x) for x in item.get("optional", {}).get("values", [])}
        for p, values in totals.items():
            for v, counts in values.items():
                pair = (v, p)
                counts["tp"] += pair in gold & predicted
                counts["fp"] += pair in predicted - gold - optional
                counts["fn"] += pair in gold - predicted
        rows.append(
            dict(
                id=item["id"],
                text=item["text"],
                predicted=sorted(predicted),
                missing=sorted(gold - predicted),
                extra=sorted(predicted - gold - optional),
            )
        )
    per_value = {p: {v: metrics(c) for v, c in values.items()} for p, values in totals.items()}
    overall = {
        p: metrics({k: sum(c[k] for c in values.values()) for k in ("tp", "fp", "fn")}) for p, values in totals.items()
    }
    return dict(items=len(items), overall=overall, per_value=per_value, rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-name", required=True)
    args = parser.parse_args()
    if Path(args.run_name).name != args.run_name:
        parser.error("run-name must be a filename component")
    items = [
        json.loads(line)
        for line in (ROOT / "eval/stage2/extraction_set.jsonl").read_text().splitlines()
        if line.strip()
    ]
    value_items = [i for i in items if "values" in i.get("gold", {})]
    fresh = [i for i in value_items if i["id"].startswith("V") and int(i["id"][1:]) >= 65]
    result = {
        mode: {**evaluate(value_items, broad=broad), "new_items": evaluate(fresh, broad=broad)}
        for mode, broad in [("strong", False), ("broad", True)]
    }
    dest = ROOT / "eval/stage2/results/extraction/value_keywords" / f"{args.run_name}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({mode: data["overall"] for mode, data in result.items()}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
