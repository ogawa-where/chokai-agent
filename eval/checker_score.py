"""checker_export.py で書き出した一覧に人が付けたラベルから、照合（検査器）の成績を出す。

    python eval/checker_score.py labels.jsonl [--json]

- 誤検出率: 落とした・直した文のうち、実は正しかった文（wrong）の割合
- 見逃し率: 根拠の無い文のうち、通してしまった文の割合。通した文の無作為の標本（weight で全体に引き伸ばす）の
  missed と、落とした文のうち妥当だった数（correct）から求める
- 通した文の不備率: 通した文のうち、根拠が無かった文（missed）の割合（標本の割合）

ラベルが空の行は数えない。値が正しくない行があれば止める。
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

from checker_export import FLAGGED_LABELS, PASSED_LABELS, read_records


def wilson(k: float, n: float, z: float = 1.96) -> tuple[float, float] | None:
    """割合 k/n の 95% 信頼区間（Wilson）。n が 0 なら None。"""
    if n <= 0:
        return None
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def _rate(k: float, n: float) -> dict[str, Any]:
    return {"k": k, "n": n, "rate": (k / n) if n else None, "ci95": wilson(k, n)}


def score(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    flagged = [r for r in records if r["kind"] == "flagged"]
    passed = [r for r in records if r["kind"] == "passed"]
    for r in records:
        allowed = FLAGGED_LABELS if r["kind"] == "flagged" else PASSED_LABELS
        if r.get("label") and r["label"] not in allowed:
            raise ValueError(f"{r['id']}: {r['kind']} の文に使えるラベルは {allowed}（{r['label']!r}）")
    lf = [r for r in flagged if r.get("label")]
    lp = [r for r in passed if r.get("label")]
    correct = sum(r["weight"] for r in lf if r["label"] == "correct")
    wrong = sum(r["weight"] for r in lf if r["label"] == "wrong")
    missed = sum(r["weight"] for r in lp if r["label"] == "missed")
    ok = sum(r["weight"] for r in lp if r["label"] == "ok")
    by_kind: dict[str, dict[str, float]] = defaultdict(lambda: {"correct": 0, "wrong": 0})
    for r in lf:
        by_kind[r["violation_kind"]][r["label"]] += 1
    return {
        "labeled": {"flagged": len(lf), "passed": len(lp)},
        "unlabeled": {"flagged": len(flagged) - len(lf), "passed": len(passed) - len(lp)},
        "false_alarm_rate": _rate(wrong, correct + wrong),
        "miss_rate": _rate(missed, missed + correct),
        "passed_unsupported_rate": _rate(sum(1 for r in lp if r["label"] == "missed"), len(lp)),
        "false_alarm_of_good_sentences": _rate(wrong, wrong + ok),
        "by_kind": {
            k: {**v, "false_alarm_rate": v["wrong"] / (v["correct"] + v["wrong"])} for k, v in sorted(by_kind.items())
        },
    }


def render(result: dict[str, Any]) -> str:
    def line(name: str, r: dict[str, Any]) -> str:
        if r["rate"] is None:
            return f"{name}: -（付いたラベルが足りない）"
        lo, hi = r["ci95"]
        return f"{name}: {r['rate']:.3f}（{r['k']:g}/{r['n']:g}、95% 区間 {lo:.3f}〜{hi:.3f}）"

    lines = [
        f"ラベル済み: 落とした・直した {result['labeled']['flagged']} 件、通した {result['labeled']['passed']} 件"
        f"（未ラベル {result['unlabeled']['flagged']}・{result['unlabeled']['passed']}）",
        line("誤検出率（落とした・直した文のうち正しかった割合）", result["false_alarm_rate"]),
        line("見逃し率（根拠の無い文のうち通した割合）", result["miss_rate"]),
        line("通した文の不備率（通した文のうち根拠が無かった割合）", result["passed_unsupported_rate"]),
        line("正しい文を落とした率（正しい文のうち落とした割合）", result["false_alarm_of_good_sentences"]),
    ]
    if result["by_kind"]:
        lines.append("種類ごとの誤検出率:")
        lines += [
            f"- {k}: {v['wrong']:g}/{v['correct'] + v['wrong']:g} = {v['false_alarm_rate']:.3f}"
            for k, v in result["by_kind"].items()
        ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="ラベルから照合の誤検出率・見逃し率を出す")
    p.add_argument("labels", type=Path, help="ラベルを付けた一覧（.jsonl か .csv）")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    try:
        result = score(read_records(args.labels))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else render(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
