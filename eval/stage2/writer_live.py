"""問いを選び言う LLM（question_writer）を実際のモデルで試す。sim_intake の B41 で候補が出た場面を集め、
日英で choose_and_phrase を呼び、採用率・落ちた理由・言い方の種類・選び直しを数える。
Run (docker, vLLM): python eval/stage2/writer_live.py --run-name writer --n 240"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_intake as si

from app.core.settings import get_settings
from app.schemas.plan import PlanState
from app.usecases.backends.llm_pool import build_writer_llm
from app.usecases.dialogue import question_writer as qw
from app.usecases.planning.run.engine import plan


def scenes(people):
    out = []
    for person in people:
        st = PlanState(
            intake=True, asked=["voi", "agentq"], previous_activities=person.get("previous_activities") or []
        )
        now = si.now_for(date.fromisoformat(person["visit_date"]))
        weather = si.weather_for(person) if hasattr(si, "weather_for") else None
        p = plan(st, now, weather, data=si.D, lang="ja")
        for _ in range(30):
            if not p.status.startswith("need_"):
                break
            if p.question and p.question.candidate_id:
                prev_state, act = last
                en = plan(prev_state, now, weather, act, data=si.D, lang="en")
                out.append((person["id"], p, en if en.question and en.question.candidate_id else None))
                break
            act = si.answer(p, person, "B41")
            last = (p.plan_state.model_copy(deep=True), act)
            p = plan(p.plan_state, now, weather, act, data=si.D, lang="ja")
    return out


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-name", required=True)
    ap.add_argument("--n", type=int, default=240)
    a = ap.parse_args()
    settings = get_settings()
    llm = build_writer_llm(settings)
    found = scenes(si.personas(a.n))
    rows = []
    for pid, ja, en in found:
        for lang, p in (("ja", ja), ("en", en)):
            if p is None:
                continue
            t0 = time.monotonic()
            r = await qw.choose_and_phrase(
                p.model_copy(deep=True),
                llm,
                lang,
                timeout=settings.question_writer_timeout_s,
                temperature=settings.question_writer_temperature,
                data=si.D,
            )
            rows.append(
                dict(
                    persona=pid,
                    lang=lang,
                    offered=[c.id for c in p.question_candidates],
                    fallback=p.question.candidate_id,
                    chosen=r.id,
                    by=r.by,
                    reason=r.reason,
                    text=r.text,
                    code=p.question_candidates[
                        [c.id for c in p.question_candidates].index(p.question.candidate_id)
                    ].text,
                    ms=int((time.monotonic() - t0) * 1000),
                )
            )
    out = Path(__file__).resolve().parent / "results" / "writer_live" / a.run_name
    out.mkdir(parents=True, exist_ok=True)
    (out / "rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    lines = [
        f"# 問いの書き手（実モデル {settings.vllm_model}、温度 {settings.question_writer_temperature}）",
        "",
    ]
    for lang in ("ja", "en"):
        rs = [r for r in rows if r["lang"] == lang]
        if not rs:
            continue
        acc = [r for r in rs if r["by"] == "llm"]
        ms = sorted(r["ms"] for r in rs)
        lines += [
            f"## {lang}",
            "",
            f"- 場面 {len(rs)}、LLM の文を採用 {len(acc)}（{len(acc) / len(rs):.0%}）、落ちた理由 {dict(Counter(r['reason'] for r in rs if r['by'] == 'fallback'))}",
            f"- 選び直し（コードの第一候補と違う候補）{sum(1 for r in acc if r['chosen'] and r['chosen'] != r['fallback'])}、「今組む」{sum(1 for r in acc if r['chosen'] is None)}",
            f"- 候補の数 {dict(Counter(len(r['offered']) for r in rs))}、選ばれた候補 {dict(Counter((r['chosen'] or 'none').split(':')[0] for r in acc))}",
            f"- 文の種類 {len({r['text'] for r in acc})}/{len(acc)}（コードの文 {len({r['code'] for r in rs})}/{len(rs)}）、時間 中央値 {ms[len(ms) // 2]}ms・最大 {ms[-1]}ms",
            "",
        ]
        lines += ["| 候補 | コードの文 | エージェントの文 |", "|---|---|---|"]
        seen = set()
        for r in acc:
            k = (r["chosen"] or "none").split(":")[0]
            if k in seen:
                continue
            seen.add(k)
            lines.append(f"| {k} | {r['code']} | {r['text']} |")
        lines.append("")
    (out / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


asyncio.run(main())
