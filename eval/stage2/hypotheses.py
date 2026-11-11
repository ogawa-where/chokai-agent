"""模擬利用者では決められなかった［仮説］の値を、データと計画エンジンの集計で決める（README §6）。

    backend/.venv/bin/python eval/stage2/hypotheses.py season       # 例年の期間の境目: 年度の値とのずれ
    backend/.venv/bin/python eval/stage2/hypotheses.py sensitivity  # 季節タグ無し・タクシーだけ・境目の幅の感度
    backend/.venv/bin/python eval/stage2/hypotheses.py radius       # 地域内の2点の最大距離
    → eval/stage2/results/hypotheses.json（sensitivity は32コアで約1.5分）
"""
from __future__ import annotations

import itertools
import json
import math
import statistics
import sys
from datetime import date as Date
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim  # noqa: E402  （backend・tests を sys.path に入れる）

from app.schemas.plan import Interest, PlanState  # noqa: E402
from app.usecases.planning import gates, scoring  # noqa: E402
from app.usecases.planning.engine import plan  # noqa: E402
from planning_fakes import NOW, fair  # noqa: E402

OUT = Path(__file__).resolve().parent / "results" / "hypotheses.json"

# ---------------------------------------------------------------------------
# 1. 例年の期間の境目（§4.4）: 例年の値と、同じ境目の年度の値（実績・予定）のずれ
# ---------------------------------------------------------------------------
# (境目, 端, 例年の月日, 年度の値, 出典)。例年の月日は activities_seed.json の typical の窓、無ければ 09編の
# 「◯月上旬／中旬／下旬」をデータと同じ置き方（上旬=1日・中旬=11日・下旬=21日、月末=末日）で日にしたもの。
# 端 start は「年度の値 − 例年」が正（遅い開始）のとき、end は負（早い終了）のとき、例年の期間の中の日に
# 実際には閉じている（境目の「要確認」で覆う必要がある側）。
SEASON_OBS = [
    # 鳥海ブルーライン 全線開通（ACT-0605 例年 4/21〜11/5）09編 3.1 の複数年の実績
    ("ブルーライン全線開通", "start", "04-21", "2022-04-28", "09編3.1（N09-34）"),
    ("ブルーライン全線開通", "start", "04-21", "2023-04-28", "09編3.1（N09-17）"),
    ("ブルーライン全線開通", "start", "04-21", "2024-04-26", "09編3.1（N09-35）"),
    ("ブルーライン全線開通", "start", "04-21", "2025-04-25", "09編3.1"),
    ("ブルーライン全線開通", "start", "04-21", "2026-04-24", "09編3.1"),
    ("ブルーライン冬期閉鎖", "end", "11-05", "2025-11-04", "09編3.1（11/4 17時閉鎖）"),
    # 雪の回廊（ACT-0606 例年 4/21〜5/20。開始は秋田県側の部分開通、終了は夜間通行止めの解除の前日）
    ("雪の回廊（秋田県側開通）", "start", "04-21", "2026-04-17", "09編3.1"),
    ("雪の回廊（夜間通行止め解除）", "end", "05-20", "2023-05-18", "09編3.1（5/19 8時解除）"),
    ("雪の回廊（夜間通行止め解除）", "end", "05-20", "2024-05-16", "09編3.1（N09-35）"),
    ("雪の回廊（夜間通行止め解除）", "end", "05-20", "2026-05-17", "09編3.1（山形県側 5/18 8時解除）"),
    # 祓川（花立ゲート開放＝山開き。ACT-1008 例年 4/21〜10/31）
    ("花立ゲート開放（祓川）", "start", "04-21", "2025-04-25", "09編4.1"),
    ("花立ゲート開放（祓川）", "start", "04-21", "2026-04-24", "09編4.1（N09-26）"),
    ("祓川キャンプ場 終了", "end", "10-31", "2026-10-31", "ACT-1008 planned"),
    # 鳥海高原ライン（ACT-0121 例年 6/1〜11/4）09編 3.2
    ("鳥海高原ライン 開通", "start", "06-01", "2025-06-06", "09編3.2（N09-16）"),
    ("鳥海高原ライン 開通", "start", "06-01", "2026-06-01", "09編3.2（N09-24）"),
    ("鳥海高原ライン 閉鎖", "end", "11-04", "2024-11-05", "09編3.2（N09-31。15時閉鎖）"),
    ("鳥海高原ライン 閉鎖", "end", "11-04", "2025-11-04", "09編3.2（N09-30。15時閉鎖）"),
    # 鉾立の施設（秋田県の「主な利用期間 4月28日〜10月31日」＝例年の値。N09-98）
    ("鉾立ビジターセンター 開館", "start", "04-28", "2025-04-28", "09編6.1・ACT-0904"),
    ("鉾立ビジターセンター 開館", "start", "04-28", "2026-04-17", "09編6.1・ACT-0904"),
    ("鉾立ビジターセンター 閉館", "end", "10-31", "2025-10-31", "09編6.1・ACT-0904"),
    ("鉾立山荘 開設", "start", "04-28", "2026-04-24", "09編4・ACT-1006"),
    ("祓川ヒュッテ 開設", "start", "04-28", "2026-04-24", "09編4・ACT-1005"),
    # 山小屋・海水浴場（09編の旬の表記 → 年度の予定）
    ("滝の小屋 開設（6月下旬）", "start", "06-21", "2026-06-22", "09編2.1・4"),
    ("御室・御浜 開設（7月上旬）", "start", "07-01", "2026-07-03", "09編4"),
    ("御室・御浜 終了（8月末）", "end", "08-31", "2026-08-30", "09編4"),
    ("海水浴場 開設（7月中旬）", "start", "07-11", "2026-07-17", "09編6.3（西浜・釜磯）"),
    ("海水浴場 開設（7月中旬）", "start", "07-11", "2026-07-18", "09編6.3（象潟・飛島ほか）"),
    ("海水浴場 終了（8月中旬）", "end", "08-20", "2026-08-16", "09編6.3（遊佐・酒田・にかほ）"),
    ("矢島スキー場 終了（3月下旬）", "end", "03-21", "2026-03-22", "09編2.1・6.4"),
]
# 参考（境目の幅では覆わないもの。データの整備で扱う）
SEASON_NOTES = [
    "資料の間の食い違い: ブルーラインの閉鎖「11月上旬」と「11月中旬」（16b編）＝約10日。遅い側の資料なので"
    "例年の値（早い方）を使えば安全側",
    "資料の間の食い違い: 法体園地キャンプ場の公式「実質5月上旬〜11月中旬」と二次資料「6月上旬〜10月下旬」"
    "（09編6.2）＝約30日。二次資料は採らない（データの整備で解決）",
    "公表の期間と実際: スノーモビルランドは令和7年度「12月3日〜3月29日」の公表に対し3月4日で終了"
    "（09編6.4・N09-107）＝25日早い。年度の値（planned）の窓で、例年の境目の扱いの対象外",
]


def _deviation(kind: str, typical: str, actual: str) -> tuple[int, int]:
    """(ずれの日数（年度−例年）, 遅れる側のずれ（開始が遅い・終了が早いときの日数。逆向きは0）)。"""
    a = Date.fromisoformat(actual)
    t = Date(a.year, *map(int, typical.split("-")))
    dev = (a - t).days
    risk = max(0, dev) if kind == "start" else max(0, -dev)
    return dev, risk


def _pct(xs: list[int], q: float) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def season() -> dict:
    rows = []
    for name, kind, typ, act, src in SEASON_OBS:
        dev, risk = _deviation(kind, typ, act)
        rows.append({"boundary": name, "edge": kind, "typical": typ, "actual": act, "dev_days": dev,
                     "risk_days": risk, "source": src})
    risk = [r["risk_days"] for r in rows]
    absd = [abs(r["dev_days"]) for r in rows]
    # 境目の幅ごとに、覆えない（例年の期間の中で「要確認」にならないのに実際は閉じている）件数
    cover = {m: sum(1 for r in risk if r > m) for m in (0, 3, 5, 7, 10, 14)}
    # 境目の幅ごとに、例年の窓で「要確認」として枠に入れない日（体験×日）の数（2026-10-13〜の1年）
    edge_days = {}
    for m in (0, 7, 10, 14):
        gates.TYPICAL_EDGE_DAYS = m
        n = 0
        for a in sim.D.activities.values():
            for d in sim.DATES:
                n += gates.season_check(a, d)[0] == "edge"
        edge_days[m] = n
    gates.TYPICAL_EDGE_DAYS = 10
    out = {
        "n": len(rows), "rows": rows, "notes": SEASON_NOTES,
        "risk_p50": _pct(risk, 0.5), "risk_p90": _pct(risk, 0.9), "risk_max": max(risk),
        "abs_p50": _pct(absd, 0.5), "abs_p90": _pct(absd, 0.9), "abs_max": max(absd),
        "uncovered_by_margin": cover, "edge_activity_days_by_margin": edge_days,
    }
    print(json.dumps({k: v for k, v in out.items() if k not in ("rows", "notes")}, ensure_ascii=False))
    for r in rows:
        print(f"  {r['boundary']}\t{r['edge']}\t{r['typical']}\t{r['actual']}\t{r['dev_days']:+d}\t{r['risk_days']}")
    return out


# ---------------------------------------------------------------------------
# 2. 感度: 値を動かすと1年のプランがどれだけ変わるか
# ---------------------------------------------------------------------------
VARIANTS = [*sim.STATE_VARIANTS, {"has_car": False, "party_size": 1}, {"has_car": False, "youngest": "preschool"},
            {"has_car": False, "effort": "easy"}]
LIKES = [(), ("faith_history",), ("wetland_forest", "water"), ("food",), ("onsen",), ("mountain",)]
PARAMS = {
    "NO_SEASON_TAG": (scoring, (0.2, 0.25, 0.3, 0.35, 0.4, 0.5)),
    "TAXI_ONLY": (scoring, (0.75, 0.8, 0.85, 0.9, 0.95, 1.0)),
    "TYPICAL_EDGE_DAYS": (gates, (0, 7, 10, 14)),
}
CURRENT = {"NO_SEASON_TAG": scoring.NO_SEASON_TAG, "TAXI_ONLY": scoring.TAXI_ONLY,
           "TYPICAL_EDGE_DAYS": gates.TYPICAL_EDGE_DAYS}


def _plan_job(args):
    cfg, day_iso, vi, li = args
    for k, v in cfg.items():
        setattr(PARAMS[k][0], k, v)
    day = Date.fromisoformat(day_iso)
    st = PlanState()
    st.conditions.visit_date.value, st.conditions.visit_date.status = day, "confirmed"
    for k, v in VARIANTS[vi].items():
        c = getattr(st.conditions, k)
        c.value, c.status = v, "confirmed"
    for t in LIKES[li]:
        st.interests[t] = Interest(mean=2.0, n=2.0, status="confirmed")
    p = plan(st, NOW, fair(day), data=sim.D)
    acts = [s for s in p.slots if s.activity_id]
    D = sim.D
    return {
        "key": (day_iso, vi, li),
        "sig": tuple((s.slot, s.order_in_slot, s.activity_id) for s in acts),
        "area": p.area.id if p.area else None,
        "n": len(acts),
        "liked": sum(1 for s in acts if D.activities[s.activity_id].primary_tag in LIKES[li]),
        "untagged": sum(1 for s in acts if scoring.season_fit(D.activities[s.activity_id], day)[1] is None
                        and not [t for t in D.activities[s.activity_id].season_tags if t in scoring.SEASON_RANGES]),
        "in_season": sum(1 for s in acts if scoring.season_fit(D.activities[s.activity_id], day)[0] >= 1.0),
        "taxi_only": sum(1 for s in acts if s.access_notes and all(n.rule_id == "PLAN-TAXI" for n in s.access_notes)),
        "no_car": int(VARIANTS[vi].get("has_car") is False),
    }


def _run(pool, cfg: dict) -> dict:
    days = [(Date(2026, 10, 13) + timedelta(days=i)).isoformat() for i in range(365)]
    jobs = [(cfg, d, vi, li) for d in days for vi in range(len(VARIANTS)) for li in range(len(LIKES))]
    return {r["key"]: r for r in pool.map(_plan_job, jobs, chunksize=32)}


def _summ(rs: dict, base: dict) -> dict:
    vals = list(rs.values())
    items = sum(r["n"] for r in vals) or 1
    nc = [r for r in vals if r["no_car"]]
    nc_items = sum(r["n"] for r in nc) or 1
    liked_plans = [r for r in vals if r["key"][2] != 0]
    return {
        "plans": len(vals),
        "changed_plans": round(sum(1 for k, r in rs.items() if r["sig"] != base[k]["sig"]) / len(vals), 4),
        "changed_area": round(sum(1 for k, r in rs.items() if r["area"] != base[k]["area"]) / len(vals), 4),
        "items_per_plan": round(items / len(vals), 3),
        "liked_per_plan": round(statistics.mean(r["liked"] for r in liked_plans), 3),
        "untagged_share": round(sum(r["untagged"] for r in vals) / items, 4),
        "in_season_share": round(sum(r["in_season"] for r in vals) / items, 4),
        "taxi_only_share_no_car": round(sum(r["taxi_only"] for r in nc) / nc_items, 4),
        "empty_plans": sum(1 for r in vals if r["n"] == 0),
    }


def sensitivity() -> dict:
    out: dict = {"current": CURRENT}
    with sim.cpu_pool() as pool:
        base = _run(pool, dict(CURRENT))
        for k, (_, vals) in PARAMS.items():
            out[k] = {}
            for v in vals:
                rs = base if v == CURRENT[k] else _run(pool, {**CURRENT, k: v})
                out[k][str(v)] = s = _summ(rs, base)
                print(k, v, s, flush=True)
    return out


# ---------------------------------------------------------------------------
# 3. 地域内 20km（§2.3）
# ---------------------------------------------------------------------------

def _km(a, b) -> float:
    r = 6371.0
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp, dl = p2 - p1, math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def radius() -> dict:
    out = {}
    for area in sim.D.areas:
        ss = [s for s in sim.D.sites.values() if s.area == area]
        best = max(((_km(a, b), a.id, b.id) for a, b in itertools.combinations(ss, 2)), default=(0.0, None, None))
        out[area] = {"sites": len(ss), "max_km": round(best[0], 1), "pair": best[1:]}
        print(area, out[area])
    return out


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    res = json.loads(OUT.read_text()) if OUT.exists() else {}
    if which in ("all", "season"):
        res["season"] = season()
    if which in ("all", "radius"):
        res["radius"] = radius()
    if which in ("all", "sensitivity"):
        res["sensitivity"] = sensitivity()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
