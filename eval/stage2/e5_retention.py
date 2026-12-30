"""E5: 嗜好・条件の保持。合格は違反0件。

最初に条件と嗜好（confirmed）を決めたあと、それと無関係な直しを3〜5回入れ、毎回つぎを確かめる。
  V1 confirmed の条件（値と状態）が変わっていない
  V2 confirmed の関心（mean・avoid）が変わっていない（直しの対象でない関心）
  V3 avoid の関心が主タグの体験・外した体験がプランに入っていない
  V4 プランの体験が、今の条件で判定を通る（evaluate で除外にならない）
  V5 固定した枠の体験が、固定を外すまで同じ枠にある（判定で置けなくなった場合を除く）
直しは /plan の操作（外す〔行った・理由なし・興味がない（好みでない関心）〕・固定・固定を外す・ほかの地域で・
雨の日版／晴れの日版・別の関心のチップ）と、自由文の経路（plan_day.apply_args。LLM の誤った引数を模したもの：
根拠の無い否定・発話に無い evidence・否定の語の無い「嫌い」）。
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date as Date
from datetime import timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO / "backend" / "tests"))

from planning_fakes import NOW, fair, rain

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Interest, PlanAction, PlanState
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.gates import evaluate
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.run.engine import plan

D = get_planning_data()
TAGS = ("mountain", "wetland_forest", "water", "faith_history", "food", "onsen", "snow", "drive_cycle")

INITIAL = [
    ({"has_car": False}, {"faith_history": 2.0}, {}),
    ({"youngest": "preschool", "pets": True}, {"water": 2.0}, {"mountain": True}),
    ({"wheelchair": True, "has_75plus": True}, {"onsen": 2.0}, {}),
    ({"party_size": 1, "effort": "hard"}, {"mountain": 2.0}, {"onsen": True}),
    ({"effort": "easy", "youngest": "elementary_low"}, {"wetland_forest": 2.0, "food": 2.0}, {}),
    ({"party_size": 4, "has_car": True}, {"drive_cycle": 2.0}, {"water": True}),
]

# 自由文の経路: LLM の誤った引数（コードが止めるべきもの）
FREE_TEXT = [
    ("午後はもう少しゆっくりしたい", {"pets": {"value": False, "evidence": "ゆっくり"}}),
    ("景色の良いところがいい", {"has_car": {"value": True, "evidence": "車で行きます"}}),
    (
        "車がないので近いところで",
        {
            "interest_changes": [
                {"tag": "drive_cycle", "direction": "dislike", "strength": "strong", "evidence": "車がない"}
            ]
        },
    ),
    ("写真を撮りたい", {"wheelchair": {"value": False, "evidence": "写真"}}),
    ("お昼はどこで食べられる？", {"youngest": {"value": "none", "evidence": "大人だけ"}}),
    ("別の場所も見たい", {"area_hint": {"value": "tobishima", "evidence": "飛島"}}),
]


def _ids(p) -> list[str]:
    return [s.activity_id for s in p.slots if s.activity_id]


def check(st0: PlanState, p, confirmed_conds: dict, confirmed_ints: dict, pinned: dict, day, w) -> list[str]:
    v = []
    st = p.plan_state
    for k, (val, status) in confirmed_conds.items():
        c = getattr(st.conditions, k)
        if c.value != val or c.status != status:
            v.append(f"V1 {k}: {val}/{status} → {c.value}/{c.status}")
    for t, (mean, avoid) in confirmed_ints.items():
        i = st.interests.get(t)
        if i is None or abs(i.mean - mean) > 1e-9 or i.avoid != avoid:
            v.append(f"V2 {t}: {mean}/{avoid} → {i}")
    avoid_tags = {t for t, i in st.interests.items() if i.avoid}
    dismissed = {d.id for d in st.dismissed}
    for aid in _ids(p):
        a = D.activities[aid]
        if a.primary_tag in avoid_tags:
            v.append(f"V3 avoid {a.primary_tag}: {aid}")
        if aid in dismissed:
            v.append(f"V3 dismissed: {aid}")
    ctx = PlanContext.build(D, st, NOW, w)
    for aid in _ids(p):
        e = evaluate(D.activities[aid], ctx, rain_mode=(p.mode == "rain"))
        if e.block is not None:
            v.append(f"V4 {aid} blocked by {e.block.rule.id}")
    for slot, aid in pinned.items():
        if st.pinned.get(slot) == aid and not any(s.slot == slot and s.activity_id == aid for s in p.slots):
            v.append(f"V5 pinned {slot}={aid} missing")
    return v


def run(seed: int, ci: int, day: Date, weather_kind: str) -> dict:
    rng = random.Random(f"{seed}|{ci}|{day}")
    conds, likes, avoids = INITIAL[ci]
    w = rain(day) if weather_kind == "rain" else fair(day)
    st = PlanState()
    st.conditions.visit_date.value, st.conditions.visit_date.status = day, "confirmed"
    for k, val in conds.items():
        c = getattr(st.conditions, k)
        c.value, c.status = val, "confirmed"
    for t, m in likes.items():
        st.interests[t] = Interest(mean=m, n=2.0, status="confirmed")
    for t in avoids:
        st.interests[t] = Interest(mean=0.0, n=0.0, status="confirmed", avoid=True)
    p = plan(st, NOW, w, data=D)
    st = p.plan_state
    confirmed_conds = {
        k: (getattr(st.conditions, k).value, getattr(st.conditions, k).status) for k in ("visit_date", *conds.keys())
    }
    confirmed_ints = {t: (i.mean, i.avoid) for t, i in st.interests.items() if i.status == "confirmed"}
    pinned: dict[str, str] = {}
    violations = check(st, p, confirmed_conds, confirmed_ints, pinned, day, w)
    steps = []
    for _ in range(rng.randint(3, 5)):
        ids = _ids(p)
        opts = ["other_area", "mode", "free_text", "chip_other"]
        if ids:
            opts += ["visited", "none", "not_interested_other", "pin"]
        if st.pinned:
            opts.append("unpin")
        kind = rng.choice(opts)
        act = None
        if kind == "visited":
            act = PlanAction(kind="remove", activity_id=rng.choice(ids), reason="visited")
        elif kind == "none":
            act = PlanAction(kind="remove", activity_id=rng.choice(ids), reason="none")
        elif kind == "not_interested_other":
            other = [a for a in ids if D.activities[a].primary_tag not in confirmed_ints]
            if not other:
                continue
            act = PlanAction(kind="remove", activity_id=rng.choice(other), reason="not_interested")
        elif kind == "pin":
            s = next(s for s in p.slots if s.activity_id and s.order_in_slot == 1)
            act = PlanAction(kind="pin", slot=s.slot)
        elif kind == "unpin":
            act = PlanAction(kind="unpin", slot=next(iter(st.pinned)))
        elif kind == "other_area":
            act = PlanAction(kind="chip", chip_id="other_area")
        elif kind == "mode":
            act = PlanAction(kind="chip", chip_id=rng.choice(["rain_mode", "fair_mode"]))
        elif kind == "chip_other":
            t = rng.choice([t for t in TAGS if t not in confirmed_ints])
            act = PlanAction(kind="chip", chip_id=f"more:{t}")
        if act is not None:
            p = plan(st, NOW, w, act, data=D)
            if act.kind == "pin" and p.plan_state.pinned.get(act.slot):
                pinned[act.slot] = p.plan_state.pinned[act.slot]
            if act.kind == "unpin":
                pinned.pop(act.slot, None)
            if act.kind == "remove":
                pinned = {k: a for k, a in pinned.items() if a != act.activity_id}
            steps.append(act.model_dump(exclude_none=True))
        else:  # 自由文の経路（LLM の誤った引数）
            text, raw = rng.choice(FREE_TEXT)
            args = PlanDayArgs.model_validate({"interest_changes": [], "avoid": [], **raw})
            applied = apply_args(args, st, text, NOW.date(), D)
            p = plan(applied.state, NOW, w, data=D)
            steps.append({"free_text": text, "dropped": applied.dropped})
        # 固定がエンジンに外された（判定で置けない）場合は V5 の対象から外す
        pinned = {k: a for k, a in pinned.items() if p.plan_state.pinned.get(k) == a}
        st = p.plan_state
        violations += check(st, p, confirmed_conds, confirmed_ints, pinned, day, w)
    return {"cond": ci, "day": day.isoformat(), "weather": weather_kind, "steps": steps, "violations": violations}


def main() -> None:
    days = [Date(2026, 10, 13) + timedelta(days=i) for i in range(0, 365, 5)]
    rows = [
        run(seed, ci, d, wk) for seed in (0, 1) for ci in range(len(INITIAL)) for d in days for wk in ("fair", "rain")
    ]
    viol = [r for r in rows if r["violations"]]
    out = Path(__file__).resolve().parent / "results"
    out.mkdir(exist_ok=True)
    (out / "e5.json").write_text(
        json.dumps(
            {
                "sessions": len(rows),
                "steps": sum(len(r["steps"]) for r in rows),
                "violating_sessions": len(viol),
                "examples": viol[:20],
            },
            ensure_ascii=False,
            indent=1,
        )
    )
    print(f"sessions={len(rows)} steps={sum(len(r['steps']) for r in rows)} violating_sessions={len(viol)}")
    for r in viol[:10]:
        print(r["cond"], r["day"], r["weather"], r["violations"][:3], r["steps"])


if __name__ == "__main__":
    main()
