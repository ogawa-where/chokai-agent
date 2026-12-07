"""E1': 自由文からの取り出し（plan_day の引数）の正確さ（docs/21 §6.5・§9.2）。

アプリと同じ呼び方で LLM を1回呼ぶ（chat_turn のグラフの最初の1手と同じ）:
  システムプロンプト（＋plan_state があれば「現在のプラン」）＋会話 → ツール4つを bind・tool_choice=required
そのツール呼び出しの plan_day の引数を
  before: LLM の引数そのまま（日付は date_text をコードが解いた値）
  after : コードの照合（plan_day.apply_args：evidence の照合・否定の語・逆向きはチップ・safety_mentions）を通して
          状態が実際に変わった値（チップにしたものは「扱った」として数える）
で、正解（extraction_set.jsonl の gold）と比べ、項目ごとの適合率・再現率、作り話の件数を出す。

vLLM にはホストから届かないので、backend のイメージでコンテナのネットワークから実行する:

    docker run --rm --network chokai-agent_default --user "$(id -u):$(id -g)" \\
      -v "$PWD":/repo -w /repo -e PYTHONPATH=/repo/backend:/repo/backend/tests \\
      -e VLLM_BASE_URL=http://vllm:8000/v1 -e HOME=/tmp \\
      chokai-backend:local python eval/stage2/extraction_eval.py [--ids I001,F001] [--run-name NAME]

結果: eval/stage2/results/extraction/<run-name>/{raw.jsonl,metrics.json}

体験価値（計画32。gold に `values` がある項目だけを採点する。V001〜V020）:
  before: plan_day の引数 values（value, like/dislike）そのまま
  after : apply_args（キーワード value_mentions ∪ evidence を照合した LLM の values）のあとに state.values の平均が
          上がった＝like、下がった＝dislike（chosen_values に入った価値も like）
  作り話: evidence が発話に無い values の項目（before）と、そのうち状態に入ったもの（after）。ほかの項目の作り話の数には足さない
`lang` のある項目（en）は apply_args に lang を渡す。最初の発話（prior が無い）は explicit_values（会話の最初の問いと同じ）。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import date as Date
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (REPO / "backend", REPO / "backend" / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

SET = Path(__file__).resolve().parent / "extraction_set.jsonl"
OUT = Path(__file__).resolve().parent / "results" / "extraction"

COND_FIELDS = ("party_size", "youngest", "has_75plus", "has_car", "pets", "wheelchair", "effort")
FIELDS = ("date", *COND_FIELDS, "weather_mode", "area_hint")
CHILD = {"preschool", "elementary_low", "elementary_high", "junior_high_plus"}


# ---------------------------------------------------------------------------
# 状態の組み立て（prior）
# ---------------------------------------------------------------------------


def build_state(prior: dict | None):
    from app.schemas.plan import Interest, PlanState

    st = PlanState()
    if not prior:
        return st
    if prior.get("date"):
        st.conditions.visit_date.value = Date.fromisoformat(prior["date"])
        st.conditions.visit_date.status = "confirmed"
    for k, v in (prior.get("conds") or {}).items():
        c = getattr(st.conditions, k)
        c.value, c.status = v, "confirmed"
    for tag, kind in (prior.get("interests") or {}).items():
        status = "confirmed" if kind.endswith("confirmed") else "inferred"
        st.interests[tag] = Interest(mean=2.0, n=2.0 if status == "confirmed" else 1.0, status=status)
    return st


# ---------------------------------------------------------------------------
# 取り出した値（before / after）
# ---------------------------------------------------------------------------


def before_values(args, today: Date) -> dict:
    from app.usecases.planning.core.dates import parse_date_text

    out: dict = {}
    if args is None:
        return out
    if args.date_text:
        out["date"] = (parse_date_text(args.date_text, today) or "unparsed")
    for k in COND_FIELDS:
        a = getattr(args, k)
        if a is not None:
            out[k] = a.value
    if args.weather_mode is not None:
        out["weather_mode"] = args.weather_mode.value
    if args.area_hint is not None:
        out["area_hint"] = args.area_hint.value
    pairs = {(c.tag, "like" if c.direction == "like" else "neg") for c in args.interest_changes}
    pairs |= {(a.tag, "neg") for a in args.avoid}
    out["interests"] = pairs
    out["values"] = {(v.value, v.direction) for v in args.values}
    return out


def after_values(prior_state, applied, data) -> dict:
    out: dict = {}
    if applied is None:
        out["interests"] = set()
        out["values"] = set()
        return out
    st = applied.state
    a0, a1 = prior_state.conditions.visit_date, st.conditions.visit_date
    if a1.value is not None and (a1.value != a0.value or a1.status != a0.status):
        out["date"] = a1.value
    for k in COND_FIELDS:
        c0, c1 = getattr(prior_state.conditions, k), getattr(st.conditions, k)
        if c1.value != c0.value or c1.status != c0.status:
            out[k] = c1.value
    if st.weather_mode != prior_state.weather_mode:
        out["weather_mode"] = st.weather_mode
    if st.excluded_areas != prior_state.excluded_areas:
        left = [a for a in data.areas if a not in st.excluded_areas]
        if len(left) == 1:
            out["area_hint"] = left[0]
    pairs = set()
    for tag, i1 in st.interests.items():
        i0 = prior_state.interests.get(tag)
        m0, av0 = (i0.mean, i0.avoid) if i0 else (0.0, False)
        if i1.avoid and not av0:
            pairs.add((tag, "neg"))
        elif i1.mean > m0 + 1e-9:
            pairs.add((tag, "like"))
        elif i1.mean < m0 - 1e-9:
            pairs.add((tag, "neg"))
    for ch in applied.chips:  # confirmed を逆向きに動かす提案はチップにした＝扱った
        if ch.id.startswith("avoid:"):
            pairs.add((ch.id[6:], "neg"))
        elif ch.id.startswith("more:"):
            pairs.add((ch.id[5:], "like"))
    out["interests"] = pairs
    vals = set()
    for v, i1 in st.values.items():
        i0 = prior_state.values.get(v)
        m0, n0 = (i0.mean, i0.n) if i0 else (0.0, 0.0)
        if i1.mean > m0 + 1e-9 or (i1.n > n0 + 1e-9 and abs(i1.mean - m0) <= 1e-9 and i1.mean > 0):
            vals.add((v, "like"))
        elif i1.mean < m0 - 1e-9 or i1.n > n0 + 1e-9:
            vals.add((v, "dislike"))
    # 選んだ価値（chosen_values）に入ったものは like（観測が打ち消し合っても、理由の文・札は選んだ価値で出る）
    for v in st.chosen_values:
        if v not in prior_state.chosen_values:
            vals.discard((v, "dislike"))
            vals.add((v, "like"))
    out["values"] = vals
    return out


def value_evidence_items(args) -> list[tuple[str, str]]:
    """values の (価値, evidence)（作り話の照合用。ほかの項目とは別に数える）。"""
    return [] if args is None else [(v.value, v.evidence) for v in args.values]


def evidence_items(args) -> list[tuple[str, str]]:
    """(項目, evidence) の一覧（作り話の照合用）。"""
    if args is None:
        return []
    items = []
    for k in COND_FIELDS + ("weather_mode", "area_hint"):
        a = getattr(args, k)
        if a is not None:
            items.append((k, a.evidence))
    items += [(f"interest:{c.tag}", c.evidence) for c in args.interest_changes]
    items += [(f"avoid:{a.tag}", a.evidence) for a in args.avoid]
    return items


# ---------------------------------------------------------------------------
# 採点
# ---------------------------------------------------------------------------


def _match(field: str, got, gold) -> bool:
    if field == "youngest" and gold == "child_any":
        return got in CHILD
    if field == "date":
        return str(got) == str(gold)
    return got == gold


def score_item(item: dict, vals: dict) -> dict:
    """項目ごとの TP/FP/FN。"""
    gold, opt = item.get("gold", {}), item.get("optional", {})
    res: dict = {}
    for f in FIELDS:
        g, o, v = gold.get(f), opt.get(f), vals.get(f)
        r = {"tp": 0, "fp": 0, "fn": 0}
        if g is not None:
            if v is not None and _match(f, v, g):
                r["tp"] = 1
            else:
                r["fn"] = 1
                if v is not None:
                    r["fp"] = 1
        elif v is not None and not (o is not None and _match(f, v, o)):
            r["fp"] = 1
        res[f] = r
    gp = {tuple(x) for x in gold.get("interests", [])}
    op = {tuple(x) for x in opt.get("interests", [])}
    vp = vals.get("interests", set())
    for pol in ("like", "neg"):
        g = {x for x in gp if x[1] == pol}
        v = {x for x in vp if x[1] == pol}
        o = {x for x in op if x[1] == pol}
        res[f"interest_{pol}"] = {"tp": len(g & v), "fp": len(v - g - o), "fn": len(g - v)}
    if "values" in gold:  # 価値は注釈した項目（V001〜）だけを採点する
        gv = {tuple(x) for x in gold["values"]}
        ov = {tuple(x) for x in opt.get("values", [])}
        vv = vals.get("values", set())
        for pol in ("like", "dislike"):
            g = {x for x in gv if x[1] == pol}
            v = {x for x in vv if x[1] == pol}
            o = {x for x in ov if x[1] == pol}
            res[f"value_{pol}"] = {"tp": len(g & v), "fp": len(v - g - o), "fn": len(g - v)}
    return res


def aggregate(rows: list[dict], key: str) -> dict:
    tot: dict = {}
    for r in rows:
        for f, c in r[key].items():
            t = tot.setdefault(f, {"tp": 0, "fp": 0, "fn": 0})
            for k in t:
                t[k] += c[k]
    out = {}
    for f, t in tot.items():
        p = t["tp"] / (t["tp"] + t["fp"]) if t["tp"] + t["fp"] else None
        rc = t["tp"] / (t["tp"] + t["fn"]) if t["tp"] + t["fn"] else None
        out[f] = {**t, "precision": None if p is None else round(p, 3), "recall": None if rc is None else round(rc, 3)}
    return out


# ---------------------------------------------------------------------------
# 実行
# ---------------------------------------------------------------------------


async def run_one(item: dict, llm_required, settings, data, now: datetime) -> dict:
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
    from planning_fakes import fair

    from app.usecases.planning.apply.apply_args import apply_args
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.read.matching import evidence_ok
    from app.usecases.planning.run.run_plan_day import current_plan_block
    from app.usecases.prompts.system import SYSTEM_PROMPT

    today = now.date()
    prior = build_state(item.get("prior"))
    system = SYSTEM_PROMPT
    if item.get("prior"):
        day = prior.conditions.visit_date.value or today
        block = await current_plan_block(prior, now=now, weather=fair(day, now=now), settings=settings)
        system = f"{SYSTEM_PROMPT}\n\n{block}"
    msgs = [SystemMessage(content=system)]
    for role, text in item.get("history", []):
        msgs.append(HumanMessage(content=text) if role == "user" else AIMessage(content=text))
    msgs.append(HumanMessage(content=item["text"]))
    t0 = time.monotonic()
    reply = await llm_required.ainvoke(msgs)
    elapsed = time.monotonic() - t0
    calls = [{"name": c["name"], "args": c["args"]} for c in (reply.tool_calls or [])]
    pd = next((c for c in calls if c["name"] == "plan_day"), None)
    args = err = None
    if pd is not None:
        raw = dict(pd["args"])
        raw["interest_changes"] = raw.get("interest_changes") or []
        raw["avoid"] = raw.get("avoid") or []
        try:
            args = PlanDayArgs.model_validate(raw)
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}"[:300]
    applied = (apply_args(args, prior, item["text"], today, data, lang=item.get("lang", "ja"),
                          explicit_values=not item.get("prior")) if args is not None else None)
    before = before_values(args, today)
    after = after_values(prior, applied, data)
    ev = evidence_items(args)
    no_ev = [(k, e) for k, e in ev if not evidence_ok(e, item["text"])]
    no_ev_values = [(k, e) for k, e in value_evidence_items(args) if not evidence_ok(e, item["text"])]
    return {
        "id": item["id"], "text": item["text"], "tools": [c["name"] for c in calls], "plan_day_args": pd["args"] if pd else None,
        "parse_error": err, "elapsed_s": round(elapsed, 2),
        "before": {k: (sorted(v) if isinstance(v, set) else str(v)) for k, v in before.items()},
        "after": {k: (sorted(v) if isinstance(v, set) else str(v)) for k, v in after.items()},
        "dropped": applied.dropped if applied else [],
        "chips": [c.id for c in applied.chips] if applied else [],
        "no_evidence_before": no_ev, "no_evidence_values_before": no_ev_values,
        "score_before": score_item(item, before), "score_after": score_item(item, after),
    }


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default="")
    ap.add_argument("--set", default=str(SET), help="評価する項目の jsonl（既定は extraction_set.jsonl）")
    ap.add_argument("--run-name", default=datetime.now().strftime("%Y%m%d-%H%M"))
    ap.add_argument("--now", default="2026-10-12T10:00:00+09:00")
    a = ap.parse_args()

    from app.catalog.activity_store import get_planning_data
    from app.core.settings import get_settings
    from app.usecases.chat_turn import build_llm
    from app.usecases.tools import TOOLS

    settings = get_settings()
    data = get_planning_data(settings)
    llm = build_llm(settings)
    required = llm.bind_tools(TOOLS, tool_choice="required")
    now = datetime.fromisoformat(a.now)
    items = [json.loads(x) for x in Path(a.set).read_text().splitlines() if x.strip()]
    if a.ids:
        want = set(a.ids.split(","))
        items = [i for i in items if i["id"] in want]
    out = OUT / a.run_name
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    with (out / "raw.jsonl").open("w", encoding="utf-8") as f:
        for it in items:
            try:
                r = await run_one(it, required, settings, data, now)
            except Exception as e:  # noqa: BLE001
                r = {"id": it["id"], "error": f"{type(e).__name__}: {e}"[:300]}
                print(it["id"], "ERROR", r["error"], flush=True)
                f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
                continue
            rows.append(r)
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
            print(it["id"], r["tools"], "before", r["before"], "after", r["after"], flush=True)
    called = sum(1 for r in rows if "plan_day" in r["tools"])
    no_ev = sum(len(r["no_evidence_before"]) for r in rows)
    fab_after = 0
    for r in rows:
        # 照合のあとに、evidence の無い項目が状態に入っていないか（作り話が残った件数）
        bad = {k.split(":", 1)[-1] if ":" in k else k for k, _ in r["no_evidence_before"]}
        aft = r["after"]
        for k in bad:
            if k in aft or any(k == p[0] for p in aft.get("interests", [])):
                fab_after += 1
    v_no_ev = sum(len(r.get("no_evidence_values_before", [])) for r in rows)
    v_fab_after = sum(1 for r in rows for k, _ in r.get("no_evidence_values_before", [])
                      if any(p[0] == k for p in r["after"].get("values", [])))
    m = {
        "n": len(rows), "errors": len(items) - len(rows), "plan_day_called": called,
        "parse_errors": sum(1 for r in rows if r["parse_error"]),
        "no_evidence_items_before": no_ev, "no_evidence_items_applied_after": fab_after,
        "values_items": sum(1 for r in rows if "value_like" in r["score_after"]),
        "values_no_evidence_before": v_no_ev, "values_no_evidence_applied_after": v_fab_after,
        "before": aggregate(rows, "score_before"), "after": aggregate(rows, "score_after"),
        "mean_latency_s": round(sum(r["elapsed_s"] for r in rows) / max(1, len(rows)), 2),
        "settings": {"model": settings.vllm_model, "temperature": settings.llm_temperature, "now": a.now},
    }
    (out / "metrics.json").write_text(json.dumps(m, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in m.items() if k not in ("before", "after")}, ensure_ascii=False))
    for f in m["after"]:
        b, af = m["before"][f], m["after"][f]
        print(f"{f:16s} before P={b['precision']} R={b['recall']} (tp{b['tp']} fp{b['fp']} fn{b['fn']})"
              f" | after P={af['precision']} R={af['recall']} (tp{af['tp']} fp{af['fp']} fn{af['fn']})")


if __name__ == "__main__":
    asyncio.run(main())
