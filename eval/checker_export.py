"""答えの照合（検査器）の成績表のために、人が正誤を付ける文の一覧を書き出す。

    python eval/checker_export.py eval/e2e_results/<run> [<run> ...] -o labels.jsonl [--passed-limit 100]

評価の結果（transcripts.jsonl）から、照合が落とした・直した文（flagged）と、通した文（passed）を、
根拠（ツール結果の該当部分）と一緒に書き出す。出力は拡張子で形式が決まる（.jsonl または .csv）。
人が `label` に次の値を入れ、checker_score.py に渡す。

- flagged の文: `correct`（落とした・直したのは妥当）／`wrong`（正しい文を落とした・直した）
- passed の文: `ok`（根拠がある）／`missed`（根拠が無いのに通した）

照合の記録（check_trace）が無い古い結果は、現行の照合を同じ入力でもう一度流して作る（source は recomputed。
県・履歴は使わないので、実際の照合と少し違うことがある）。LLM は呼ばない。
"""

from __future__ import annotations

import argparse
import csv
import difflib
import json
import random
import re
import sys
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVAL_DIR.parent / "backend"
for _p in (EVAL_DIR, BACKEND_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import harness as H

FLAGGED_LABELS = ("correct", "wrong")
PASSED_LABELS = ("ok", "missed")
CSV_FIELDS = (
    "id",
    "kind",
    "label",
    "note",
    "run",
    "question_id",
    "repeat",
    "source",
    "violation_kind",
    "span",
    "sentence",
    "outcome",
    "final_text",
    "evidence",
    "weight",
)
EVIDENCE_WINDOW = 120
EVIDENCE_COUNT = 3


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def _bigrams(text: str) -> set[str]:
    t = re.sub(r"\s+", "", _norm(text))
    return {t[i : i + 2] for i in range(len(t) - 1)}


def evidence_for(sentence: str, span: str, tool_texts: Sequence[tuple[str, str]]) -> list[dict[str, str]]:
    """ツール結果から、文の根拠になりうる部分を取り出す。span がそのまま在ればその前後、無ければ字面の近い所。"""
    out: list[dict[str, str]] = []
    nspan = _norm(span).strip() if span else ""
    for tool, text in tool_texts:
        ntext = _norm(text)
        at = ntext.find(nspan) if nspan else -1
        if at >= 0:
            out.append({"tool": tool, "text": text[max(0, at - EVIDENCE_WINDOW) : at + len(nspan) + EVIDENCE_WINDOW]})
    if len(out) >= EVIDENCE_COUNT:
        return out[:EVIDENCE_COUNT]
    want = _bigrams(sentence)
    scored: list[tuple[float, str, str]] = []
    for tool, text in tool_texts:
        for start in range(0, max(len(text), 1), EVIDENCE_WINDOW):
            chunk = text[start : start + EVIDENCE_WINDOW * 2]
            if not chunk.strip():
                continue
            have = _bigrams(chunk)
            if want and have:
                scored.append((len(want & have) / len(want), tool, chunk))
    scored.sort(key=lambda x: -x[0])
    for score, tool, chunk in scored:
        if len(out) >= EVIDENCE_COUNT or score <= 0:
            break
        if all(chunk[:40] not in e["text"] for e in out):
            out.append({"tool": tool, "text": chunk})
    return out


def tool_texts_of(transcript: dict) -> list[tuple[str, str]]:
    return [(c.get("tool") or "?", c["result_text"]) for c in transcript.get("tool_calls", []) if c.get("result_text")]


def recompute_trace(transcript: dict) -> list[dict]:
    """照合の記録が無い結果のために、現行の照合を同じ入力でもう一度流す（LLM は呼ばない）。"""
    from app.catalog.activity_store import get_planning_data
    from app.core.settings import get_settings
    from app.usecases.answer_check import (
        check_turn_answer,
        fact_name_groups,
        known_place_names,
        split_sentences,
    )
    from app.usecases.chat_turn.sources import turn_sources

    settings = get_settings()
    data = get_planning_data(settings)
    text = transcript.get("streamed_answer") or transcript.get("answer") or ""
    question = transcript["question"]
    sources = turn_sources(
        [t for _, t in tool_texts_of(transcript)], question, [{"role": "user", "content": question}], settings
    )
    sources.name_text = known_place_names(data)
    check = check_turn_answer(text, sources, name_groups=fact_name_groups(data), skip=settings.answer_check_skip_groups)
    return [
        {
            "input": text,
            "output": transcript.get("answer", ""),
            "fixes": [],
            "check": {
                "text": text,
                "sentences": split_sentences(text),
                "violations": [{"kind": v.kind, "span": v.span, "sentence": v.sentence} for v in check.violations],
                "skipped": [],
            },
        }
    ]


def changed_sentences(before: str, after: str) -> list[tuple[str, str]]:
    """直す前後の本文を文に分け、変わった文の（前, 後）を返す。後が空なら落とした文。"""
    from app.usecases.answer_check import split_sentences

    a, b = split_sentences(before), split_sentences(after)
    out: list[tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        old, new = a[i1:i2], b[j1:j2]
        for k, s in enumerate(old):
            out.append((s, new[k] if k < len(new) else ""))
    return out


def records_for(transcript: dict, run: str) -> tuple[list[dict], list[dict]]:
    """1 つの transcript から（落とした・直した文, 通した文）の記録を作る。"""
    entries = transcript.get("check_trace")
    source = "trace"
    if entries is None:
        entries, source = recompute_trace(transcript), "recomputed"
    tools = tool_texts_of(transcript)
    flagged: list[dict] = []
    passed: list[dict] = []
    base = {"run": run, "question_id": transcript["id"], "repeat": transcript.get("repeat", 1), "source": source}
    for n, entry in enumerate(entries):
        final = entry.get("output", "")
        check = entry.get("check") or {}
        sentences = check.get("sentences", [])
        bad: dict[int, list[dict]] = {}
        for v in check.get("violations", []):
            bad.setdefault(v["sentence"], []).append(v)
        for i, vs in bad.items():
            if i >= len(sentences):
                continue
            s = sentences[i]
            span = vs[0]["span"]
            flagged.append(
                {
                    **base,
                    "id": f"{run}:{transcript['id']}:r{base['repeat']}:t{n}:s{i}",
                    "kind": "flagged",
                    "label": "",
                    "note": "",
                    "violation_kind": "+".join(sorted({v["kind"] for v in vs})),
                    "span": span,
                    "sentence": s.strip(),
                    "outcome": "kept" if s.strip() in final else "changed_or_removed",
                    "final_text": final,
                    "evidence": evidence_for(s, span, tools),
                    "weight": 1.0,
                }
            )
        skipped_idx = {v["sentence"] for v in check.get("skipped", [])}
        for i, s in enumerate(sentences):
            if i in bad or i in skipped_idx or not s.strip():
                continue
            passed.append(
                {
                    **base,
                    "id": f"{run}:{transcript['id']}:r{base['repeat']}:t{n}:s{i}",
                    "kind": "passed",
                    "label": "",
                    "note": "",
                    "violation_kind": "",
                    "span": "",
                    "sentence": s.strip(),
                    "outcome": "kept" if s.strip() in final else "changed_or_removed",
                    "final_text": final,
                    "evidence": evidence_for(s, "", tools),
                    "weight": 1.0,
                }
            )
        for k, fix in enumerate(entry.get("fixes", [])):
            if not fix.get("applied"):
                continue
            for j, (old, new) in enumerate(changed_sentences(fix["before"], fix["after"])):
                flagged.append(
                    {
                        **base,
                        "id": f"{run}:{transcript['id']}:r{base['repeat']}:t{n}:f{k}.{j}",
                        "kind": "flagged",
                        "label": "",
                        "note": "",
                        "violation_kind": f"fix:{fix['group']}",
                        "span": new.strip(),
                        "sentence": old.strip(),
                        "outcome": "changed_or_removed" if not new.strip() else "rewritten",
                        "final_text": final,
                        "evidence": evidence_for(old, "", tools),
                        "weight": 1.0,
                    }
                )
    return flagged, passed


def build_records(
    run_dirs: Sequence[Path], *, passed_limit: int | None, flagged_limit: int | None, seed: int
) -> list[dict]:
    flagged: list[dict] = []
    passed: list[dict] = []
    for run_dir in run_dirs:
        for t in H.read_jsonl(run_dir / "transcripts.jsonl"):
            f, p = records_for(t, run_dir.name)
            flagged += f
            passed += p
    rng = random.Random(seed)
    for pool, limit in ((flagged, flagged_limit), (passed, passed_limit)):
        total = len(pool)
        if limit is not None and total > limit:
            rng.shuffle(pool)
            del pool[limit:]
            for r in pool:
                r["weight"] = total / limit
    return flagged + passed


def write_records(path: Path, records: Sequence[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".csv":
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            w.writeheader()
            for r in records:
                row = {k: r.get(k, "") for k in CSV_FIELDS}
                row["evidence"] = " ||| ".join(f"[{e['tool']}] {e['text']}" for e in r["evidence"])
                w.writerow(row)
    else:
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")


def read_records(path: Path) -> list[dict[str, Any]]:
    """書き出した一覧（ラベル入り）を読む。"""
    if path.suffix == ".csv":
        with path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            r["weight"] = float(r.get("weight") or 1.0)
        return rows
    return H.read_jsonl(path)


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="照合の成績表のための、正誤を付ける文の一覧を書き出す")
    p.add_argument("runs", nargs="+", type=Path, help="結果のディレクトリ（transcripts.jsonl があるもの）")
    p.add_argument("-o", "--out", type=Path, required=True, help="出力先（.jsonl か .csv）")
    p.add_argument("--passed-limit", type=int, default=100, help="通した文から無作為に選ぶ件数（既定 100。0 で全部）")
    p.add_argument("--flagged-limit", type=int, default=0, help="落とした文から選ぶ件数（既定 0 = 全部）")
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args(argv)
    for d in args.runs:
        if not (d / "transcripts.jsonl").exists():
            print(f"transcripts.jsonl が無い: {d}", file=sys.stderr)
            return 2
    records = build_records(
        args.runs,
        passed_limit=args.passed_limit or None,
        flagged_limit=args.flagged_limit or None,
        seed=args.seed,
    )
    write_records(args.out, records)
    n_flagged = sum(r["kind"] == "flagged" for r in records)
    print(f"{args.out} に {len(records)} 件（落とした・直した {n_flagged}、通した {len(records) - n_flagged}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
