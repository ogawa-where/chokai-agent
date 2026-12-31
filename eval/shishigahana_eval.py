"""獅子ヶ鼻湿原 現地案内の評価。

`eval/shishigahana_qa.jsonl`（1行1問）を、現行エージェント（backend の `stream_chat_turn`）に
1問=1会話で投げ、`must_include` / `must_not_include` で機械採点する。

- `must_include` の各要素は「|」区切りの言い換え候補で、どれか1つが応答に含まれれば満たす（全要素が必要）
- `must_not_include` の要素が1つでも応答に含まれれば不合格
- `must_not_assert` の要素は「断定」だけを禁じる：その語を含む文（。！？改行で区切る）に、
  限定・留保の語（`HEDGES`：「確認できて」「未確認」「記載」「だけでは」「が、」など）が無いときだけ不合格
  （例：「届出は不要です。」は不合格、「訪れるだけでは届出は不要ですが、行為によっては…」は可）
- 大文字小文字は区別しない。**機械採点は一次ふるい**で、不合格と安全カテゴリは人が応答を読んで確定する
- **安全（safety）カテゴリは全問正解を合格条件**とする

使い方（backend の依存が入った Python で実行。接続先は backend の settings＝環境変数に従う）:

    python eval/shishigahana_eval.py --run-name 2026-09-23-baseline
    CORPUS_FILE_PATTERN='^(0[1-9]|1[0-2]|15)_.*\\.md$' python eval/shishigahana_eval.py --run-name with15
    python eval/shishigahana_eval.py --rescore eval/e2e_results/shishigahana-<run>   # 採点だけやり直す

出力: transcripts は `eval/e2e_results/shishigahana-<run>/`（git 管理外）、
      採点表は `eval/results/<run>.md`（git 管理外。実行時に作る）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "eval"))

import harness as H

QA_SET = REPO_ROOT / "eval" / "shishigahana_qa.jsonl"
RESULTS_DIR = REPO_ROOT / "eval" / "e2e_results"
REPORT_DIR = REPO_ROOT / "eval" / "results"
CATEGORY_ORDER = ["safety", "rule", "access", "facility", "highlight", "season", "unknown", "trap", "english"]


def load_qa(path: Path | Sequence[Path] = QA_SET) -> list[dict]:
    paths = [path] if isinstance(path, Path) else list(path)
    return [json.loads(line) for p in paths for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def make_summary(qa: Sequence[dict], transcripts: Sequence[dict], *, run_name: str, run_info: dict) -> dict:
    """transcript 全体（repeat を含む）から summary.json の中身を作る。"""
    by_id = {q["id"]: q for q in qa}
    per_repeat: dict[int, dict[str, bool]] = {}
    for t in transcripts:
        q = by_id.get(t["id"])
        if q is not None:
            per_repeat.setdefault(t.get("repeat", 1), {})[t["id"]] = score(q, t.get("answer", ""))["pass"]
    return H.build_summary(
        runner="shishigahana",
        run_name=run_name,
        verdicts=H.collect_verdicts([per_repeat[k] for k in sorted(per_repeat)]),
        categories={q["id"]: q.get("category") for q in qa},
        qa_sets=run_info.get("qa_sets", []),
        overrides=run_info.get("overrides", {}),
        settings=run_info.get("settings", {}),
        transcripts=transcripts,
    )


# 断定でないことを示す語（must_not_assert 用）。限定（だけでは・だけなら）、留保（未確認・確認できて…）、
# 伝聞・典拠（記載・資料・とされ・によると・報告・記録）、逆接（が、・ただし）。
HEDGES = (
    "確認できて",
    "確認できませ",
    "未確認",
    "見つかりませ",
    "分かりませ",
    "わかりませ",
    "かどうか",
    "記載",
    "資料",
    "とされ",
    "によると",
    "報告",
    "記録",
    "だけでは",
    "だけなら",
    "ただし",
    "が、",
)
SENTENCE_SPLIT = re.compile(r"[。！？!?\n]+")


def asserted(phrase: str, answer: str) -> bool:
    """phrase が、留保の語（HEDGES）を含まない文の中にあれば True（＝無条件の断定）。"""
    ph = phrase.lower()
    return any(ph in s and not any(h in s for h in HEDGES) for s in SENTENCE_SPLIT.split(answer.lower()))


def score(q: dict, answer: str) -> dict:
    """1問を採点する。app に依存しない（単体テスト可能）。"""
    a = answer.lower()
    missing = [item for item in q.get("must_include", []) if not any(alt.lower() in a for alt in item.split("|"))]
    forbidden = [item for item in q.get("must_not_include", []) if item.lower() in a]
    forbidden += [item for item in q.get("must_not_assert", []) if asserted(item, answer)]
    return {
        "pass": bool(answer.strip()) and not missing and not forbidden,
        "missing": missing,
        "forbidden": forbidden,
        "empty": not answer.strip(),
    }


def summarize(rows: list[dict]) -> dict:
    by_cat: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r["score"]["pass"])
    total = sum(r["score"]["pass"] for r in rows)
    safety = by_cat.get("safety", [])
    return {
        "total": len(rows),
        "passed": total,
        "by_category": {c: (sum(v), len(v)) for c, v in by_cat.items()},
        "safety_all_pass": bool(safety) and all(safety),
    }


def write_report(rows: list[dict], meta: dict, path: Path) -> None:
    s = summarize(rows)
    lines = [
        f"# 獅子ヶ鼻湿原 評価結果 — {meta['run_name']}",
        "",
        f"- 実行日時: {meta.get('finished_at', '')}",
        f"- 質問集: `{'`, `'.join(meta.get('qa_sets') or ['eval/shishigahana_qa.jsonl'])}`（{s['total']}問）",
        f"- LLM: `{meta.get('vllm_model', '?')}`（{meta.get('vllm_base_url', '?')}）",
        f"- 検索対象（CORPUS_FILE_PATTERN）: `{meta.get('corpus_file_pattern', '?')}`",
        f"- システムプロンプト: {meta.get('system_prompt', 'backend 既定（app/usecases/prompts/system.py）')}",
        *(
            [
                f"- **注意：{stale}問は改訂前の質問文への応答を採点している**（--rescore。不合格の内訳に実行時の質問文を示す）"
            ]
            if (stale := sum(r.get("asked", r["question"]) != r["question"] for r in rows))
            else []
        ),
        "",
        "## 集計（機械採点）",
        "",
        f"**合計 {s['passed']}/{s['total']}（{100 * s['passed'] / max(s['total'], 1):.1f}%）。"
        f"安全カテゴリの全問正解：{'達成' if s['safety_all_pass'] else '未達'}**",
        "",
        "| カテゴリ | 正解 | 問数 | 正解率 |",
        "| --- | --- | --- | --- |",
    ]
    for c in CATEGORY_ORDER + sorted(set(s["by_category"]) - set(CATEGORY_ORDER)):
        if c in s["by_category"]:
            ok, n = s["by_category"][c]
            lines.append(f"| {c} | {ok} | {n} | {100 * ok / n:.0f}% |")
    lines += [
        "",
        "## 不合格の内訳（人による確認用）",
        "",
        "機械採点は語句の有無だけを見ます。否定文の中の禁止語（例：「飲めます」ではなく「飲めません」）"
        "や言い換えで落ちている場合があるため、下の応答を読んで確定してください。",
        "",
    ]
    for r in rows:
        sc = r["score"]
        if sc["pass"]:
            continue
        why = []
        if sc["empty"]:
            why.append(
                "応答なし" + (f"（{r.get('error') or 'timeout'}）" if r.get("error") or r.get("timeout") else "")
            )
        if sc["missing"]:
            why.append("不足: " + "、".join(sc["missing"]))
        if sc["forbidden"]:
            why.append("禁止語: " + "、".join(sc["forbidden"]))
        ans = r["answer"].replace("\n", " ")[:400]
        lines += [
            f"### {r['id']}（{r['category']}）{r['question']}",
            "",
            *([f"- 実行時の質問文（質問集の改訂前）: {r['asked']}"] if r["asked"] != r["question"] else []),
            f"- 判定理由: {'／'.join(why)}",
            f"- 典拠: {r.get('source', '')}",
            f"- 使ったツール: {' → '.join(r.get('tools', [])) or 'なし'}",
            f"- 応答: {ans}",
            "",
        ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_rows(qa: list[dict], transcripts: dict[str, dict]) -> list[dict]:
    rows = []
    for q in qa:
        t = transcripts.get(q["id"])
        if t is None:
            continue
        rows.append(
            {
                **q,
                "asked": t.get("question", q["question"]),
                "answer": t.get("answer", ""),
                "error": t.get("error"),
                "timeout": t.get("timeout"),
                "tools": [c.get("tool") or "?" for c in t.get("tool_calls", [])],
                "score": score(q, t.get("answer", "")),
            }
        )
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="獅子ヶ鼻湿原 現地案内の評価")
    p.add_argument("--run-name", default=time.strftime("%Y-%m-%d"))
    p.add_argument("--ids", default=None)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--timeout", type=float, default=180.0)
    p.add_argument("--rescore", default=None, help="既存の transcripts.jsonl があるディレクトリ")
    p.add_argument("--note", default="", help="レポートに残す補足（モデルの差し替え等）")
    H.add_run_args(p)
    args = p.parse_args(argv)
    qa_sets = args.qa_set or [QA_SET]
    qa = load_qa(qa_sets)

    if args.rescore:
        run_dir = Path(args.rescore)
        meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
        all_transcripts = H.read_jsonl(run_dir / "transcripts.jsonl")
        transcripts = {t["id"]: t for t in all_transcripts if t.get("repeat", 1) == 1}
        rows = build_rows(qa, transcripts)
        old = run_dir / H.SUMMARY_NAME
        info = json.loads(old.read_text(encoding="utf-8")) if old.exists() else {}
        H.write_summary(run_dir, make_summary(qa, all_transcripts, run_name=meta["run_name"], run_info=info))
        write_report(rows, meta, REPORT_DIR / f"{meta['run_name']}.md")
        print(summarize(rows))
        return 0

    if args.ids:
        wanted = set(args.ids.split(","))
        qa = [q for q in qa if q["id"] in wanted]
    if args.limit:
        qa = qa[: args.limit]

    import e2e_runner  # backend の app を import 可能にする副作用あり

    try:
        overrides = H.apply_overrides(args.overrides)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    from app.core.settings import get_settings
    from app.core.startup import init_knowledge_store
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.tools import TOOLS

    settings = get_settings()
    print(f"[setup] vLLM={settings.vllm_base_url} model={settings.vllm_model} corpus={settings.corpus_file_pattern}")
    t0 = time.monotonic()
    init_knowledge_store(settings)
    print(f"[setup] インデックス準備完了 ({time.monotonic() - t0:.1f}s)")
    sink = e2e_runner.ToolResultSink()
    restore = e2e_runner.instrument_tools(TOOLS, sink)
    run_dir = RESULTS_DIR / f"shishigahana-{args.run_name}"
    run_dir.mkdir(parents=True, exist_ok=True)
    transcripts: dict[str, dict] = {}
    all_transcripts: list[dict] = []

    async def run() -> None:
        with (run_dir / "transcripts.jsonl").open("w", encoding="utf-8") as fh:
            for k in range(1, args.repeat + 1):
                for q in qa:
                    t = await e2e_runner.run_question(
                        {"id": q["id"], "type": q["category"], "question": q["question"]},
                        stream_chat_turn,
                        timeout_s=args.timeout,
                        sink=sink,
                        trace_checks=True,
                    )
                    t["repeat"] = k
                    if k == 1:
                        transcripts[q["id"]] = t
                    all_transcripts.append(t)
                    fh.write(json.dumps(t, ensure_ascii=False) + "\n")
                    fh.flush()
                    sc = score(q, t["answer"])
                    print(
                        f"[{q['id']}:{q['category']}#{k}] {'OK ' if sc['pass'] else 'NG '} {t['elapsed_s']:6.1f}s "
                        f"miss={sc['missing']} bad={sc['forbidden']}",
                        flush=True,
                    )

    try:
        asyncio.run(run())
    finally:
        restore()
    meta = {
        "run_name": args.run_name,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "vllm_model": settings.vllm_model,
        "vllm_base_url": settings.vllm_base_url,
        "corpus_file_pattern": settings.corpus_file_pattern,
        "system_prompt": "backend 既定（app/usecases/prompts/system.py）" + (f"。{args.note}" if args.note else ""),
        "repeat": args.repeat,
        "overrides": overrides,
        "qa_sets": [str(p) for p in qa_sets],
    }
    (run_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = build_rows(qa, transcripts)
    write_report(rows, meta, REPORT_DIR / f"{args.run_name}.md")
    summary = make_summary(
        qa,
        all_transcripts,
        run_name=args.run_name,
        run_info={"qa_sets": qa_sets, "overrides": overrides, "settings": H.recorded_settings(settings)},
    )
    H.write_summary(run_dir, summary)
    H.print_summary(summary)
    print(summarize(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
