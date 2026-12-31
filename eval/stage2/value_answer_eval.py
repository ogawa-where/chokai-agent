"""Evaluate the production pending-values guard → keywords → classifier pipeline."""

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT / "backend", ROOT / "backend/tests"):
    sys.path.insert(0, str(path))

from value_keyword_eval import metrics

from app.core.settings import get_settings
from app.usecases.answers.value_answer import classify_values_answer
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read.value_mentions import value_mentions
from app.usecases.planning.run.pending_answers import pending_values_action, pending_values_answer_guard


def score(rows, key):
    result = {}
    for polarity in ("like", "dislike"):
        counts = dict(tp=0, fp=0, fn=0)
        for row in rows:
            gold = {tuple(x) for x in row["gold"] if x[1] == polarity}
            optional = {tuple(x) for x in row["optional"] if x[1] == polarity}
            predicted = {tuple(x) for x in row[key] if x[1] == polarity}
            counts["tp"] += len(gold & predicted)
            counts["fp"] += len(predicted - gold - optional)
            counts["fn"] += len(gold - predicted)
        result[polarity] = metrics(counts)
    return result


def group(id):
    if id.startswith("V") and id[1:].isdigit():
        return "V001–V020" if int(id[1:]) <= 20 else "V021–V084"
    return "".join(c for c in id if not c.isdigit()).rstrip("-") or id


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", default=str(ROOT / "eval/stage2/value_set.jsonl"))
    parser.add_argument("--run-name", default=datetime.now().strftime("%Y%m%d-%H%M"))
    parser.add_argument("--no-llm", action="store_true")
    args = parser.parse_args()
    if Path(args.run_name).name != args.run_name:
        parser.error("run-name must be a filename component")
    llm = None
    if not args.no_llm:
        from app.usecases.chat_turn import build_llm

        llm = build_llm(get_settings())
    # Use the actual production values payload rather than a synthetic question.
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    shown = await run_plan_day(
        PlanDayArgs(), PlanTurn(user_text="鳥海山に行きたい", intake_questions=True, offer_options=True)
    )
    rows = []
    for line in Path(args.set).read_text().splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if "values" not in item.get("gold", {}):
            continue
        turn = PlanTurn(plan_payload=shown, user_text=item["text"], lang=item.get("lang", "ja"))
        guard = pending_values_answer_guard(turn)
        action = pending_values_action(turn) if guard else None
        keyword = ([], [])
        if action is not None:
            keyword = (
                [] if action.value == "omakase" else action.value.split(","),
                value_mentions(turn.user_text, turn.lang, broad=True)[1],
            )
        predicted = keyword
        source = "guard_fallthrough" if not guard else "keyword" if action else "miss"
        if guard and action is None and llm is not None:
            classified = await classify_values_answer(llm, turn.user_text, turn.lang)
            if classified and classified[0]:
                predicted, source = classified, "classifier"
        pairs = lambda values: [[v, p] for p, vs in zip(("like", "dislike"), values) for v in vs]
        rows.append(
            dict(
                id=item["id"],
                text=item["text"],
                group=group(item["id"]),
                source=source,
                gold=item["gold"]["values"],
                optional=item.get("optional", {}).get("values", []),
                predicted=pairs(predicted),
                keyword=pairs(keyword),
            )
        )

    def report(subset):
        return dict(
            items=len(subset),
            guard_fallthrough=sum(r["source"] == "guard_fallthrough" for r in subset),
            overall=score(subset, "predicted"),
            keyword_only=score(subset, "keyword"),
        )

    result = dict(
        no_llm=args.no_llm,
        **report(rows),
        by_prefix={g: report([r for r in rows if r["group"] == g]) for g in sorted({r["group"] for r in rows})},
    )
    dest = ROOT / "eval/stage2/results/value_answer" / args.run_name
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "raw.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (dest / "metrics.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
