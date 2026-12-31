"""2 つの評価結果を比べ、良くなった質問・悪くなった質問を出す。

    python eval/compare_runs.py eval/e2e_results/<基準> eval/e2e_results/<新しい方> [--json]

結果のディレクトリに summary.json があればそれを読む。無い古い結果は、transcripts.jsonl から
現行の採点で作る（e2e_runner の結果と shishigahana_eval の結果が分かる）。LLM は呼ばない。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import harness as H


def load_summary(run_dir: Path) -> dict[str, Any]:
    """summary.json を読む。無ければ transcripts.jsonl から作る。"""
    summary = run_dir / H.SUMMARY_NAME
    if summary.exists():
        return json.loads(summary.read_text(encoding="utf-8"))
    transcripts = H.read_jsonl(run_dir / "transcripts.jsonl")
    if (run_dir / "meta.json").exists():
        import shishigahana_eval as S

        meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
        return S.make_summary(S.load_qa(), transcripts, run_name=meta.get("run_name", run_dir.name), run_info={})
    import e2e_runner as E

    E.attach_gold(transcripts)
    return E.make_summary(transcripts, run_name=run_dir.name)


def compare(base: dict[str, Any], new: dict[str, Any], *, min_delta: float = 0.0) -> dict[str, Any]:
    """質問ごとの合格率の差で、良くなった・悪くなった・変わらない・片方だけ、に分ける。"""
    bq, nq = base["questions"], new["questions"]
    improved, worsened, same = [], [], []
    for qid in sorted(set(bq) & set(nq)):
        delta = nq[qid]["pass_rate"] - bq[qid]["pass_rate"]
        row = {
            "id": qid,
            "category": nq[qid].get("category"),
            "base": bq[qid]["pass_rate"],
            "new": nq[qid]["pass_rate"],
        }
        if delta > min_delta:
            improved.append(row)
        elif delta < -min_delta:
            worsened.append(row)
        else:
            same.append(row)
    keys = sorted(set(base["settings"]) | set(new["settings"]) | set(base["overrides"]) | set(new["overrides"]))
    changed = {
        k: {
            "base": {**base["settings"], **base["overrides"]}.get(k),
            "new": {**new["settings"], **new["overrides"]}.get(k),
        }
        for k in keys
        if {**base["settings"], **base["overrides"]}.get(k) != {**new["settings"], **new["overrides"]}.get(k)
    }
    return {
        "improved": improved,
        "worsened": worsened,
        "same": len(same),
        "only_base": sorted(set(bq) - set(nq)),
        "only_new": sorted(set(nq) - set(bq)),
        "pass_rate_mean": {"base": base["pass_rate_mean"], "new": new["pass_rate_mean"]},
        "stability": {"base": base["stability"], "new": new["stability"]},
        "repeat": {"base": base["repeat"], "new": new["repeat"]},
        "settings_changed": changed,
        "answer_check": {"base": base.get("answer_check"), "new": new.get("answer_check")},
    }


def _fmt(x: float | None) -> str:
    return "-" if x is None else f"{x:.3f}"


def render(result: dict[str, Any], base_name: str, new_name: str) -> str:
    lines = [f"基準: {base_name}（{result['repeat']['base']} 回）／ 新: {new_name}（{result['repeat']['new']} 回）"]
    pm, st = result["pass_rate_mean"], result["stability"]
    lines.append(f"合格率の平均: {_fmt(pm['base'])} → {_fmt(pm['new'])}")
    lines.append(f"安定度: {_fmt(st['base'])} → {_fmt(st['new'])}")
    if result["settings_changed"]:
        lines.append("設定の違い: " + json.dumps(result["settings_changed"], ensure_ascii=False))
    lines.append(
        f"良くなった {len(result['improved'])} 問・悪くなった {len(result['worsened'])} 問・変わらない {result['same']} 問"
    )
    for title, rows in (("良くなった", result["improved"]), ("悪くなった", result["worsened"])):
        if rows:
            lines.append(f"## {title}")
            lines += [f"- {r['id']}（{r['category']}）{r['base']:.2f} → {r['new']:.2f}" for r in rows]
    if result["only_base"] or result["only_new"]:
        lines.append(f"片方にしか無い質問: 基準のみ {len(result['only_base'])} 問・新のみ {len(result['only_new'])} 問")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="2 つの評価結果を比べる")
    p.add_argument("base", type=Path, help="基準の結果のディレクトリ")
    p.add_argument("new", type=Path, help="新しい結果のディレクトリ")
    p.add_argument("--min-delta", type=float, default=0.0, help="これより大きい合格率の差だけ数える")
    p.add_argument("--json", action="store_true", help="JSON で出す")
    args = p.parse_args(argv)
    for d in (args.base, args.new):
        if not (d / H.SUMMARY_NAME).exists() and not (d / "transcripts.jsonl").exists():
            print(f"結果が見つからない: {d}", file=sys.stderr)
            return 2
    result = compare(load_summary(args.base), load_summary(args.new), min_delta=args.min_delta)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(render(result, args.base.name, args.new.name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
