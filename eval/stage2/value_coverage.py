"""体験価値の被覆率（目的のミスマッチの代理指標）。LLM・ネットワークは使わない。

    cd backend && .venv/bin/python ../eval/stage2/value_coverage.py --run-name plan32
    → eval/stage2/results/value_coverage/<run-name>/{metrics.json,report.md}（32コアで1〜2分）

被覆率 = 組めた（status ok の）プランのうち、どれかの枠の体験が、その価値に中心（タグ 2）を持つ割合。
天井 = その日・その条件で、判定を通る（組める）体験のどれかがその価値にタグ 2 を持つ日の割合（被覆率の上限）。

比べる3つ:
    A before  価値の状態なし（価値を使わない従来の条件で組んだプラン）
  B scoring 価値を選んだ（値の問いと同じ apply_action set_condition values。採点だけ）
  C cards   B に加えて体験の札（experience.decide）の最初の札を選んだ（set_condition focus）とき

日付: 2026-11〜2027-10 の毎月15日（12日）＋ 盛りの4日（PEAK_DATES）。now = 前日 20:00 JST、天気 None（晴れ扱い）。
条件: 大人2人・体力ふつう・出発 9:00・終了は既定。車あり／車なしの2組。地域は全部。
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from datetime import date as Date
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim  # （backend・tests を sys.path に入れる）

from app.schemas.plan import VALUE_IDS, PlanAction, PlanState
from app.usecases.planning.apply import preferences as prefs
from app.usecases.planning.core import assemble
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.experience import decide

OUT = Path(__file__).resolve().parent / "results" / "value_coverage"

MONTHLY = [Date(2026 + (m > 12), (m - 1) % 12 + 1, 15) for m in range(11, 23)]  # 2026-11-15 … 2027-10-15
# 盛りの日（毎月15日では外れる季節の山）: GW と雪の回廊・高山植物の盛り・お盆（祭り・海）・紅葉の盛り
PEAK_DATES = [Date(2027, 5, 3), Date(2027, 7, 24), Date(2027, 8, 14), Date(2027, 10, 9)]
DATES = MONTHLY + PEAK_DATES
COND_SETS = {"car": {"has_car": True}, "no_car": {"has_car": False}}
SINGLES = [(v,) for v in VALUE_IDS]
PAIRS = list(itertools.combinations(VALUE_IDS, 2))
SEASONS = {
    12: "DJF",
    1: "DJF",
    2: "DJF",
    3: "MAM",
    4: "MAM",
    5: "MAM",
    6: "JJA",
    7: "JJA",
    8: "JJA",
    9: "SON",
    10: "SON",
    11: "SON",
}
D = sim.D


def now_for(day: Date) -> datetime:
    return datetime.combine(day - timedelta(days=1), datetime.min.time(), JST).replace(hour=20)


def base_state(day: Date, cond: str) -> PlanState:
    st = PlanState()
    c = st.conditions
    c.visit_date.value, c.visit_date.status = day, "confirmed"
    c.party_size.value, c.party_size.status = 2, "confirmed"
    c.effort.value, c.effort.status = "normal", "confirmed"
    c.start_time.value, c.start_time.status = 9 * 60, "confirmed"
    for k, v in COND_SETS[cond].items():
        x = getattr(c, k)
        x.value, x.status = v, "confirmed"
    return st


def _act(st: PlanState, action: PlanAction, day: Date) -> PlanState:
    return prefs.apply_action(
        st, action, today=day - timedelta(days=1), data=D, current_area=None, current_slots={}
    ).state


def _usable_ids(st: PlanState, day: Date) -> tuple[set[str], object, object]:
    ctx = PlanContext.build(D, st, now_for(day), None)
    ev = assemble.Evaluator(ctx)
    ok = set()
    for act in D.activities.values():
        e = ev.all(assemble.mode_for(ctx, D.site_of(act).area))[act.id]
        if assemble.is_usable(e, ctx) and e.placements:
            ok.add(act.id)
    return ok, ctx, ev


def _plan_row(st: PlanState, day: Date) -> dict:
    p = plan(st, now_for(day), None, data=D)
    ids = [s.activity_id for s in p.slots if s.activity_id] if p.status == "ok" else []
    blocked = 0
    if ids:
        ctx = PlanContext.build(D, p.plan_state or st, now_for(day), None)
        ev = assemble.Evaluator(ctx)
        for aid in ids:
            e = ev.all(assemble.mode_for(ctx, D.site_of(D.activities[aid]).area))[aid]
            blocked += e.block is not None
    lunch = next((s for s in p.slots if s.kind in ("lunch", "lunch_placeholder")), None) if p.status == "ok" else None
    return {
        "status": p.status,
        "ids": ids,
        "blocked": blocked,
        "lunch": None if lunch is None else (lunch.kind, bool(lunch.lunch and lunch.lunch.packed)),
    }


def job(args) -> dict:
    """1つの (日, 条件, 訪問者) — 訪問者 None は A（価値なし）と天井。"""
    day_iso, cond, values = args
    day = Date.fromisoformat(day_iso)
    st = base_state(day, cond)
    if values is None:
        usable, _, _ = _usable_ids(st, day)
        ceiling = {v: any(D.value_tags.get(a, {}).get(v) == 2 for a in usable) for v in VALUE_IDS}
        return {"key": (day_iso, cond, None), "A": _plan_row(st, day), "ceiling": ceiling}
    st = _act(st, PlanAction(kind="set_condition", key="values", value=",".join(values)), day)
    out = {"key": (day_iso, cond, values), "B": _plan_row(st, day)}
    probe = st.model_copy(deep=True)
    probe.intake = True  # 値の問いのあと（会話の中）の札の選び方
    dec = decide(probe, now_for(day), None, D, "ja", area=None, place_label=None)
    if dec.kind == "options" and dec.question and dec.question.options:
        first = dec.question.options[0]
        out["card"] = first.activity_id
        st = _act(st, first.action, day)
        out["C"] = _plan_row(st, day)
    else:
        out["card"] = None
        out["C"] = out["B"]
    return out


def _tag(aid: str, v: str) -> int:
    return D.value_tags.get(aid, {}).get(v, 0)


def _cov(rows: list[dict], values: tuple, mode: str, level: int) -> float | None:
    ok = [r for r in rows if r["status"] == "ok" and r["ids"]]
    if not ok:
        return None
    agg = any if mode == "any" else all
    hit = sum(1 for r in ok if agg(any(_tag(a, v) >= level for a in r["ids"]) for v in values))
    return round(hit / len(ok), 4)


def run(dates=DATES, visitors=None, conds=tuple(COND_SETS), pool=None, progress=True) -> dict:
    visitors = list(visitors) if visitors is not None else [*SINGLES, *PAIRS]
    jobs = [(d.isoformat(), c, None) for d in dates for c in conds]
    jobs += [(d.isoformat(), c, tuple(v)) for d in dates for c in conds for v in visitors]
    t0 = time.time()
    res = []
    it = pool.imap_unordered(job, jobs, chunksize=4) if pool else map(job, jobs)
    for i, r in enumerate(it, 1):
        res.append(r)
        if progress and (i % 50 == 0 or i == len(jobs)):
            print(f"  {i}/{len(jobs)} jobs  {time.time() - t0:.0f}s", flush=True)
    base = {r["key"][:2]: r for r in res if r["key"][2] is None}
    by_vis = {r["key"]: r for r in res if r["key"][2] is not None}

    blocked = sum(r["A"]["blocked"] for r in base.values()) + sum(
        r[k]["blocked"] for r in by_vis.values() for k in ("B", "C")
    )
    assert blocked == 0, f"gate-blocked activities placed: {blocked}"

    def summarise(values: tuple, keys: list[tuple]) -> dict:
        A = [base[k]["A"] for k in keys]
        B = [by_vis[(*k, values)]["B"] for k in keys]
        C = [by_vis[(*k, values)]["C"] for k in keys]
        modes = ("any",) if len(values) == 1 else ("any", "all")
        agg = {"any": any, "all": all}
        out: dict = {"n": len(keys)}
        for m in modes:
            sfx = "" if len(values) == 1 else f"_{m}"
            for name, rows in (("A", A), ("B", B), ("C", C)):
                out[f"{name}{sfx}"] = _cov(rows, values, m, 2)
                out[f"{name}{sfx}_ge1"] = _cov(rows, values, m, 1)
            out[f"ceiling{sfx}"] = round(
                sum(agg[m](base[k]["ceiling"][v] for v in values) for k in keys) / len(keys), 4
            )
        for name, rows in (("A", A), ("B", B), ("C", C)):
            out[f"not_ok_{name}"] = sum(1 for r in rows if r["status"] != "ok" or not r["ids"])
        out["changed_AB"] = round(sum(a["ids"] != b["ids"] for a, b in zip(A, B)) / len(keys), 4)
        out["changed_AC"] = round(sum(a["ids"] != c["ids"] for a, c in zip(A, C)) / len(keys), 4)
        cards = [by_vis[(*k, values)]["card"] for k in keys]
        out["card_shown"] = round(sum(c is not None for c in cards) / len(keys), 4)
        out["card_central"] = round(
            sum(c is not None and any(_tag(c, v) == 2 for v in values) for c in cards) / len(keys), 4
        )
        return out

    keys_all = sorted(base)
    # 体験0件の ok（あってはならない）と、プランの体験の数・お昼の行の分布
    all_rows = [r["A"] for r in base.values()] + [r[k] for r in by_vis.values() for k in ("B", "C")]
    empty_ok = sum(1 for r in all_rows if r["status"] == "ok" and not r["ids"])
    hist: dict = {}
    for r in by_vis.values():
        v = ",".join(r["key"][2])
        for k in ("B", "C"):
            if r[k]["status"] == "ok":
                hist.setdefault(v, {}).setdefault(k, {}).setdefault(str(len(r[k]["ids"])), 0)
                hist[v][k][str(len(r[k]["ids"]))] += 1
    lunch_kinds: dict = {}
    for r in all_rows:
        if r.get("lunch"):
            kname = "packed" if r["lunch"][1] else r["lunch"][0]
            lunch_kinds[kname] = lunch_kinds.get(kname, 0) + 1
    statuses: dict = {}
    for r in all_rows:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    metrics: dict = {
        "dates": [d.isoformat() for d in dates],
        "conds": list(conds),
        "blocked_placed": blocked,
        "plans": len(base) + 2 * len(by_vis),
        "seconds": round(time.time() - t0, 1),
        "overall": {},
        "by_cond": {},
        "by_season": {},
        "pairs": {},
        "empty_ok": empty_ok,
        "count_hist": hist,
        "lunch_kinds": lunch_kinds,
        "statuses": statuses,
    }
    for v in visitors:
        name = ",".join(v)
        target = metrics["overall"] if len(v) == 1 else metrics["pairs"]
        target[name] = summarise(tuple(v), keys_all)
        if len(v) == 1:
            metrics["by_cond"][name] = {c: summarise(tuple(v), [k for k in keys_all if k[1] == c]) for c in conds}
            metrics["by_season"][name] = {
                s: summarise(tuple(v), ks)
                for s in ("DJF", "MAM", "JJA", "SON")
                if (ks := [k for k in keys_all if SEASONS[Date.fromisoformat(k[0]).month] == s])
            }
    return metrics


def _f(x) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def report(m: dict) -> str:
    L = [
        "# 体験価値の被覆率（計画32）",
        "",
        f"日付 {len(m['dates'])}（毎月15日＋盛りの日 {', '.join(d.isoformat() for d in PEAK_DATES)}）× 条件 "
        f"{'/'.join(m['conds'])}。プラン {m['plans']} 件、判定に止められた体験の配置 {m['blocked_placed']} 件。",
        "被覆率＝組めたプランのどれかの枠がその価値のタグ 2（中心）を持つ割合。天井＝組める体験のどれかがタグ 2 を持つ日の割合。",
        "A＝価値なし（計画31）、B＝価値を選んだ（採点）、C＝B＋最初の体験の札を選んだ。",
        "",
        "## 1つの価値（全体）",
        "",
        "| 価値 | A | B | C | 天井 | A ≥1 | B ≥1 | C ≥1 | A→B 変化 | 札が中心 | 組めず A/B/C | n |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for v, r in m["overall"].items():
        L.append(
            f"| {v} | {_f(r['A'])} | {_f(r['B'])} | {_f(r['C'])} | {_f(r['ceiling'])} | {_f(r['A_ge1'])} | "
            f"{_f(r['B_ge1'])} | {_f(r['C_ge1'])} | {_f(r['changed_AB'])} | {_f(r['card_central'])} | "
            f"{r['not_ok_A']}/{r['not_ok_B']}/{r['not_ok_C']} | {r['n']} |"
        )
    L += [
        "",
        "## 条件別（A / B / C ／ 天井）",
        "",
        "| 価値 | " + " | ".join(m["conds"]) + " |",
        "| --- |" + " --- |" * len(m["conds"]),
    ]
    for v, rc in m["by_cond"].items():
        L.append(
            f"| {v} | "
            + " | ".join(f"{_f(r['A'])} / {_f(r['B'])} / {_f(r['C'])} ／ {_f(r['ceiling'])}" for r in rc.values())
            + " |"
        )
    seasons = ("DJF", "MAM", "JJA", "SON")
    L += [
        "",
        "## 季節別（A / B / C ／ 天井）",
        "",
        "| 価値 | " + " | ".join(seasons) + " |",
        "| --- |" + " --- |" * len(seasons),
    ]
    for v, rs in m["by_season"].items():
        L.append(
            f"| {v} | "
            + " | ".join(
                f"{_f(rs[s]['A'])} / {_f(rs[s]['B'])} / {_f(rs[s]['C'])} ／ {_f(rs[s]['ceiling'])}" if s in rs else "—"
                for s in seasons
            )
            + " |"
        )
    if m["pairs"]:
        L += [
            "",
            "## 2つの価値（any＝どちらか、all＝両方）",
            "",
            "| 組 | A any | B any | C any | 天井 any | A all | B all | C all | 天井 all | A→B 変化 | n |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for v, r in m["pairs"].items():
            L.append(
                f"| {v} | {_f(r['A_any'])} | {_f(r['B_any'])} | {_f(r['C_any'])} | {_f(r['ceiling_any'])} | "
                f"{_f(r['A_all'])} | {_f(r['B_all'])} | {_f(r['C_all'])} | {_f(r['ceiling_all'])} | "
                f"{_f(r['changed_AB'])} | {r['n']} |"
            )
        avg = lambda k: sum(r[k] or 0 for r in m["pairs"].values()) / len(m["pairs"])
        L += [
            "",
            f"組の平均: any A {_f(avg('A_any'))} → B {_f(avg('B_any'))} → C {_f(avg('C_any'))}（天井 "
            f"{_f(avg('ceiling_any'))}）、all A {_f(avg('A_all'))} → B {_f(avg('B_all'))} → C "
            f"{_f(avg('C_all'))}（天井 {_f(avg('ceiling_all'))}）",
        ]
    if "empty_ok" in m:
        L += [
            "",
            "## 一日の形（計画33）",
            "",
            f"体験0件の ok: {m['empty_ok']} 件。status: {m['statuses']}。お昼の行: {m['lunch_kinds']}"
            "（lunch＝体験に絡むお昼の場所、lunch_placeholder＝場所なし、packed＝行程の途中）",
            "",
            "| 価値 | B 体験の数（件数: プラン数） | C 体験の数 |",
            "| --- | --- | --- |",
        ]
        for v in [x for x in m["count_hist"] if "," not in x]:
            h = m["count_hist"][v]
            fmt = lambda d: " ".join(f"{k}:{d[k]}" for k in sorted(d))
            L.append(f"| {v} | {fmt(h.get('B', {}))} | {fmt(h.get('C', {}))} |")
    return "\n".join(L) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-name", required=True)
    ap.add_argument("--serial", action="store_true", help="プロセスを分けない（遅い）")
    a = ap.parse_args(argv)
    if a.serial:
        m = run()
    else:
        with sim.cpu_pool() as pool:
            m = run(pool=pool)
    out = OUT / a.run_name
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n")
    (out / "report.md").write_text(report(m))
    print(report(m))
    print(f"→ {out}")


if __name__ == "__main__":
    main()
