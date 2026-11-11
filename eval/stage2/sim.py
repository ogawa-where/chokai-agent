"""規則で作る模擬利用者（docs/21 §9.2 E3・E6。LLM は使わない：19編 §2.6）。

模擬利用者は隠れた嗜好（関心タグごとに +1 好き／0 どちらでもない／−1 要らない）と体力の上限を持ち、
計画エンジン（`engine.plan`。POST /plan と同じ入口）にチップ・「外す」＋理由で反応する。

1回の会話:
  1. 最初の入力（チップ「もっと◯◯を」・自由文から推定された関心＝inferred の観測・条件）でプランを組む
  2. プランを見て、次の順で1つだけ反応する（上限 CAP 回）
     a. 体力の上限を超える体験 →「外す」＋きつそう
     b. 要らない（−1）関心が主タグの体験 →「外す」＋興味がない
     c. 好みの体験が目標より少ない → 使っていない好みのチップ「もっと◯◯を」（チップを使う人だけ）、
        無ければ好きでない体験を「外す」（理由なし）
     d. どれにも当たらなければ採用
  3. 目標（採用の条件）はデータだけで決める: 地域ごとに、判定を通る「好みが主タグの体験」の数（2まで）と
     好みの種類の数を数え、最も多い地域の値（設定によらない）

E6: 反応を確率 flip で誤らせる（「外す」の対象を好みの体験にする／チップの関心を取り違える）。
方式 A（規則表だけ）: 「興味がない」で即 avoid、チップで即 mean=+2（確からしさを持たない）。
"""
from __future__ import annotations

import os
import random
import statistics
import sys
from dataclasses import dataclass, field
from datetime import date as Date
from datetime import timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO / "backend" / "tests"))

from app.crud.activity_store import get_planning_data  # noqa: E402
from app.schemas.plan import Interest, PlanAction, PlanState  # noqa: E402
from app.usecases.planning import assemble as asm  # noqa: E402
from app.usecases.planning import preferences as prefs  # noqa: E402
from app.usecases.planning import scoring  # noqa: E402
from app.usecases.planning.context import EFFORT_CAPS, PlanContext  # noqa: E402
from app.usecases.planning.engine import plan  # noqa: E402
from app.usecases.planning.gates import evaluate  # noqa: E402
from planning_fakes import NOW, fair, rain  # noqa: E402

TAGS = ("mountain", "wetland_forest", "water", "faith_history", "food", "onsen", "snow", "drive_cycle")
CAP = 10

# 1年の毎日（2026-10-13〜2027-10-12。季節・曜日・祝日をすべて含む）
DATES = [Date(2026, 10, 13) + timedelta(days=i) for i in range(365)]

DEFAULTS = {
    "W_CHIP": 2.0, "W_INF": 1.0, "SECONDARY_MATCH": 0.3, "PAIR_MIN_SCORE": 0.35, "PAIR_WEIGHT": 0.5,
    "RAIN_OUTDOOR": 0.7, "MORNING_TOLERANCE": 0.02, "LIKED_MIN": 1.0,
}


@dataclass(frozen=True)
class Persona:
    name: str
    hidden: dict  # tag -> +1 / -1（無ければ 0）
    start: tuple = ()  # ("chip", tag) | ("infer", tag, +1/-1) | ("cond", key, value)
    chip_user: bool = True  # 足りない好みをチップで足す人か（False は外すだけ）
    max_fitness: int | None = None  # これを超える体験は「きつそう」
    picky: int = 0  # >0: 好みの関心の体験でも、picky 件に1件は個別に要らない（「興味がない」で外す）


def _picky_bad(p: "Persona", aid: str) -> bool:
    """好きな関心の中でも、この体験は要らない（体験単位の好み。タグ単位ではない）。"""
    if not p.picky:
        return False
    import zlib
    return zlib.crc32(f"{p.name}|{aid}".encode()) % p.picky == 0


PERSONAS = [
    Persona("faith_chip", {"faith_history": 1}, (("chip", "faith_history"),)),
    # 「チップでは湿原を選んだが、実際には神社を採る」型（19b §3.1）
    Persona("mismatch_wetland_to_faith", {"faith_history": 1, "wetland_forest": -1}, (("chip", "wetland_forest"),)),
    Persona("mismatch_water_to_food", {"food": 1, "water": -1}, (("chip", "water"),), chip_user=False),
    Persona("water_inferred", {"water": 1}, (("infer", "water", 1),)),
    # 自由文から誤った関心が推定された（「自然が好き」→湿原。実際は滝・湧水）
    Persona("wrong_inference", {"water": 1, "wetland_forest": -1}, (("infer", "wetland_forest", 1),)),
    Persona("two_likes_additive", {"wetland_forest": 1, "faith_history": 1}, (("chip", "wetland_forest"),)),
    Persona("food_no_mountain", {"food": 1, "mountain": -1}, (("infer", "food", 1),), chip_user=False),
    Persona("family_onsen_water", {"onsen": 1, "water": 1},
            (("cond", "youngest", "preschool"), ("chip", "onsen"))),
    Persona("nocar_faith", {"faith_history": 1}, (("cond", "has_car", False), ("infer", "faith_history", 1))),
    Persona("hard_mountain", {"mountain": 1}, (("cond", "effort", "hard"), ("chip", "mountain"))),
    Persona("easy_wetland", {"wetland_forest": 1}, (("chip", "wetland_forest"),), max_fitness=2),
    Persona("drive_no_onsen", {"drive_cycle": 1, "onsen": -1}, (("chip", "drive_cycle"),)),
    Persona("snow_family", {"snow": 1}, (("cond", "youngest", "elementary_low"), ("chip", "snow"))),
    Persona("no_start_food", {"food": 1}, (), chip_user=True),
    # 好きな関心の中でも、個別に「興味がない」で外す体験がある（タグ単位の嫌いではない）
    Persona("picky_water_chip", {"water": 1}, (("chip", "water"),), picky=2),
    Persona("picky_wetland_chip", {"wetland_forest": 1}, (("chip", "wetland_forest"),), picky=2),
    Persona("picky_faith_inferred", {"faith_history": 1}, (("infer", "faith_history", 1),), picky=2),
    Persona("picky_water_inferred", {"water": 1, "food": 1}, (("infer", "water", 1), ("infer", "food", 1)), picky=3),
]


# ---------------------------------------------------------------------------
# 設定（モジュールの定数を差し替える）
# ---------------------------------------------------------------------------

_ORIG_OBSERVE = prefs.observe


def observe_hard(state: PlanState, tag: str, v: float, w: float, status: str = "confirmed") -> None:
    """方式 A（規則表だけ）: 確からしさを持たない。苦手は即 avoid、好きは即 mean=+2。"""
    cur = state.interests.get(tag) or Interest()
    st = "confirmed" if "confirmed" in (cur.status, status) else status
    if v < 0:
        state.interests[tag] = Interest(mean=-1.0, n=cur.n + w, status=st, avoid=True)
    else:
        state.interests[tag] = Interest(mean=2.0, n=cur.n + w, status=st, avoid=False)


def apply_cfg(cfg: dict) -> None:
    prefs.W_CHIP = cfg["W_CHIP"]
    asm.SECONDARY_MATCH = cfg["SECONDARY_MATCH"]
    asm.PAIR_MIN_SCORE = cfg["PAIR_MIN_SCORE"]
    asm.PAIR_WEIGHT = cfg["PAIR_WEIGHT"]
    asm.MORNING_TOLERANCE = cfg["MORNING_TOLERANCE"]
    asm.LIKED_MIN = cfg["LIKED_MIN"]
    scoring.RAIN_OUTDOOR = cfg["RAIN_OUTDOOR"]
    prefs.observe = observe_hard if cfg.get("method") == "A" else _ORIG_OBSERVE


# ---------------------------------------------------------------------------
# 1回の会話
# ---------------------------------------------------------------------------

D = get_planning_data()


def _u(p: Persona, tag: str | None) -> int:
    return p.hidden.get(tag, 0) if tag else 0


def _ua(p: Persona, aid: str) -> int:
    """体験の効用（主タグの好み。個別に要らない体験は −1）。"""
    if _picky_bad(p, aid):
        return -1
    return _u(p, D.activities[aid].primary_tag)


def _liked(p: Persona) -> set[str]:
    return {t for t, v in p.hidden.items() if v > 0}


def _items(payload) -> list[str]:
    return [s.activity_id for s in payload.slots if s.activity_id]


def _too_hard(p: Persona, aid: str) -> bool:
    return p.max_fitness is not None and D.activities[aid].fitness > p.max_fitness


def target(p: Persona, st: PlanState, weather) -> tuple[int, int]:
    """採用の条件（データだけで決める）。(好みの種類の数, 好みが主タグの体験の数 ≤2)。"""
    probe = st.model_copy(deep=True)
    probe.interests = {}
    probe.dismissed = []
    ctx = PlanContext.build(D, probe, NOW, weather)
    liked = _liked(p)
    best = (0, 0)
    for area in D.areas:
        rain_mode = ctx.weather_mode == "rain" or (ctx.weather_mode == "auto" and ctx.rainy(asm.area_pref(ctx, area)))
        sites: dict[str, set[str]] = {}
        for a in D.activities.values():
            if D.site_of(a).area != area or a.primary_tag not in liked or _too_hard(p, a.id) or _picky_bad(p, a.id):
                continue
            e = evaluate(a, ctx, rain_mode=rain_mode)
            if e.block is None and e.placements:
                sites.setdefault(a.primary_tag, set()).add(a.first_site)
        cov = len(sites)
        cnt = min(2, sum(len(v) for v in sites.values()))
        best = max(best, (cov, cnt))
    return best


def accepted(p: Persona, ids: list[str], tgt: tuple[int, int]) -> bool:
    if not ids:
        return False
    if any(_too_hard(p, a) or _ua(p, a) < 0 for a in ids):
        return False
    liked = [a for a in ids if _ua(p, a) > 0]
    cov = len({D.activities[a].primary_tag for a in liked})
    return cov >= tgt[0] and len(liked) >= tgt[1]


def react(p: Persona, ids: list[str], chipped: set[str], tgt, rng: random.Random, flip: float):
    """次の操作（PlanAction）を返す。None は採用か、もう打つ手が無い。"""
    act = None
    hard = [a for a in ids if _too_hard(p, a)]
    bad = [a for a in ids if _ua(p, a) < 0]
    if hard:
        act = PlanAction(kind="remove", activity_id=hard[0], reason="too_hard")
    elif bad:
        act = PlanAction(kind="remove", activity_id=bad[0], reason="not_interested")
    else:
        present = {D.activities[a].primary_tag for a in ids}
        missing = [t for t in sorted(_liked(p)) if t not in present and t not in chipped]
        if p.chip_user and missing:
            act = PlanAction(kind="chip", chip_id=f"more:{missing[0]}")
        else:
            others = [a for a in ids if _ua(p, a) == 0]
            if others:
                act = PlanAction(kind="remove", activity_id=others[0], reason="none")
            elif p.chip_user:
                left = [t for t in sorted(_liked(p)) if t not in chipped]
                if left:
                    act = PlanAction(kind="chip", chip_id=f"more:{left[0]}")
    if act is None or flip <= 0 or rng.random() >= flip:
        return act, False
    # 誤った反応（Zou ら: 回答の 12〜17% が矛盾）
    if act.kind == "remove":
        good = [a for a in ids if _ua(p, a) > 0] or [a for a in ids if a != act.activity_id]
        if good:
            return PlanAction(kind="remove", activity_id=rng.choice(good), reason="not_interested"), True
        return act, False
    wrong = [t for t in TAGS if _u(p, t) <= 0]
    return PlanAction(kind="chip", chip_id=f"more:{rng.choice(wrong)}"), True


def start_state(p: Persona, day: Date, cfg: dict, weather) -> tuple[PlanState, object]:
    st = PlanState()
    st.conditions.visit_date.value, st.conditions.visit_date.status = day, "confirmed"
    payload = None
    for s in p.start:
        if s[0] == "cond":
            c = getattr(st.conditions, s[1])
            c.value, c.status = s[2], "confirmed"
    for s in p.start:
        if s[0] == "infer":  # plan_day の apply_args と同じ（LLM の推定 → inferred の観測）
            prefs.observe(st, s[1], 2.0 if s[2] > 0 else -1.0, cfg["W_INF"], status="inferred")
    for s in p.start:
        if s[0] == "chip":
            payload = plan(st, NOW, weather, PlanAction(kind="chip", chip_id=f"more:{s[1]}"), data=D)
            st = payload.plan_state
    if payload is None:
        payload = plan(st, NOW, weather, data=D)
    return payload.plan_state, payload


@dataclass
class SessionResult:
    persona: str
    day: str
    rounds: int
    accepted: bool
    unintended: int
    flips: int
    pref_agree: float  # 最後の嗜好（mean≥LIKED_MIN かつ avoid でない）と隠れた好みの一致（Jaccard）
    wrongly_avoided: int  # 隠れた好みが avoid になった数
    first_ids: list[str] = field(default_factory=list)
    last_ids: list[str] = field(default_factory=list)


def run_session(p: Persona, day: Date, cfg: dict) -> SessionResult:
    weather = rain(day) if cfg.get("weather") == "rain" else fair(day)
    st, payload = start_state(p, day, cfg, weather)
    tgt = target(p, st, weather)
    rng = random.Random(f"{p.name}|{day}|{cfg.get('seed', 0)}")
    flip = cfg.get("flip", 0.0)
    chipped = {s[1] for s in p.start if s[0] == "chip"}
    ids = _items(payload)
    first = list(ids)
    rounds = unintended = flips = 0
    ok = accepted(p, ids, tgt)
    while not ok and rounds < CAP:
        act, flipped = react(p, ids, chipped, tgt, rng, flip)
        if act is None:
            break
        flips += flipped
        if act.kind == "chip":
            chipped.add(act.chip_id[5:])
        payload = plan(st, NOW, weather, act, data=D)
        st = payload.plan_state
        new = _items(payload)
        target_id = act.activity_id if act.kind == "remove" else None
        unintended += sum(1 for a in ids if a != target_id and a not in new
                          and _ua(p, a) > 0)
        ids = new
        rounds += 1
        ok = accepted(p, ids, tgt)
    liked_now = {t for t, i in st.interests.items() if i.mean >= cfg["LIKED_MIN"] and not i.avoid}
    hl = _liked(p)
    jac = len(liked_now & hl) / len(liked_now | hl) if (liked_now | hl) else 1.0
    wa = sum(1 for t in hl if st.interests.get(t) and st.interests[t].avoid)
    return SessionResult(p.name, day.isoformat(), rounds if ok else CAP + 1, ok, unintended, flips, jac, wa,
                         first, ids)


# ---------------------------------------------------------------------------
# 集計
# ---------------------------------------------------------------------------


def _job(args):
    cfg, pi, di = args
    apply_cfg(cfg)
    return run_session(PERSONAS[pi], DATES[di], cfg)


def run_config(cfg: dict, pool=None, personas=None) -> list[SessionResult]:
    full = {**DEFAULTS, **cfg}
    pis = [i for i, p in enumerate(PERSONAS) if personas is None or p.name in personas]
    jobs = [(full, pi, di) for pi in pis for di in range(len(DATES))]
    if pool is None:
        return [_job(j) for j in jobs]
    return pool.map(_job, jobs, chunksize=4)


def summarize(rs: list[SessionResult]) -> dict:
    return {
        "n": len(rs),
        "M1_rounds": round(statistics.mean(r.rounds for r in rs), 3),
        "M2_unintended": round(statistics.mean(r.unintended for r in rs), 3),
        "M3_accept": round(sum(r.accepted for r in rs) / len(rs), 3),
        "pref_agree": round(statistics.mean(r.pref_agree for r in rs), 3),
        "wrongly_avoided": sum(r.wrongly_avoided for r in rs),
        "flips": sum(r.flips for r in rs),
    }


# ---------------------------------------------------------------------------
# プランの形の指標（雨の日版・午前の空き）
# ---------------------------------------------------------------------------

STATE_VARIANTS = [
    {}, {"youngest": "preschool"}, {"has_car": False}, {"effort": "easy"}, {"effort": "hard"},
    {"party_size": 1}, {"has_75plus": True},
]


def _shape_job(args):
    cfg, day_iso, vi, weather_kind, liked = args
    apply_cfg(cfg)
    day = Date.fromisoformat(day_iso)
    st = PlanState()
    st.conditions.visit_date.value, st.conditions.visit_date.status = day, "confirmed"
    for k, v in STATE_VARIANTS[vi].items():
        c = getattr(st.conditions, k)
        c.value, c.status = v, "confirmed"
    for t in liked:
        st.interests[t] = Interest(mean=2.0, n=2.0, status="confirmed")
    w = rain(day) if weather_kind == "rain" else fair(day)
    p = plan(st, NOW, w, data=D)
    acts = [s for s in p.slots if s.activity_id]
    by_slot = {s.slot for s in acts}
    return {
        "mode": p.mode, "n": len(acts),
        "w01": sum(1 for s in acts if D.activities[s.activity_id].weather <= 1),
        "free_ma": int(bool(acts) and ("morning" not in by_slot or "afternoon" not in by_slot)
                       and not any(s.span > 1 for s in acts)),
        "morning_empty": int(bool(acts) and "morning" not in by_slot and not any(s.span > 1 for s in acts)),
        "empty": int(not acts),
        "pairs": sum(1 for s in acts if s.order_in_slot == 2),
    }


def shape_metrics(cfg: dict, weather_kind: str, pool, step: int = 7) -> dict:
    full = {**DEFAULTS, **cfg}
    days = [(Date(2026, 10, 13) + timedelta(days=i)).isoformat() for i in range(0, 365, step)]
    likes = [(), ("faith_history",), ("wetland_forest", "water"), ("food",)]
    jobs = [(full, d, vi, weather_kind, lk) for d in days for vi in range(len(STATE_VARIANTS)) for lk in likes]
    rs = pool.map(_shape_job, jobs, chunksize=16)
    rr = [r for r in rs if r["mode"] == "rain"] if weather_kind == "rain" else rs
    n_items = sum(r["n"] for r in rr) or 1
    return {
        "plans": len(rr),
        "R1_w01_share": round(sum(r["w01"] for r in rr) / n_items, 3),
        "R2_free_morning_or_afternoon": round(sum(r["free_ma"] for r in rr) / len(rr), 3),
        "F1_morning_empty": round(sum(r["morning_empty"] for r in rr) / len(rr), 4),
        "empty_plans": sum(r["empty"] for r in rr),
        "items_per_plan": round(n_items / len(rr), 3),
        "pairs_per_plan": round(sum(r["pairs"] for r in rr) / len(rr), 3),
    }


def cpu_pool():
    import multiprocessing as mp
    return mp.get_context("fork").Pool(max(1, (os.cpu_count() or 2) - 2))


if __name__ == "__main__":  # 動作確認: 既定の設定で1回
    import json
    import time
    t = time.time()
    with cpu_pool() as pool:
        rs = run_config({}, pool)
    print(json.dumps(summarize(rs), ensure_ascii=False), f"{time.time() - t:.1f}s")
    by = {}
    for r in rs:
        by.setdefault(r.persona, []).append(r)
    for k, v in by.items():
        print(k, summarize(v))
