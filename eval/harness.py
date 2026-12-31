"""評価の流し方の共通部品（設定の上書き・繰り返し・安定度・結果の要約）。

e2e_runner.py と shishigahana_eval.py が使う。結果のディレクトリには `summary.json` を置き、
2 つの結果の比較（compare_runs.py）はこのファイルを読む。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVAL_DIR.parent / "backend"
SUMMARY_NAME = "summary.json"

# 結果に残す設定（部品を外す・件数を変える類のもの。接続先や秘密は残さない）
RECORDED_SETTINGS = (
    "vllm_model",
    "force_first_tool_call",
    "answer_check_enabled",
    "answer_check_skip",
    "absence_recheck_enabled",
    "caveats_enabled",
    "allow_search_after_plan",
    "intent_llm_enabled",
    "rerank_enabled",
    "top_k_default",
    "no_hit_threshold",
    "loop_max_tool_calls",
    "llm_temperature",
)


def add_run_args(parser: argparse.ArgumentParser) -> None:
    """質問集・繰り返し・設定の上書きの引数を足す。"""
    parser.add_argument("--qa-set", action="append", type=Path, default=None, help="質問集の jsonl（複数回指定できる）")
    parser.add_argument("--repeat", type=int, default=1, help="同じ質問をN回流す（質問ごとの合格率と安定度を出す）")
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="backend の設定の上書き（例: --set answer_check_skip=citation,phone）。結果に記録する",
    )


def parse_overrides(items: Sequence[str]) -> dict[str, str]:
    """`KEY=VALUE` の並びを辞書にする。"""
    out: dict[str, str] = {}
    for item in items:
        key, sep, value = item.partition("=")
        key = key.strip().lower()
        if not sep or not key:
            raise ValueError(f"--set は KEY=VALUE の形で渡す: {item!r}")
        out[key] = value.strip()
    return out


def apply_overrides(items: Sequence[str]) -> dict[str, str]:
    """設定の上書きを環境変数として入れ、設定を読み直して検証する。戻り値は上書きの内容。"""
    overrides = parse_overrides(items)
    if not overrides:
        return overrides
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.core.settings import Settings, get_settings

    unknown = sorted(set(overrides) - set(Settings.model_fields))
    if unknown:
        raise ValueError(f"未知の設定: {unknown}")
    saved = {key: os.environ.get(key.upper()) for key in overrides}
    for key, value in overrides.items():
        os.environ[key.upper()] = value
    get_settings.cache_clear()
    try:
        get_settings()  # 値の検証（不正なら例外）
    except ValueError:
        for key, old in saved.items():
            if old is None:
                os.environ.pop(key.upper(), None)
            else:
                os.environ[key.upper()] = old
        get_settings.cache_clear()
        raise
    return overrides


def recorded_settings(settings: Any) -> dict[str, Any]:
    """結果に残す設定の値。"""
    return {key: getattr(settings, key) for key in RECORDED_SETTINGS if hasattr(settings, key)}


def stability(verdicts: dict[str, list[bool]]) -> dict[str, Any]:
    """質問ごとの合格率と、全体の安定度（N 回とも同じ判定だった質問の割合）。"""
    questions = {
        qid: {"verdicts": list(v), "pass_rate": sum(v) / len(v)}
        for qid, v in verdicts.items()
        if v  # 空は除く
    }
    repeat = max((len(q["verdicts"]) for q in questions.values()), default=0)
    unstable = sorted(qid for qid, q in questions.items() if len(set(q["verdicts"])) > 1)
    rates = [q["pass_rate"] for q in questions.values()]
    return {
        "repeat": repeat,
        "questions": questions,
        "pass_rate_mean": sum(rates) / len(rates) if rates else None,
        "stability": (1 - len(unstable) / len(questions)) if questions and repeat >= 2 else None,
        "unstable": unstable,
    }


def collect_verdicts(per_repeat: Sequence[dict[str, bool]]) -> dict[str, list[bool]]:
    """N 回ぶんの（質問ID → 合否）を、質問ごとの合否の並びにする。"""
    out: dict[str, list[bool]] = {}
    for verdict in per_repeat:
        for qid, ok in verdict.items():
            out.setdefault(qid, []).append(ok)
    return out


def trace_counts(transcripts: Sequence[dict]) -> dict[str, Any]:
    """transcript の check_trace から、照合が見つけた違反・外した群の違反・決まった直しの数を集める。"""
    violations: Counter[str] = Counter()
    skipped: Counter[str] = Counter()
    fixes: dict[str, Counter[str]] = {}
    calls = 0
    for t in transcripts:
        for entry in t.get("check_trace") or []:
            calls += 1
            check = entry.get("check") or {}
            violations.update(v["kind"] for v in check.get("violations", []))
            skipped.update(v["kind"] for v in check.get("skipped", []))
            for fix in entry.get("fixes", []):
                fixes.setdefault(fix["group"], Counter())["applied" if fix["applied"] else "skipped"] += 1
    return {
        "checked_calls": calls,
        "violations": dict(sorted(violations.items())),
        "skipped_violations": dict(sorted(skipped.items())),
        "fixes": {g: dict(c) for g, c in sorted(fixes.items())},
    }


def build_summary(
    *,
    runner: str,
    run_name: str,
    verdicts: dict[str, list[bool]],
    categories: dict[str, str | None],
    qa_sets: Sequence[Path | str],
    overrides: dict[str, str],
    settings: dict[str, Any],
    transcripts: Sequence[dict] = (),
) -> dict[str, Any]:
    s = stability(verdicts)
    for qid, q in s["questions"].items():
        q["category"] = categories.get(qid)
    return {
        "format": 1,
        "runner": runner,
        "run_name": run_name,
        "qa_sets": [str(p) for p in qa_sets],
        "overrides": overrides,
        "settings": settings,
        **s,
        "answer_check": trace_counts(transcripts),
    }


def write_summary(run_dir: Path, summary: dict[str, Any]) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / SUMMARY_NAME
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def print_summary(summary: dict[str, Any]) -> None:
    mean = summary["pass_rate_mean"]
    line = f"質問 {len(summary['questions'])} 問 × {summary['repeat']} 回。合格率の平均 " + (
        f"{mean:.3f}" if mean is not None else "-"
    )
    if summary["stability"] is not None:
        line += f"。安定度 {summary['stability']:.3f}（不安定 {len(summary['unstable'])} 問: {', '.join(summary['unstable'][:10])}）"
    print(line)
    if summary["overrides"]:
        print(f"設定の上書き: {summary['overrides']}")


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
