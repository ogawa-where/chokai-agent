"""1 日の行程を時刻順に探して組み立てる（成立するかを先に、好みは順位で比べる）"""

from __future__ import annotations

from collections.abc import Callable
from copy import copy
from dataclasses import dataclass, field, replace
from typing import Literal, Protocol, cast

from app.catalog.activity_store import PREF_CODE, Activity, LunchSpot
from app.usecases.planning.core import lunch as lunch_rules
from app.usecases.planning.core.dates import parse_hm
from app.usecases.planning.core.gates import (
    blueline_closed,
    evaluate,
    evening_ok,
    hours_rows,
    required_minutes,
    time_check,
)
from app.usecases.planning.core.lunch import area_rank, local_food, lunch_areas
from app.usecases.planning.core.origin import return_point
from app.usecases.planning.core.plan_context import DAY_START, Evaluated, Hit, PlanContext
from app.usecases.planning.core.progress import stage
from app.usecases.planning.core.scoring import W_NARRATIVE, base_score, penalty, season_fit, weighted
from app.usecases.planning.core.travel import origin_minutes, round5, travel_minutes

PEAK_TAGS = {"autumn_leaves", "fresh_green", "alpine_flower", "salmon_run", "snow"}


def in_peak(act: Activity, ctx: PlanContext) -> bool:
    """指定した見ごろタグが訪問日に最盛期の体験か"""
    fit, tag = season_fit(act, ctx.day)
    return fit == 1 and tag in PEAK_TAGS


@dataclass
class Item:
    start: int  # 0=午前 1=昼 2=午後
    span: int
    act: Activity | None = None  # None は空き（午前・午後＝自由時間、昼＝昼食・休憩）
    hits: list[Hit] = field(default_factory=list)  # 体験の注意（枠によらないもの＋枠の時刻のもの）
    access: list[Hit] = field(default_factory=list)
    factors: dict[str, float | None] = field(default_factory=dict)
    narrative: float = 0.0
    score: float = 0.0
    pinned: bool = False
    order: int = 1  # 枠の中の順番（1件目・2件目）
    begin: int | None = None  # 開始（分）。表示と検査に使う。None は枠の開始
    end: int | None = None  # 終了（分）。None は枠の終わり
    kind: Literal["activity", "lunch", "free"] = "activity"
    spot: LunchSpot | None = None
    travel: int | None = None
    travel_est: bool = False
    packed: bool = False
    lunch_checks: list[str] = field(default_factory=list)
    lunch_options: dict[str, LunchSpot | None] = field(default_factory=dict)
    multiplier: float = 1.0

    @property
    def is_free(self) -> bool:
        return self.kind == "free"


@dataclass
class Assembled:
    area: str
    mode: str  # fair|rain
    items: list[Item]
    total: float
    free_slots: int


@dataclass
class AssembleResult:
    plan: Assembled | None
    evals: dict[str, Evaluated]  # 採ったモードの判定結果（入れなかった体験に使う）
    other_area_ok: bool
    dropped_pins: list[str]
    rain_by_area: dict[str, bool]
    winter_road_closed: bool
    search_areas: list[str] = field(default_factory=list)  # 組んだ地域（固定・地域の指定で絞ったもの）
    count_unavailable: bool = False


def area_pref(ctx: PlanContext, area: str) -> str:
    site = next((s for s in ctx.data.sites.values() if s.area == area), None)
    return PREF_CODE.get(site.prefecture, "") if site else ""


def mode_for(ctx: PlanContext, area: str) -> str:
    if ctx.weather_mode in ("rain", "fair"):
        return ctx.weather_mode
    return "rain" if ctx.rainy(area_pref(ctx, area)) else "fair"


class Evaluator:
    """判定のキャッシュ（モードごと）"""

    def __init__(self, ctx: PlanContext):
        self.ctx = ctx
        self._cache: dict[str, dict[str, Evaluated]] = {}
        self._time: dict[tuple[str, int, int], list[Hit] | Hit] = {}

    def time(self, act: Activity, start: int, end: int) -> list[Hit] | Hit:
        k = (act.id, start, end)
        if k not in self._time:
            self._time[k] = time_check(act, self.ctx, start, end)
        return self._time[k]

    def all(self, mode: str) -> dict[str, Evaluated]:
        stage("availability")
        if mode not in self._cache:
            self._cache[mode] = {
                aid: evaluate(a, self.ctx, rain_mode=(mode == "rain"))
                for aid, a in sorted(self.ctx.data.activities.items())
            }
        return self._cache[mode]


def is_usable(ev: Evaluated, ctx: PlanContext) -> bool:
    a = ev.act
    return ev.block is None and a.id not in ctx.dismissed and a.primary_tag not in ctx.avoid


def _evening_fits(act, ctx, begin, end):
    return end <= ctx.base_end or (ctx.day_shape.evening_until is not None and evening_ok(act, ctx, begin, end))


def _includes_fit(items, includes, ctx):
    """午前・午後は行の枠、夕方は延長前の終わりを超える終了で判定する"""
    # 保持中の体験は時間に入る部分集合を選ぶので、その分の必須指定は緩める
    if ctx.day_shape.keep_only is not None:
        includes = {aid: when for aid, when in includes.items() if aid not in ctx.day_shape.keep_only}
    placed = {it.act.id: it for it in items if it.act}
    return all(
        aid in placed
        and (
            when == "any"
            or (when == "evening" and placed[aid].end > ctx.base_end)
            or (when == "morning" and placed[aid].start == 0)
            or (when == "afternoon" and placed[aid].start == 2)
        )
        for aid, when in includes.items()
    )


def _finalize(items, ctx, mode):
    acts = [it for it in items if it.act]
    parts = []
    for it in acts:
        narrative = float(any(set(it.act.narrative_ids) & set(o.act.narrative_ids) for o in acts if o is not it))
        parts.append((it.score + W_NARRATIVE * narrative * it.multiplier) * time_weight(it.act, ctx))
    # 3件目・4件目は点の低い順に EXTRA_WEIGHT 倍にする。数で埋めるだけの体験が価値に合う体験に勝たないように
    parts.sort(reverse=True)
    return sum(p * (1.0 if i < 2 else EXTRA_WEIGHT) for i, p in enumerate(parts))


LIKED_MIN = 1.0  # この平均以上の関心を「好み」として数える
SECONDARY_MATCH = 0.3  # 副タグの一致の数え方（主タグの一致1件が副タグ2件に勝つ）


def _liked(ctx: PlanContext) -> dict[str, float]:
    return {t: i.mean for t, i in ctx.interests.items() if i.mean >= LIKED_MIN and not i.avoid}


def pref_match(items: list[Item], ctx: PlanContext) -> float:
    """好みの一致の量。好みの関心に合う体験を、重みつきで数える

    合計点だけで比べると、短い体験が多い地域が好みにぴったり合う体験の地域に勝ってしまうので、合計点より先に比べる。
    """
    liked = _liked(ctx)
    if not liked:
        return 0.0
    total = 0.0
    for it in items:
        a = it.act
        if a is None:
            continue
        m = 1.0 if a.primary_tag in liked else SECONDARY_MATCH if a.secondary_tag in liked else 0.0
        w = time_weight(a, ctx)
        total += m * w
    return total


def value_cover(items: list[Item], ctx: PlanContext) -> float:
    """本人が選んだ体験価値（chosen_values）のうち、中心（タグ 2）の体験がプランにあるものの数

    体験が増えると価値に合う1件の点が数で薄まるので、pref_match と同じ段で数える。"""
    tags = ctx.data.value_tags
    return float(sum(any(tags.get(it.act.id, {}).get(v, 0) >= 2 for it in items if it.act) for v in ctx.chosen_values))


def pref_coverage(items: list[Item], ctx: PlanContext) -> float:
    """好みの関心のうち、プランに入っているものの数（種類で数える。副タグだけなら SECONDARY_MATCH）

    件数だけで比べると、好みを足したときに前の好みの体験が全部入れ替わるので、種類の数を件数より先に比べる。
    """
    liked = _liked(ctx)
    if len(liked) < 2:
        return 0.0
    cov: dict[str, float] = {}
    for it in items:
        a = it.act
        if a is None:
            continue
        if a.primary_tag in liked:
            cov[a.primary_tag] = 1.0
        if a.secondary_tag in liked:
            cov[a.secondary_tag] = max(cov.get(a.secondary_tag, 0.0), SECONDARY_MATCH)
    return sum(cov.values())


def rain_fullness(items: list[Item], mode: str) -> int:
    """雨の日版で、屋内などの体験で埋まった時間（分）。晴れの日版は常に一日分

    雨の日は候補が少なく、点の高い体験だけの地域が、雨でも楽しめる体験で埋まる地域に勝つことがあるので、点より先に比べる。
    """
    if mode != "rain":
        return 24 * 60  # 晴れの日版は「埋まっている」とみなす（雨の日版の分と比べて負けないように）
    return sum(
        required_minutes(it.act)
        for it in items
        if it.act and (it.act.indoor_outdoor == "indoor" or it.act.weather <= 1)
    )


def time_weight(act, ctx=None) -> float:
    """体験の重み（所要の帯 D1・D2＝1、D3＝2、D4＝3）

    所要に比例させると、長い体験が1日を必ず占めたり短い見学が散策に負けたりするので、帯ごとの段階にしている。"""
    return {1: 1.0, 2: 1.0, 3: 2.0, 4: 3.0}.get(act.band, 1.0)


EXTRA_WEIGHT = 0.5  # 3件目からの重み
W_LUNCH_SPOT = 0.3  # 体験に絡むお昼の場所が入る組に足す点
LUNCH_RERANK_PER_AREA = 12  # お昼の場所まで決めて比べ直す、地域ごとの上位の組の数（速さのため）
LUNCH_LATEST = 13 * 60  # 組むときのお昼の開始の遅い側（お昼の場所への寄り道で 13:30 までずれてよい）
PACKED_MIN_MINUTES = 300  # これ以上の体験だけ「行程の途中でお昼」。短い体験は昼の前か後に置く
SLOW_MAX_MINUTES = 240  # のんびりの日に入れる体験の所要の上限（固定した体験は別）

# ペースごとの（体験の件数の上限, 移動の間隔の分, 埋めるべき所要の下限の分）
PACE_TABLE = {"slow": (2, 20, 60), "normal": (3, 10, 150), "full": (4, 0, 210)}
FILL_TRAVEL_CAP = 40  # 午後に隣の地域へ移る上限（分）
CANDIDATE_LIMIT = 12


def pace_for(ctx):
    if ctx.day_shape.pace:
        return ctx.day_shape.pace
    values = set(ctx.chosen_values)
    if "rest" in values and "move" not in values:
        return "slow"
    if ("move" in values and "rest" not in values) or ctx.effort == "hard":
        return "full"
    return "normal"


def travel_leg(ctx, a, b):
    stage("travel")
    if not a and b and ctx.origin:
        m, est = origin_minutes(ctx.data, ctx.origin, b)
        return round5(m), est
    if a and not b and return_point(ctx):
        m, est = origin_minutes(ctx.data, return_point(ctx), a)
        return round5(m), est
    if not a or not b:
        return 0, False
    m, est = travel_minutes(ctx.data, a, b)
    return round5(m), est


def item_site(it):
    return it.act.first_site if it.act else it.spot.site_id if it.spot else None


def lunch_choice(items, ctx, position, named=None, search_areas=None):
    focus = lunch_areas(items, ctx, search_areas)
    lunch = next((it for it in items if it.kind == "lunch"), None)
    if lunch is None or lunch.packed:
        return None
    stage("lunch")
    # お昼の前後の体験の場所
    prev = next((it for it in reversed(items[: items.index(lunch)]) if it.act), None)
    nxt = next((it for it in items[items.index(lunch) + 1 :] if it.act), None)
    a, b = item_site(prev) if prev else None, item_site(nxt) if nxt else None
    # お昼の場所の候補を、寄り道の長さ・営業・後ろの体験が間に合うかで絞る
    choices = []
    for spot in ctx.data.lunch_spots.values():
        if (named and spot.id != named) or (not named and spot.named_only):
            continue
        rank = area_rank(ctx.data.sites[spot.site_id].area, focus)
        if not named and rank == 2:
            continue
        ab = travel_leg(ctx, a, b)[0]
        am = travel_leg(ctx, a, spot.site_id)[0]
        mb = travel_leg(ctx, spot.site_id, b)[0]
        added = am + mb - ab
        if added > (60 if named else 30 + ctx.day_shape.lunch_search_extra):
            continue
        begin = max(lunch.begin, prev.end + am if prev else ctx.start + am)
        if begin > (750 if ctx.preferences else 810) or begin + 60 + travel_leg(ctx, spot.site_id, None)[0] > ctx.end:
            continue
        ok, checks = lunch_rules.spot_open(spot, ctx, begin, begin + 60)
        if not ok:
            continue
        # お昼の場所を決めたら、その後ろの体験の時刻だけ組み直す
        suffix, clock, last = [], begin + 60, spot.site_id
        valid = True
        for it in items[items.index(lunch) + 1 :]:
            if not it.act:
                continue
            m, est = travel_leg(ctx, last, it.act.first_site)
            start = max(it.begin, clock + m + (PACE_TABLE[pace_for(ctx)][1] if suffix else 0))
            need = required_minutes(it.act)
            hits = time_check(it.act, ctx, start, start + need)
            if (
                start + need + travel_leg(ctx, it.act.first_site, None)[0] > ctx.end
                or isinstance(hits, Hit)
                or not _evening_fits(it.act, ctx, start, start + need)
            ):
                valid = False
                break
            suffix.append(
                replace(
                    it,
                    begin=start,
                    end=start + need,
                    travel=m,
                    travel_est=est,
                    hits=[h for h in it.hits if h not in hits] + hits,
                )
            )
            clock, last = start + need, it.act.first_site
        if not valid:
            continue
        cost = (
            travel_leg(ctx, ctx.day_shape.lunch_near, spot.site_id)[0]
            if ctx.day_shape.lunch_near
            else am
            if position == "morning"
            else mb
            if position == "afternoon"
            else added
        )
        if ctx.day_shape.lunch_near and cost > (60 if named else 30 + ctx.day_shape.lunch_search_extra):
            continue
        value = sum(spot.value_tags.get(v, 0) for v in ctx.chosen_values)
        outside_selected = int(bool(ctx.selected_areas) and ctx.data.sites[spot.site_id].area not in ctx.selected_areas)
        local_miss = int("local_food" in ctx.preferences and not local_food(spot))
        choices.append(((outside_selected, local_miss, rank, cost, -value, spot.id), spot, begin, checks, suffix))
    return min(choices, key=lambda x: x[0]) if choices else None


def finish(items, ctx, search_areas=None):
    items = [copy(it) for it in items]
    lunch = next((it for it in items if it.kind == "lunch"), None)
    if lunch and ctx.day_shape.lunch_packed:
        lunch.packed = True
    if lunch and not lunch.packed:
        pos = ctx.day_shape.lunch_position or "between"
        i = items.index(lunch)
        has_prev = any(it.act for it in items[:i])
        has_next = any(it.act for it in items[i + 1 :])
        # 前（午前）か次（午後）の体験が無い位置は選択肢にしない（午後が自由時間の日に「午後の近く」を出さない）
        want = [
            p for p, ok in (("between", has_prev and has_next), ("morning", has_prev), ("afternoon", has_next)) if ok
        ]
        choices = {
            p: lunch_choice(items, ctx, p, search_areas=search_areas)
            for p in ("between", "morning", "afternoon")
            if p in want or p == pos
        }
        lunch.lunch_options = {p: c[1] if c else None for p, c in choices.items()}
        choice = (
            lunch_choice(items, ctx, pos, ctx.day_shape.lunch_spot, search_areas)
            if ctx.day_shape.lunch_spot
            else choices[pos]
        )
        if choice:
            _, lunch.spot, lunch.begin, lunch.lunch_checks, suffix = choice
            lunch.end = lunch.begin + 60
            items = items[: items.index(lunch) + 1] + suffix
        else:
            lunch.lunch_checks = (
                ["lunch.named_unavailable"]
                if ctx.day_shape.lunch_spot
                else ["lunch.none_near"]
                if ctx.data.lunch_spots
                else []
            )
    # 移動は、空き行をまたいで直前の場所のある行から数える
    prev = None
    for it in items:
        site = item_site(it)
        if site:
            if prev or ctx.origin:
                it.travel, it.travel_est = travel_leg(ctx, prev, site)
            prev = site
    # 体験の間に 60 分以上の空きがあれば自由時間の行を入れる
    out, clock = [], ctx.start
    first_located = True
    for it in items:
        if it.packed:
            out.append(it)
            continue
        gap_start, gap_end = clock, it.begin - (it.travel or 0)
        if first_located and item_site(it) and ctx.origin:
            # 最初の場所での待ちは、出発地から着いたあとに始まる
            gap_start, gap_end = clock + (it.travel or 0), it.begin
        if item_site(it):
            first_located = False
        if gap_end - gap_start >= 60:
            out.append(
                Item(start=0 if it.kind == "lunch" else it.start, span=1, kind="free", begin=gap_start, end=gap_end)
            )
        out.append(it)
        clock = it.end
    free_end = min(ctx.base_end, ctx.end - travel_leg(ctx, prev, None)[0])
    # 帰りの行があるときは最後の自由時間を出さない（帰着の時刻と食い違うため）
    returning = bool(return_point(ctx) and prev)
    if free_end - clock >= 90 and not returning:
        out.append(Item(start=0 if clock < 720 else 2, span=1, kind="free", begin=clock, end=free_end))
    orders = {}
    for it in out:
        orders[it.start] = orders.get(it.start, 0) + 1
        it.order = orders[it.start]
    return out


def spare_minutes(plan, ctx):
    rows = [it for it in plan.items if it.act or it.kind == "lunch"]
    last = max(rows, key=lambda it: it.end)
    located = [it for it in rows if item_site(it)]
    return ctx.end - last.end - (travel_leg(ctx, item_site(located[-1]), None)[0] if located else 0)


def unused_minutes(items, ctx):
    """窓のうち、体験・お昼・移動（出発地との往復を含む）で埋まっていない分。順位だけに使う

    帰着の余りだけで比べると、朝に長い自由時間を置いて午後に寄せた組が「一日を使う」組に見えるため。"""
    rows = [it for it in items if it.act or it.kind == "lunch"]
    if not rows:
        return ctx.end - ctx.start
    covered = sum(it.end - it.begin for it in rows if not it.packed) + sum(it.travel or 0 for it in rows)
    located = [it for it in rows if item_site(it)]
    if located and return_point(ctx):
        covered += travel_leg(ctx, item_site(located[-1]), None)[0]
    return ctx.end - ctx.start - covered


def preference_key(plan, ctx):
    acts = [it for it in plan.items if it.act]
    minimum = min(PACE_TABLE[pace_for(ctx)][2], (ctx.end - ctx.start) / 2)
    diff = sum(
        abs(sum(it.start == (0 if p == "morning" else 2) for it in acts) - n) for p, n in ctx.day_shape.counts.items()
    )
    return (
        diff,
        sum(required_minutes(it.act) for it in acts) < minimum,
        -pref_coverage(plan.items, ctx),
        -pref_match(plan.items, ctx) - value_cover(plan.items, ctx),
    )


def extensions(plan, ctx, evaluator, *, offer=False, only=None, excluded=()):
    """確定済みの行の後ろに置ける体験の候補（組, 追加の移動, 移動）。成立判定と時刻の検査は地域ごと"""
    rows = [it for it in plan.items if not it.is_free]
    acts = [it for it in rows if it.act]
    if not acts:
        return []
    if offer and len(acts) >= PACE_TABLE[pace_for(ctx)][0] + 1:
        return []
    last = acts[-1]
    end = max(it.end for it in rows)
    located = next(it for it in reversed(rows) if item_site(it))
    used = {it.act.id for it in acts}
    sites = {it.act.first_site for it in acts}
    areas = {ctx.data.site_of(it.act).area for it in acts}
    out = []
    for a in ctx.data.activities.values():
        area = ctx.data.site_of(a).area
        if ctx.selected_areas and area not in ctx.selected_areas:
            continue
        if only and a.id != only:
            continue
        if a.id in used or a.first_site in sites or sum(it.act.primary_tag == a.primary_tag for it in acts) >= 2:
            continue
        # 自動の補充だけ地域の絞り込み（地名・「ほかの地域で」）を守る。寄り道の提案は本人が選ぶので、帰り道の別の地域も出す
        if not offer and area in excluded:
            continue
        if not offer and len(areas | {area}) > 2:
            continue
        if pace_for(ctx) == "slow" and required_minutes(a) > SLOW_MAX_MINUTES:
            continue
        mode = mode_for(ctx, area)
        ev = evaluator.all(mode)[a.id]
        if not is_usable(ev, ctx):
            continue
        travel, estimated = travel_leg(ctx, item_site(located), a.first_site)
        transition = travel_leg(ctx, last.act.first_site, a.first_site)[0]
        if not offer and area != ctx.data.site_of(last.act).area and transition > FILL_TRAVEL_CAP:
            continue
        extra = (
            travel_leg(ctx, last.act.first_site, a.first_site)[0]
            + travel_leg(ctx, a.first_site, None)[0]
            - travel_leg(ctx, last.act.first_site, None)[0]
        )
        if offer and extra > 30:
            continue
        begin = end + travel + PACE_TABLE[pace_for(ctx)][1]
        if not offer:
            begin = max(begin, 720)
        need = required_minutes(a)
        if begin + need + travel_leg(ctx, a.first_site, None)[0] > ctx.end or not _evening_fits(
            a, ctx, begin, begin + need
        ):
            continue
        hits = evaluator.time(a, begin, begin + need)
        if isinstance(hits, Hit):
            continue
        tag = ctx.day_shape.period_tags.get("afternoon")
        if tag and tag not in (a.primary_tag, a.secondary_tag):
            continue
        factors = base_score(a, ctx)
        notices = [*ev.notices, *hits]
        mult = penalty(a, ctx, notices, rain_mode=mode == "rain", access=ev.access)
        it = Item(
            2,
            1,
            a,
            notices,
            list(ev.access),
            factors,
            begin=begin,
            end=begin + need,
            travel=travel,
            travel_est=estimated,
            multiplier=mult,
            score=weighted(factors, 0) * mult,
        )
        candidate = replace(plan, items=rows + [it])
        candidate.total = _finalize(candidate.items, ctx, plan.mode)
        out.append((candidate, extra, travel))
    return out


def fill_afternoon(plan, ctx, evaluator, verify_fn, cap, excluded):
    """長い日の空きを、元の体験を保ったまま午後の近隣地域で補う"""
    best = plan

    def visit(current):
        nonlocal best
        if len([it for it in current.items if it.act]) >= cap:
            return
        for candidate, _, _ in extensions(current, ctx, evaluator, excluded=excluded):
            if verify_fn(candidate, ctx):
                continue
            if preference_key(candidate, ctx) <= preference_key(plan, ctx) and spare_minutes(
                candidate, ctx
            ) < spare_minutes(best, ctx):
                best = candidate
            visit(candidate)

    visit(plan)
    return best


class _Placed(Protocol):
    """体験の入った行（act が None でないと分かっているもの）。型を絞るための名前"""

    act: Activity
    start: int
    begin: int | None


@dataclass
class _Brief:
    """組む前に決まる条件（件数の上限・間隔・固定と追加の体験・探す地域）。探索の間は変えない"""

    cap: int
    gap: int
    minimum: float
    slow: bool
    pins: dict[str, str]
    includes: dict[str, str]
    dropped: list[str]
    required_order: list[str]
    required_ids: set[str]
    search_areas: list[str]
    keep: list[str] | None
    lunch_required: bool


def _wish_usable(ctx: PlanContext, evaluator: Evaluator, aid: str) -> bool:
    a = ctx.data.activities.get(aid)
    return bool(a) and is_usable(evaluator.all(mode_for(ctx, ctx.data.site_of(a).area))[aid], ctx)


def _pace_limits(ctx: PlanContext) -> tuple[int, int, float, bool]:
    """ペースと日の長さ・件数の指定から、件数の上限・移動の間隔・所要の下限・のんびりかを決める"""
    cap, gap, minimum = PACE_TABLE[pace_for(ctx)]
    slow = pace_for(ctx) == "slow"
    counts = ctx.day_shape.counts
    if counts:
        cap = min(4, max(cap, sum(counts.values())))
    if ctx.end - ctx.start < 240:
        cap = min(cap, 2)
    minimum = min(minimum, (ctx.end - ctx.start) / 2)
    return cap, gap, minimum, slow


def _search_areas_for(
    ctx: PlanContext, areas: list[str], excluded_areas: list[str], required_ids: set[str]
) -> list[str]:
    pin_areas = {ctx.data.site_of(ctx.data.activities[aid]).area for aid in required_ids}
    search_areas = sorted(pin_areas) if required_ids else ([a for a in areas if a not in excluded_areas] or areas)
    if ctx.day_shape.edit_area in ctx.data.areas:
        search_areas = [ctx.day_shape.edit_area]
    # 保持する体験があるときは、別の体験を足さず元の体験を地域をまたいで探す
    keep = ctx.day_shape.keep_only
    if keep:
        search_areas = [ctx.day_shape.edit_area or ctx.data.site_of(ctx.data.activities[keep[0]]).area]
    if ctx.selected_areas:
        search_areas = [a for a in ctx.selected_areas if a not in excluded_areas]
    return search_areas


def _make_brief(
    ctx: PlanContext, evaluator: Evaluator, pinned_ids: dict[str, str], excluded_areas: list[str], areas: list[str]
) -> _Brief:
    cap, gap, minimum, slow = _pace_limits(ctx)
    dropped, pins = [], {}
    for period, aid in pinned_ids.items():
        if _wish_usable(ctx, evaluator, aid):
            pins[period] = aid
        else:
            dropped.append(aid)
    includes = {}
    for aid, when in ctx.day_shape.include.items():
        if _wish_usable(ctx, evaluator, aid):
            includes[aid] = when
        else:
            dropped.append(aid)
    required_order = list(
        dict.fromkeys([*pins.values(), *includes])
    )  # 固定→追加済みの順（set の反復順は seed で変わる）
    required_ids = set(required_order)
    search_areas = _search_areas_for(ctx, areas, excluded_areas, required_ids)
    keep = ctx.day_shape.keep_only
    if keep:
        cap = max(cap, len(keep))
    lunch_required = ctx.start < 720 and ctx.end >= 810 and not ctx.day_shape.lunch_skip
    return _Brief(
        cap,
        gap,
        minimum,
        slow,
        pins,
        includes,
        dropped,
        required_order,
        required_ids,
        search_areas,
        keep,
        lunch_required,
    )


@dataclass
class _Area:
    """探す地域 1 つ分の入力（地域名・天気のモード・候補・体験ごとの基礎点）"""

    name: str
    mode: str
    cands: list[Evaluated]
    factors: dict[str, dict[str, float | None]]


class _AreaSearch:
    """1 つの地域について、時刻順に体験を並べる全探索。完成した組は ranked に（順位キー, 組）で足す"""

    def __init__(
        self, ctx: PlanContext, evaluator: Evaluator, brief: _Brief, area: _Area, ranked: list[tuple[tuple, Assembled]]
    ):
        self.ctx, self.evaluator, self.brief, self.ranked = ctx, evaluator, brief, ranked
        self.area, self.mode, self.cands, self.factors = area.name, area.mode, area.cands, area.factors
        self.opens_by_id = {
            ev.act.id: [parse_hm(r.get("open")) for r in hours_rows(ev.act, ctx.day)] for ev in self.cands
        }
        self.duration = {ev.act.id: required_minutes(ev.act) for ev in self.cands}
        self.leg_cache: dict[tuple[str | None, str | None], tuple[int, bool]] = {}
        self.penalty_cache: dict[tuple[str, int], float] = {}

    def leg(self, src: str | None, dst: str | None) -> tuple[int, bool]:
        key = (src, dst)
        if key not in self.leg_cache:
            self.leg_cache[key] = travel_leg(self.ctx, src, dst)
        return self.leg_cache[key]

    def record(self, items: list[Item], acts: list[_Placed]) -> None:
        """条件（固定・追加・好みのタグ）を満たす完成した組を、順位キーを付けて ranked に足す"""
        ctx, brief, counts, mode = self.ctx, self.brief, self.ctx.day_shape.counts, self.mode
        present = {it.act.id: "morning" if it.start == 0 else "afternoon" for it in acts}
        if (
            all(
                aid in present and (p == "lunch" or present[aid] == p)
                for p, aid in brief.pins.items()
                if brief.keep is None or aid not in brief.keep
            )
            and _includes_fit(items, brief.includes, ctx)
            and (
                not ctx.day_shape.want_tags
                or any(
                    it.act.id not in ctx.day_shape.include
                    and set(ctx.day_shape.want_tags) & {it.act.primary_tag, it.act.secondary_tag}
                    for it in acts
                )
            )
        ):
            diff = sum(abs(sum(it.start == (0 if p == "morning" else 2) for it in acts) - n) for p, n in counts.items())
            total = _finalize(items, ctx, mode)
            occupied = sum(required_minutes(it.act) for it in acts)
            key = (
                diff,
                occupied < brief.minimum,
                -pref_coverage(items, ctx),
                -pref_match(items, ctx) - value_cover(items, ctx),
                *((unused_minutes(items, ctx) >= 90,) if ctx.end - ctx.start >= 360 else ()),
                -rain_fullness(items, mode),
                -total,
                tuple((it.act.id, it.begin) for it in acts),
                self.area,
            )
            self.ranked.append((key, Assembled(self.area, mode, list(items), total, 0)))

    def start_times(self, a: Activity, acts: list[_Placed], begin: int, need: int) -> list[int]:
        """体験を始められる時刻の候補（到着直後に加え、営業開始・日の出・夕方の指定まで待つ場合）"""
        ctx = self.ctx
        # 早い出発の最初の体験だけは、営業開始まで待てる
        opens = self.opens_by_id[a.id]
        wait_until = ctx.end if not acts and ctx.start < DAY_START else begin + 60
        starts = sorted({begin, *(o for o in opens if o is not None and begin <= o <= wait_until)})
        if a.indoor_outdoor != "indoor" and begin <= ctx.sun.sunrise:
            starts = sorted(set(starts) | {ctx.sun.sunrise})
        # 夕方の指定は、到着が早くても延長前の終わりまで待てる
        if self.brief.includes.get(a.id) == "evening" and ctx.day_shape.evening_until is not None:
            starts = sorted(set(starts) | {max(begin, ctx.base_end)})
        return starts

    def first_fit(self, a: Activity, acts: list[_Placed], begin: int, need: int) -> tuple[int, list[Hit]] | None:
        """時間・営業・夕方の条件を満たす最初の開始時刻と、そのときの注意（なければ None）"""
        ctx = self.ctx
        for start in self.start_times(a, acts, begin, need):
            if self.brief.includes.get(a.id) == "evening" and start + need <= ctx.base_end:
                continue
            if start + need + self.leg(a.first_site, None)[0] > ctx.end or not _evening_fits(
                a, ctx, start, start + need
            ):
                continue
            h = self.evaluator.time(a, start, start + need)
            if not isinstance(h, Hit):
                return start, h
        return None

    def make_item(
        self,
        ev: Evaluated,
        hit: list[Hit],
        begin: int,
        need: int,
        packed: bool,
        period: str,
        m: int,
        est: bool,
        last_site: str | None,
    ) -> Item:
        a, ctx = ev.act, self.ctx
        start_slot = 0 if period == "morning" else 2
        span = 3 if packed else 1
        it = Item(
            start_slot,
            min(3 - start_slot, span),
            a,
            [*ev.notices, *hit],
            list(ev.access),
            self.factors[a.id],
            pinned=a.id in self.brief.pins.values(),
            begin=begin,
            end=begin + need,
            travel=m if last_site else None,
            travel_est=est,
        )
        pk = a.id, sum(h.level == "caution" for h in it.hits)
        if pk not in self.penalty_cache:
            self.penalty_cache[pk] = penalty(a, ctx, it.hits, rain_mode=self.mode == "rain", access=it.access)
        it.multiplier = self.penalty_cache[pk]
        it.score = weighted(it.factors, 0) * it.multiplier
        return it

    def rec(
        self,
        items: list[Item],
        clock: int,
        last_site: str | None,
        used: set[str],
        sites: set[str],
        tags: dict[str, int],
        ate: bool,
    ) -> None:
        ctx, brief = self.ctx, self.brief
        acts = cast("list[_Placed]", [it for it in items if it.act])
        if acts and (ate or not brief.lunch_required):
            self.record(items, acts)
        if not ate and brief.lunch_required:
            begin = max(690, clock)
            if begin <= LUNCH_LATEST and begin + 60 <= ctx.end:
                self.rec(
                    items + [Item(1, 1, kind="lunch", begin=begin, end=begin + 60)],
                    begin + 60,
                    last_site,
                    used,
                    sites,
                    tags,
                    True,
                )
        if len(acts) >= brief.cap:
            return
        for ev in self.cands:
            a = ev.act
            if a.id in used or a.first_site in sites or tags.get(a.primary_tag, 0) >= 2:
                continue
            if brief.slow and self.duration[a.id] > SLOW_MAX_MINUTES and a.id not in brief.pins.values():
                continue
            m, est = self.leg(last_site, a.first_site)
            begin = clock + m + (brief.gap if acts else 0)
            need = self.duration[a.id]
            fit = self.first_fit(a, acts, begin, need)
            if fit is None:
                continue
            begin, hit = fit
            packed = (
                not ate and a.band in (3, 4) and need >= PACKED_MIN_MINUTES and begin <= 720 and begin + need >= 780
            )
            if brief.lunch_required and not ate and not packed and begin + need > LUNCH_LATEST:
                continue
            period = "afternoon" if ate else "morning"
            if not brief.lunch_required:
                period = "morning" if begin < 720 else "afternoon"
            tag = ctx.day_shape.period_tags.get(period)
            if tag and tag not in (a.primary_tag, a.secondary_tag):
                continue
            it = self.make_item(ev, hit, begin, need, packed, period, m, est, last_site)
            extra = [Item(1, 1, kind="lunch", begin=720, end=780, packed=True)] if packed else []
            self.rec(
                items + [it] + extra,
                begin + need,
                a.first_site,
                used | {a.id},
                sites | {a.first_site},
                {**tags, a.primary_tag: tags.get(a.primary_tag, 0) + 1},
                ate or packed,
            )


def _rerank_by_lunch(
    ranked: list[tuple[tuple, Assembled]], ctx: PlanContext, search_areas: list[str]
) -> tuple[list[tuple[tuple, Assembled]], set[int]]:
    """上位の組はお昼の場所まで決めてから比べ直す（体験に絡むお昼が入る組に W_LUNCH_SPOT を足す）。戻りは（並べ直した組, お昼まで決め済みの組の id）"""
    head, per_area, rest = [], {}, []
    for key, candidate in ranked:
        # 地域ごとに上位 LUNCH_RERANK_PER_AREA 組だけ比べ直す（1つの地域が上位を埋めて、ほかの地域の組がお昼の点を受けられないのを避ける）
        if per_area.get(candidate.area, 0) < LUNCH_RERANK_PER_AREA:
            per_area[candidate.area] = per_area.get(candidate.area, 0) + 1
            head.append((key, candidate))
        else:
            rest.append((key, candidate))
    rerank, head = head, []
    d = ctx.day_shape
    lunch_wish = bool(d.lunch_spot or d.lunch_near or d.lunch_position or "local_food" in ctx.preferences)
    for key, candidate in rerank:
        candidate.items = finish(candidate.items, ctx, search_areas)
        if ctx.end - ctx.start >= 360:
            key = (*key[:4], unused_minutes(candidate.items, ctx) >= 90, *key[5:])
        bonus = (
            W_LUNCH_SPOT
            if any(
                it.kind == "lunch" and it.spot and ("local_food" not in ctx.preferences or local_food(it.spot))
                for it in candidate.items
            )
            else 0.0
        )
        candidate.total += bonus
        # 本人がお昼の場所・位置・近くを言ったら、お昼の場所が入る組を先にする（件数の指定・埋まった時間の段は先のまま）
        miss = int(lunch_wish and not bonus)
        score_index = 6 if ctx.end - ctx.start >= 360 else 5
        head.append(
            (
                (*key[:2], miss, *key[2:score_index], -round(-key[score_index] + bonus, 9), *key[score_index + 1 :]),
                candidate,
            )
        )
    head.sort(key=lambda x: x[0])
    return head + sorted(rest, key=lambda x: x[0]), {id(candidate) for _, candidate in head}


def _choose(
    ranked: list[tuple[tuple, Assembled]], finished: set[int], brief: _Brief, ctx: PlanContext, verify_fn: Callable
) -> tuple[Assembled | None, tuple | None]:
    """順位の高い組から、お昼を決めて検証を通る最初の組を選ぶ。戻りは（組, その順位キー）。通る組がなければ (None, None)"""
    keep = brief.keep
    if ctx.peak_first is True and not keep:
        # 見ごろ入りの組を先に検証する（点数にかかわらず希望を反映）。満たす組がなければ通常の順位に戻る
        ranked.sort(key=lambda row: not any(in_peak(it.act, ctx) for it in row[1].items if it.act))
    if keep:
        # 元の順で全件入る組を先に検証し、無理なら通常の順位に戻る
        ranked.sort(
            key=lambda row: (
                [it.act.id for it in row[1].items if it.act] != keep,
                -sum(bool(it.act) for it in row[1].items),
            )
        )
    chosen, chosen_key = None, None
    for key, candidate in ranked:
        if id(candidate) not in finished:
            candidate.items = finish(candidate.items, ctx, brief.search_areas)
        if _includes_fit(candidate.items, brief.includes, ctx) and not verify_fn(candidate, ctx):
            chosen, chosen_key = candidate, key
            chosen.free_slots = sum(it.is_free for it in chosen.items)
            acts = [it.act for it in chosen.items if it.act]
            for it in chosen.items:
                if it.act:
                    it.narrative = float(
                        any(
                            set(it.act.narrative_ids) & set(other.narrative_ids)
                            for other in acts
                            if other.id != it.act.id
                        )
                    )
                    it.score = weighted(it.factors, it.narrative) * it.multiplier
            break
    return chosen, chosen_key


def _fill_and_add(
    chosen: Assembled | None,
    brief: _Brief,
    ctx: PlanContext,
    evaluator: Evaluator,
    verify_fn: Callable,
    excluded_areas: list[str],
) -> Assembled | None:
    """選んだ組に、長い日の空きの補充と、本人が頼んだ追加の体験を足せれば足す"""
    keep = brief.keep
    if chosen and not keep and ctx.end - ctx.start >= 360 and spare_minutes(chosen, ctx) >= 90:
        chosen = fill_afternoon(chosen, ctx, evaluator, verify_fn, brief.cap, excluded_areas)
    if (
        chosen
        and not keep
        and ctx.day_shape.addon
        and ctx.day_shape.addon not in {it.act.id for it in chosen.items if it.act}
    ):
        for candidate, _, _ in extensions(chosen, ctx, evaluator, offer=True, only=ctx.day_shape.addon):
            if _includes_fit(candidate.items, brief.includes, ctx) and not verify_fn(candidate, ctx):
                chosen = candidate
                break
    return chosen


def assemble(ctx: PlanContext, pinned_ids: dict[str, str], excluded_areas: list[str], verify_fn) -> AssembleResult:
    evaluator = Evaluator(ctx)
    areas = list(ctx.data.areas)
    rain_by_area = {a: mode_for(ctx, a) == "rain" for a in areas}
    brief = _make_brief(ctx, evaluator, pinned_ids, excluded_areas, areas)
    keep, search_areas = brief.keep, brief.search_areas
    ranked = []
    usable_areas = set()
    for area in areas:
        mode = mode_for(ctx, area)
        cands = [
            ev
            for ev in evaluator.all(mode).values()
            if is_usable(ev, ctx)
            and (
                ctx.data.site_of(ev.act).area == area
                or (ev.act.id in brief.required_ids and (ctx.day_shape.edit_area == area or ctx.day_shape.cross_area))
            )
        ]
        if keep:
            cands = [ev for ev in evaluator.all(mode).values() if ev.act.id in keep and is_usable(ev, ctx)]
        if cands:
            usable_areas.add(area)
        if area not in search_areas:
            continue
        factors = {ev.act.id: base_score(ev.act, ctx) for ev in cands}
        cands.sort(key=lambda ev: (-weighted(factors[ev.act.id], 0), ev.act.id))
        cands = cands[:CANDIDATE_LIMIT] + [
            ev
            for ev in cands[CANDIDATE_LIMIT:]
            if ev.act.id in brief.required_ids or (ctx.peak_first is True and in_peak(ev.act, ctx))
        ]
        _AreaSearch(ctx, evaluator, brief, _Area(area, mode, cands, factors), ranked).rec(
            [], ctx.start, None, set(), set(), {}, False
        )
    ranked.sort(key=lambda x: x[0])
    ranked, finished = _rerank_by_lunch(ranked, ctx, search_areas)
    chosen, chosen_key = _choose(ranked, finished, brief, ctx, verify_fn)
    chosen = _fill_and_add(chosen, brief, ctx, evaluator, verify_fn, excluded_areas)
    if chosen:
        # 時間に入らなかった固定・追加済みの体験は dropped に渡す
        if keep is not None:
            present = {it.act.id for it in chosen.items if it.act}
            brief.dropped.extend(aid for aid in brief.required_order if aid in keep and aid not in present)
        orders = {}
        for it in chosen.items:
            orders[it.start] = orders.get(it.start, 0) + 1
            it.order = orders[it.start]
        chosen.free_slots = sum(it.is_free for it in chosen.items)
    mode = chosen.mode if chosen else mode_for(ctx, search_areas[0]) if search_areas else "fair"
    return AssembleResult(
        chosen,
        evaluator.all(mode),
        any(a != chosen.area for a in usable_areas) if chosen else bool(usable_areas),
        brief.dropped,
        rain_by_area,
        blueline_closed(ctx),
        count_unavailable=bool(chosen_key and chosen_key[0]),
        search_areas=search_areas,
    )
