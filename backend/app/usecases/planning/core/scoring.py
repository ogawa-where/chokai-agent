"""採点（docs/21 §5.1。12編 4.4 の式から、データの無い因子を外して重みを比例で配り直したもの）。

score(a) = (0.40·f_interest + 0.27·f_season + 0.20·f_effort + 0.13·f_narrative) × Π penalty
人気（採用数）では並べない（要件 §8.1）。f_narrative はプランの組み合わせで決まるので assemble が足す。
"""
from __future__ import annotations

import re
from datetime import date as Date
from datetime import timedelta

from app.catalog.activity_store import PREF_CODE, Activity
from app.usecases.i18n import t as _t
from app.usecases.planning.core.plan_context import EFFORT_CAPS, Hit, PlanContext

W_INTEREST = 0.40
# Design §4.4; check this split with the coverage eval.
W_EXP_SPLIT = 0.5
W_SEASON = 0.27
W_EFFORT = 0.20
W_NARRATIVE = 0.13

# 12編 2.9 の見ごろ（例年のレンジ）。月日の範囲で持つ。年をまたぐものは start > end
SEASON_RANGES: dict[str, tuple[tuple[int, int], tuple[int, int]]] = {
    "snow": ((12, 1), (3, 31)),            # 12月〜3月
    "thaw": ((4, 21), (5, 20)),            # 4月下旬〜5月中旬
    "fresh_green": ((5, 1), (6, 30)),      # 5月（山麓）／5月下旬〜6月（5合目）
    "alpine_flower": ((6, 21), (8, 20)),   # 6月下旬〜8月中旬
    "midsummer": ((7, 11), (8, 20)),       # 7月中旬〜8月中旬
    "autumn_leaves": ((9, 21), (10, 31)),  # 9月下旬〜10月下旬
    "salmon_run": ((9, 21), (1, 10)),      # 9月下旬〜1月上旬
    "sunrise": ((7, 1), (8, 31)),          # 御室参籠所の営業期間内
}
# 通年（sunset）・未確認（starry_sky）のタグは見ごろとして数えない（「今が見ごろ」の理由にしない）
SEASON_LABELS = {k: _t(f"season.{k}") for k in SEASON_RANGES}  # 雪・雪どけ・新緑…（英語は t(key, "en")）
# 季節タグ無しの f_season。1年×10条件×6嗜好（21,900プラン）の感度（eval/stage2/hypotheses.py sensitivity）:
# 0.2〜0.5 のどれでも好みの体験の数は同じ。0.25 以下ではタグ無しの体験の点が PAIR_MIN_SCORE を割って
# 2件目が減り（体験数／プラン 3.04→2.94、27〜30%のプランが変わる）、0.35 以上では見ごろの体験の割合が
# 下がる（35.9%→34.7〜34.5%）。2件目を減らさない値のうち見ごろの割合が最も高い 0.3 のまま
NO_SEASON_TAG = 0.3
# 車なしで乗合・鉄道が使えず、一般のタクシーだけで行く体験（実装メモ §13）。同じ感度: 0.75〜1.0 で
# 車なしのプランのタクシーだけの体験の割合が 52.7%〜59.0% とほぼ直線に動き、好みの体験の数・空のプランは
# 変わらない（段差が無い）。値は「定期の手段を先に」をどれだけ強くするかの判断で、データでは決まらないので 0.85 のまま
TAXI_ONLY = 0.85
SEASON_MARGIN_DAYS = 14
# 雨の日版の W2（屋外の短い散策）。§13.5 の 0.7［仮説］を、eval/stage2 の雨の日の365日×条件で
# {0.5,0.7,0.85,1.0} から決めた（W0・W1 の割合 0.562／0.540／0.540／0.536、自由時間の割合は同じ）
RAIN_OUTDOOR = 0.5


def days_to_range(d: Date, start: tuple[int, int], end: tuple[int, int]) -> int:
    """訪問日から見ごろの範囲までの日数（中なら0）。"""
    best = 10_000
    for y in (d.year - 1, d.year, d.year + 1):
        s = Date(y, *start)
        e = Date(y if end >= start else y + 1, *end)
        if s <= d <= e:
            return 0
        best = min(best, abs((s - d).days), abs((d - e).days))
    return best


def season_fit(act: Activity, d: Date) -> tuple[float, str | None]:
    """(f_season, 見ごろのタグ)。範囲の中＝1、前後14日＝0.5、外＝0。見ごろのタグが無ければ0.3。"""
    tags = [t for t in act.season_tags if t in SEASON_RANGES]
    if not tags:
        return NO_SEASON_TAG, None
    best, best_tag = 0.0, None
    for t in tags:
        gap = days_to_range(d, *SEASON_RANGES[t])
        v = 1.0 if gap == 0 else 0.5 if gap <= SEASON_MARGIN_DAYS else 0.0
        if v > best:
            best, best_tag = v, t
    return best, (best_tag if best >= 1.0 else None)


def _interest_value(ctx: PlanContext, tag: str | None) -> float:
    if tag is None:
        return 0.0
    i = ctx.interests.get(tag)
    m = i.mean if i else 0.0
    return (max(-1.0, min(2.0, m)) + 1.0) / 3.0  # −1〜+2 → 0〜1


def interest_fit(act: Activity, ctx: PlanContext) -> float:
    """主タグの嗜好を 0〜1 に写す。副タグは半分の重み（副タグだけが好みに合うときは半分の点）。

    加重平均にすると、どちらでもない副タグが主タグの一致を薄めてしまうので、大きい方を採る。
    """
    p = _interest_value(ctx, act.primary_tag)
    if act.secondary_tag:
        return max(p, 0.5 * _interest_value(ctx, act.secondary_tag))
    return p


def effort_fit(act: Activity, ctx: PlanContext) -> float:
    """体力の上限との差。ちょうど＝1、1段下＝0.7、2段以上下＝0.4（過小も減点）。"""
    fcap, _ = EFFORT_CAPS[ctx.effort]
    gap = fcap - act.fitness
    return 1.0 if gap <= 0 else 0.7 if gap == 1 else 0.4


_CROWD_RE = re.compile(r"(\d{1,2})月(\d{1,2})日[〜～-](?:(\d{1,2})月)?(\d{1,2})日")


def _crowded_peak(act: Activity, d: Date) -> bool:
    for c in act.raw.get("crowding") or []:
        if c.get("level") != "C4_peak":
            continue
        m = _CROWD_RE.search(c.get("period", ""))
        if not m:
            continue
        sm, sd, em, ed = int(m.group(1)), int(m.group(2)), int(m.group(3) or m.group(1)), int(m.group(4))
        if (sm, sd) <= (d.month, d.day) <= (em, ed):
            return True
    return False


def penalty(act: Activity, ctx: PlanContext, notices: list[Hit], rain_mode: bool,
            access: list[Hit] | None = None) -> float:
    """12編 4.4 のペナルティ乗数。"""
    p = 0.3 if ctx.avoid_previous and act.id in ctx.previous_activities else 1.0
    if "quiet" in ctx.preferences and act.raw.get("crowding"):
        p *= 0.5
    if "kids" in ctx.preferences:
        p *= 1.0 if act.difficulty == 1 and (act.dmax or 60) <= 60 else 0.5
    if act.confidence == "reported":
        p *= 0.7
    elif act.confidence == "conflicting":
        p *= 0.85
    as_of = [act.raw.get("as_of"), (act.raw.get("price") or {}).get("as_of")]
    oldest = min((Date.fromisoformat(x) for x in as_of if x), default=None)
    if oldest and (ctx.now.date() - oldest) >= timedelta(days=365):
        p *= 0.8
    pref = PREF_CODE.get(ctx.data.site_of(act).prefecture, "")
    # 雨でも外を歩くという明示の希望には、通常版の雨天減点を重ねない。
    if ctx.weather_mode != "fair" and not rain_mode and act.weather >= 3 and ctx.rainy(pref):
        p *= 0.5
    if rain_mode and act.weather >= 2:
        p *= RAIN_OUTDOOR  # 雨の日版では、屋内・雨でもよい体験（W0・W1）を屋外の散策より先に
    if sum(1 for h in notices if h.level == "caution") >= 3:
        p *= 0.9
    if _crowded_peak(act, ctx.day):
        p *= 0.9
    if access and all(h.rule.id == "PLAN-TAXI" for h in access):
        p *= TAXI_ONLY  # 車なしで、一般のタクシーでしか行けない
    return p


def experience_fit(act: Activity, ctx: PlanContext) -> float | None:
    known = {d: i.mean for d, i in ctx.values.items() if i.n > 0}
    if not known:
        return None
    tags = ctx.data.value_tags.get(act.id, {})
    denominator = sum(abs(m) for m in known.values())
    f = sum(m * tags.get(d, 0) / 2 for d, m in known.items()) / denominator if denominator else 0.0
    return max(0.0, min(1.0, f))


def base_score(act: Activity, ctx: PlanContext) -> dict[str, float | None]:
    """物語を除いた因子（重みをかける前）。"""
    # 計画41：明示の希望があるときだけ季節成分を3倍にする。成立判定は変えない。
    fs, _ = season_fit(act, ctx.day)
    return {"interest": interest_fit(act, ctx), "season": fs * (3 if ctx.peak_first else 1), "effort": effort_fit(act, ctx), "experience": experience_fit(act, ctx)}


def weighted(f: dict[str, float | None], narrative: float) -> float:
    interest = f["interest"]
    if f.get("experience") is not None:
        interest = W_EXP_SPLIT * interest + (1 - W_EXP_SPLIT) * f["experience"]
    return W_INTEREST * interest + W_SEASON * f["season"] + W_EFFORT * f["effort"] + W_NARRATIVE * narrative

