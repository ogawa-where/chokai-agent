"""area_mention（発話の地名 → 地域）の正解率（README §6.7）。

    backend/.venv/bin/python eval/stage2/area_mention_eval.py [--out results/area_mention_<name>.json]
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))

from app.crud.activity_store import get_planning_data  # noqa: E402
from app.usecases.plan_day import area_mention  # noqa: E402

if os.environ.get("AREA_MENTION_MODULE"):  # 比較用: 別のファイルの area_mention（例: 変更前の plan_day.py）
    import importlib.util  # noqa: E402
    _spec = importlib.util.spec_from_file_location("_am", os.environ["AREA_MENTION_MODULE"])
    _m = importlib.util.module_from_spec(_spec)
    sys.modules["_am"] = _m
    _spec.loader.exec_module(_m)
    area_mention = _m.area_mention  # noqa: F811

SET = HERE / "area_mention_set.jsonl"


def run() -> dict:
    data = get_planning_data()
    rows = [json.loads(x) for x in SET.read_text(encoding="utf-8").splitlines() if x.strip()]
    errs, by_kind, ok_kind = [], Counter(), Counter()
    tp = fp = fn = 0  # 地域を決める側の適合率・再現率（None は「決めない」）
    for r in rows:
        got = area_mention(r["text"], data)
        by_kind[r["kind"]] += 1
        if got == r["area"]:
            ok_kind[r["kind"]] += 1
        else:
            errs.append({**r, "got": got})
        if got is not None:
            tp += got == r["area"]
            fp += got != r["area"]
        if r["area"] is not None and got != r["area"]:
            fn += 1
    n = len(rows)
    return {
        "n": n, "accuracy": round((n - len(errs)) / n, 3),
        "precision_decided": round(tp / (tp + fp), 3) if tp + fp else None,
        "recall_decided": round(tp / (tp + fn), 3) if tp + fn else None,
        "wrong_area": sum(1 for e in errs if e["got"] is not None),  # 誤った地域に決めた（いちばん悪い誤り）
        "by_kind": {k: f"{ok_kind[k]}/{v}" for k, v in sorted(by_kind.items())},
        "errors": errs,
    }


if __name__ == "__main__":
    res = run()
    print(json.dumps({k: v for k, v in res.items() if k != "errors"}, ensure_ascii=False))
    for e in res["errors"]:
        print(f"  {e['text']}\t期待 {e['area']}\t結果 {e['got']}\t({e['kind']})")
    if "--out" in sys.argv:
        out = HERE / sys.argv[sys.argv.index("--out") + 1]
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
