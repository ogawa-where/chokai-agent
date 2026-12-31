"""決まった会話を同時 1 本で流し、LLM の呼び出しごとの使用量（入力・キャッシュ命中・最初の応答までの時間）を表にする。

python eval/usage_replay.py --run-name base            # 既定の 5 本
python eval/usage_replay.py --ids L2-JA-Q-001 --run-name one

結果は eval/results/usage-<run>.json と .md。DB は使わず（メモリ上の保存）、LLM だけ実サーバーへ送る。
vLLM の /metrics が届くときは、呼び出しの前後のプレフィックスキャッシュの counter の差分も添える
（同時 1 本なので差分はその呼び出しの分）。発話の本文は出力しない。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from eval.dialogue_runner import JST, load_cases, run_case

# 既定で流す会話（日本語の質問・初回プラン・日の指定・直し・英語）
DEFAULT_IDS = ["L2-JA-Q-001", "L2-JA-FIRST-001", "L2-JA-DAY-001", "L2-JA-EDIT-001", "L2-EN-Q-001"]

# /metrics のプレフィックスキャッシュの counter（vLLM v1 系の名前。末尾の _total は付いても付かなくても読む）
METRIC_LINE = re.compile(r"^vllm:prefix_cache_(queries|hits)(?:_total)?(?:\{[^}]*\})?\s+([0-9.eE+-]+)\s*$")


def parse_prefix_metrics(text: str) -> dict[str, float] | None:
    """Prometheus 形式の本文から、プレフィックスキャッシュの問い合わせ数・命中数の合計を取る。無ければ None。"""
    totals: dict[str, float] = {}
    for line in text.splitlines():
        match = METRIC_LINE.match(line)
        if match:
            totals[match.group(1)] = totals.get(match.group(1), 0.0) + float(match.group(2))
    return totals if "queries" in totals and "hits" in totals else None


def metrics_url(base_url: str) -> str:
    """OpenAI 互換の base_url（…/v1）から、同じサーバーの /metrics を作る。"""
    return re.sub(r"/v1/?$", "", base_url.rstrip("/")) + "/metrics"


def read_prefix_metrics(base_url: str, timeout: float = 2.0) -> dict[str, float] | None:
    import httpx

    try:
        response = httpx.get(metrics_url(base_url), timeout=timeout)
        response.raise_for_status()
    except httpx.HTTPError:
        return None
    return parse_prefix_metrics(response.text)


def install_probe(case_ref: dict):
    """LLM の使用量の記録に、/metrics の差分と、会話・ターンの印を足す。集めた呼び出しの並びを返す。"""
    from app.usecases.backends import llm_usage
    from app.usecases.backends.llm_pool import current

    rows: list[dict] = []

    class Probe(llm_usage.LlmUsageHandler):
        def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
            super().on_chat_model_start(serialized, messages, run_id=run_id, **kwargs)
            turn = current.get()
            self.open[run_id]["metrics"] = read_prefix_metrics(turn.url) if turn is not None else None

        def _finish(self, run_id, usage, error):
            before = (self.open.get(run_id) or {}).get("metrics")
            turn = current.get()
            super()._finish(run_id, usage, error)
            if turn is None or not turn.llm_calls:
                return
            call = turn.llm_calls[-1]
            after = read_prefix_metrics(turn.url) if before is not None else None
            call["case"], call["turn"] = case_ref["case"], case_ref["turn"]
            if before is not None and after is not None:
                call["metrics_queries"] = after["queries"] - before["queries"]
                call["metrics_hits"] = after["hits"] - before["hits"]
            rows.append(call)

    llm_usage.handler = Probe()
    return rows


def median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def ratio(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def aggregate(calls: list[dict]) -> dict:
    """呼び出しの並びから、命中率（usage 由来・metrics 由来）と時間の中央値を出す。"""
    known = [c for c in calls if c.get("cached_tokens") is not None and c.get("prompt_tokens")]
    measured = [c for c in calls if c.get("metrics_queries")]
    return {
        "calls": len(calls),
        "prompt_tokens": sum(c.get("prompt_tokens") or 0 for c in calls),
        "completion_tokens": sum(c.get("completion_tokens") or 0 for c in calls),
        "calls_with_cached_tokens": len(known),
        "cached_tokens": sum(c["cached_tokens"] for c in known),
        "hit_rate_usage": ratio(sum(c["cached_tokens"] for c in known), sum(c["prompt_tokens"] for c in known)),
        "hit_rate_metrics": ratio(
            sum(c["metrics_hits"] for c in measured), sum(c["metrics_queries"] for c in measured)
        ),
        "ttft_ms_median": median(c.get("ttft_ms") for c in calls),
        "total_ms_median": median(c.get("total_ms") for c in calls),
    }


def toolset(call: dict) -> str:
    return "+".join(call.get("tools") or []) or "(なし)"


def group_by_purpose(calls: list[dict]) -> list[dict]:
    """用途とツールの集合ごとの集計。"""
    groups: dict[tuple[str, str], list[dict]] = {}
    for call in calls:
        groups.setdefault((call.get("purpose") or "other", toolset(call)), []).append(call)
    return [{"purpose": p, "tools": t, **aggregate(items)} for (p, t), items in sorted(groups.items())]


def hosts_by_case(calls: list[dict]) -> dict[str, list[list[str]]]:
    """会話ごと・ターンごとに使った台（呼び出し順、重複は詰める）。"""
    out: dict[str, dict[int, list[str]]] = {}
    for call in calls:
        hosts = out.setdefault(call.get("case") or "-", {}).setdefault(call.get("turn") or 0, [])
        if call.get("host") and (not hosts or hosts[-1] != call["host"]):
            hosts.append(call["host"])
    return {case: [hosts for _, hosts in sorted(turns.items())] for case, turns in out.items()}


def cell(value):
    return "-" if value is None else str(value)


def to_markdown(result: dict) -> str:
    total = result["total"]
    lines = [
        f"# LLM 使用量の再生 {result['run']}",
        "",
        f"実行: {result['finished_at']} / 会話 {len(result['cases'])} 本・同時 1 本 / "
        f"/metrics: {'届いた' if result['metrics_reachable'] else '届かない（usage の cached_tokens だけ）'}",
        "",
        "## 集計",
        "",
        f"- 呼び出し {total['calls']} 回、入力 {total['prompt_tokens']} トークン、出力 {total['completion_tokens']} トークン",
        f"- 命中率（usage の cached_tokens）: {cell(total['hit_rate_usage'])}"
        f"（{total['calls_with_cached_tokens']} 回分、命中 {total['cached_tokens']} トークン）",
        f"- 命中率（/metrics の差分）: {cell(total['hit_rate_metrics'])}",
        f"- TTFT の中央値: {cell(total['ttft_ms_median'])} ms / 所要時間の中央値: {cell(total['total_ms_median'])} ms",
        "",
        "## 用途・ツールの集合ごと",
        "",
        "|用途|ツールの集合|回数|入力の合計|命中率(usage)|命中率(metrics)|TTFT 中央値 ms|所要 中央値 ms|",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for g in result["by_purpose"]:
        lines.append(
            f"|{g['purpose']}|{g['tools']}|{g['calls']}|{g['prompt_tokens']}|{cell(g['hit_rate_usage'])}"
            f"|{cell(g['hit_rate_metrics'])}|{cell(g['ttft_ms_median'])}|{cell(g['total_ms_median'])}|"
        )
    lines += ["", "## 会話ごとの台（ターン順）", ""]
    for case, turns in result["hosts"].items():
        same = len({h for hosts in turns for h in hosts}) <= 1
        lines.append(
            f"- {case}: {' / '.join(','.join(h) or '-' for h in turns)}（{'同じ台' if same else '台が変わった'}）"
        )
    lines += [
        "",
        "## 呼び出しごと",
        "",
        "|会話|ターン|用途|ツールの集合|入力|出力|命中(usage)|命中(metrics)/問合せ|TTFT ms|所要 ms|台|",
        "|---|---:|---|---|---:|---:|---:|---|---:|---:|---|",
    ]
    for c in result["calls"]:
        metrics = "-" if "metrics_queries" not in c else f"{c['metrics_hits']:.0f}/{c['metrics_queries']:.0f}"
        lines.append(
            f"|{cell(c.get('case'))}|{cell(c.get('turn'))}|{c['purpose']}|{toolset(c)}|{cell(c['prompt_tokens'])}"
            f"|{cell(c['completion_tokens'])}|{cell(c['cached_tokens'])}|{metrics}|{cell(c['ttft_ms'])}"
            f"|{c['total_ms']}|{cell(c['host'])}|"
        )
    return "\n".join(lines) + "\n"


def build_result(run: str, cases: list[str], calls: list[dict], metrics_reachable: bool) -> dict:
    return {
        "run": run,
        "finished_at": datetime.now(JST).isoformat(timespec="seconds"),
        "cases": cases,
        "metrics_reachable": metrics_reachable,
        "total": aggregate(calls),
        "by_purpose": group_by_purpose(calls),
        "hosts": hosts_by_case(calls),
        "calls": calls,
    }


async def main_async(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids", default=",".join(DEFAULT_IDS))
    parser.add_argument("--cases", default=str(ROOT / "eval/dialogue/cases.jsonl"))
    parser.add_argument("--run-name", default=datetime.now(JST).strftime("%Y%m%d-%H%M%S"))
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args(argv)
    if Path(args.run_name).name != args.run_name or args.timeout <= 0:
        parser.error("run-name はファイル名、timeout は正数")
    wanted = args.ids.split(",")
    by_id = {c["id"]: c for c in load_cases(Path(args.cases))}
    missing = [i for i in wanted if i not in by_id]
    if missing:
        parser.error("台本に無い id: " + ",".join(missing))
    import httpx

    from app.core.settings import get_settings
    from app.core.startup import init_knowledge_store, init_planning_data, set_repos
    from app.crud.repos_memory import MemoryRepos
    from app.main import create_app

    settings = get_settings()
    init_knowledge_store(settings)
    init_planning_data(settings)
    case_ref = {"case": None, "turn": 0}
    calls = install_probe(case_ref)
    metrics_reachable = read_prefix_metrics(settings.vllm_base_url) is not None
    try:
        for case_id in wanted:
            case_ref.update(case=case_id, turn=0)
            repos = MemoryRepos()
            set_repos(repos)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=create_app()), base_url="https://testserver"
            ) as client:
                await run_case(
                    client,
                    repos,
                    by_id[case_id],
                    1,
                    args.timeout,
                    turn_observer=lambda index, turn: case_ref.update(turn=index),
                )
    finally:
        set_repos(None)
    result = build_result(args.run_name, wanted, calls, metrics_reachable)
    out = ROOT / "eval/results"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"usage-{args.run_name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / f"usage-{args.run_name}.md").write_text(to_markdown(result), encoding="utf-8")
    print(to_markdown(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main_async()))
