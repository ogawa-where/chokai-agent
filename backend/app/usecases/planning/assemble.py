"""Offline time-ordered day search; feasibility precedes preferences."""
from __future__ import annotations

from dataclasses import dataclass, field
from copy import copy
from typing import Literal

from app.crud.activity_store import PREF_CODE, Activity, LunchSpot
from app.usecases.planning.context import Evaluated, Hit, PlanContext
from app.usecases.planning.gates import evaluate, required_minutes, time_check
from app.usecases.planning.scoring import base_score, penalty, weighted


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


def _mode_for(ctx: PlanContext, area: str) -> str:
    if ctx.weather_mode in ("rain", "fair"):
        return ctx.weather_mode
    return "rain" if ctx.rainy(area_pref(ctx, area)) else "fair"


class Evaluator:
    """判定のキャッシュ（モードごと）。"""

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
        if mode not in self._cache:
            self._cache[mode] = {
                aid: evaluate(a, self.ctx, rain_mode=(mode == "rain"))
                for aid, a in sorted(self.ctx.data.activities.items())
            }
        return self._cache[mode]


def _usable(ev: Evaluated, ctx: PlanContext) -> bool:
    a = ev.act
    return ev.block is None and a.id not in ctx.dismissed and a.primary_tag not in ctx.avoid


def _finalize(items, ctx, mode):
    from app.usecases.planning.scoring import W_NARRATIVE
    acts = [it for it in items if it.act]
    total = 0.0
    for it in acts:
        narrative = float(any(set(it.act.narrative_ids) & set(o.act.narrative_ids) for o in acts if o is not it))
        total += (it.score + W_NARRATIVE * narrative * it.multiplier) * time_weight(it.act, ctx)
    return total


LIKED_MIN = 1.0  # この平均以上の関心を「好み」として数える。E3 で 0.5 は往復数が悪化、1.5 は同点 → そのまま
SECONDARY_MATCH = 0.3  # 副タグの一致の数え方（主タグの一致1件が副タグ2件に勝つ）。E3 で {0.2,0.3,0.5} は同点 → そのまま


def _liked(ctx: PlanContext) -> dict[str, float]:
    return {t: i.mean for t, i in ctx.interests.items() if i.mean >= LIKED_MIN and not i.avoid}


def pref_match(items: list[Item], ctx: PlanContext) -> float:
    """好みの一致の量（docs/21 §5.2 追記）。好みの関心に合う体験を、枠の重みつきで数える。

    合計点だけで比べると、短い体験が多い地域が、好みにぴったり合う体験の地域に勝ってしまう
    （10/18・湿原が好きでも遊佐の4件が選ばれた）。嗜好を踏まえた企画が肝（要件 §6）なので、
    好みの一致を合計点より先に比べる。副タグの一致は SECONDARY_MATCH として数える。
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


def pref_coverage(items: list[Item], ctx: PlanContext) -> float:
    """好みの関心のうち、プランに入っているものの数（種類で数える。副タグだけなら SECONDARY_MATCH）。

    件数だけで比べると、好みが2つ以上あるとき「もっと◯◯を」で前の好みの体験が全部入れ替わる
    （湿原が好き →「お寺や神社も入れて」で湿原が消えた）。好みを足すのは「足し算」になるように、
    種類の数を件数より先に比べる（どの地域でも両方は入らないときは件数の比べ方に戻る）。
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
    """雨の日版で、体験で埋まった枠の数（0〜3。昼の「昼食・休憩」・自由時間は数えない）。晴れの日版は 3。

    雨の日版は候補が少なく、点の高い体験2件＋昼の休憩の地域が、雨でも楽しめる体験で3枠が埋まる地域に
    合計点で勝つことがある（10/14 雨: 鉾立・ブルーラインのドライブ＋ビジターセンターだけ）。
    雨の日は「1日を屋内などで過ごせる」ことを点より先に比べる。晴れの日版の地域とは比べ方を変えない（3）。
    """
    if mode != "rain":
        return 3
    return sum(required_minutes(it.act) for it in items if it.act and (it.act.indoor_outdoor == "indoor" or it.act.weather <= 1))


def time_weight(act, ctx=None) -> float:
    """所要の重み。ふつう・のんびりは √(所要/120) を 0.6〜2.0 に切る。所要に比例させると6時間の体験が1日を
    必ず占めた（計画33 の確認：5月・7月・10月のどの価値でも湧水めぐり6時間）。短い体験3つ（1時間×3＝2.1）が
    6時間1本（1.73）に同じ点なら勝つ。体を動かす日（full）は所要に比例（/120 を 0.5〜3）させ、1日の山歩き1本が
    短い体験の数に負けないようにする［仮説］。"""
    need = required_minutes(act)
    if ctx is not None and pace_for(ctx) == "full":
        return min(3.0, max(0.5, need / 120))
    return min(2.0, max(0.6, (need / 120) ** 0.5))


# 体験に絡むお昼の場所が入る組に足す点（研究者の希望：ねむの丘のような場所をルートに組み込む）［仮説］
W_LUNCH_SPOT = 0.3
LUNCH_RERANK = 40  # お昼の場所まで決めて比べ直す上位の組の数（速さのため）
LUNCH_LATEST = 13 * 60  # 組むときのお昼の開始の遅い側（お昼の場所への寄り道で 13:30 までずれてよい）［仮説］
SLOW_MAX_MINUTES = 240  # のんびりの日に入れる体験の所要の上限（固定した体験は別）［仮説］

# ［仮説］Pace caps, recovery gaps and minimum occupied minutes; evaluate against use.
PACE_TABLE = {"slow": (2, 20, 60), "normal": (3, 10, 150), "full": (4, 0, 210)}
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


def _leg(ctx, a, b):
    from app.usecases.planning.travel import round5, travel_minutes
    if not a or not b:
        return 0, False
    m, est = travel_minutes(ctx.data, a, b)
    return round5(m), est


def _site(it):
    return it.act.first_site if it.act else it.spot.site_id if it.spot else None


def _lunch_choice(items, ctx, position, named=None):
    from app.usecases.planning.lunch import spot_open
    lunch = next((it for it in items if it.kind == "lunch"), None)
    if lunch is None or lunch.packed:
        return None
    prev = next((it for it in reversed(items[:items.index(lunch)]) if it.act), None)
    nxt = next((it for it in items[items.index(lunch)+1:] if it.act), None)
    a, b = _site(prev) if prev else None, _site(nxt) if nxt else None
    choices = []
    for spot in ctx.data.lunch_spots.values():
        if (named and spot.id != named) or (not named and spot.named_only):
            continue
        ab = _leg(ctx, a, b)[0]
        am = _leg(ctx, a, spot.site_id)[0]
        mb = _leg(ctx, spot.site_id, b)[0]
        added = am + mb - ab
        if added > (60 if named else 30):
            continue
        begin = max(lunch.begin, prev.end + am if prev else ctx.start)
        if begin > 810 or begin + 60 > ctx.end:
            continue
        ok, checks = spot_open(spot, ctx, begin, begin + 60)
        if not ok:
            continue
        # Reflow only the suffix after the fixed activity sequence is selected.
        suffix, clock, last = [], begin + 60, spot.site_id
        valid = True
        for it in items[items.index(lunch)+1:]:
            if not it.act:
                continue
            from dataclasses import replace
            m, est = _leg(ctx, last, it.act.first_site)
            start = max(it.begin, clock + m + (PACE_TABLE[pace_for(ctx)][1] if suffix else 0))
            need = required_minutes(it.act)
            hits = time_check(it.act, ctx, start, start + need)
            if start + need > ctx.end or isinstance(hits, Hit):
                valid = False
                break
            suffix.append(replace(it, begin=start, end=start+need, travel=m, travel_est=est,
                                  hits=[h for h in it.hits if h not in hits] + hits))
            clock, last = start + need, it.act.first_site
        if not valid:
            continue
        cost = (_leg(ctx, ctx.day_shape.lunch_near, spot.site_id)[0] if ctx.day_shape.lunch_near else
                am if position == "morning" else mb if position == "afternoon" else added)
        if ctx.day_shape.lunch_near and cost > (60 if named else 30):
            continue
        value = sum(spot.value_tags.get(v, 0) for v in ctx.chosen_values)
        choices.append(((cost, -value, spot.id), spot, begin, checks, suffix))
    return min(choices, key=lambda x: x[0]) if choices else None


def _finish(items, ctx):
    from dataclasses import replace
    items = [copy(it) for it in items]
    lunch = next((it for it in items if it.kind == "lunch"), None)
    if lunch and not lunch.packed:
        pos = ctx.day_shape.lunch_position or "between"
        choices = {p: _lunch_choice(items, ctx, p) for p in ("between", "morning", "afternoon")}
        lunch.lunch_options = {p: c[1] if c else None for p, c in choices.items()}
        choice = _lunch_choice(items, ctx, pos, ctx.day_shape.lunch_spot) if ctx.day_shape.lunch_spot else choices[pos]
        if choice:
            _, lunch.spot, lunch.begin, lunch.lunch_checks, suffix = choice
            lunch.end = lunch.begin + 60
            items = items[:items.index(lunch)+1] + suffix
        else:
            lunch.lunch_checks = (["lunch.named_unavailable"] if ctx.day_shape.lunch_spot else
                                  ["lunch.none_near"] if ctx.data.lunch_spots else [])
    # Travel follows the previous located row, even across free/placeholder rows.
    prev = None
    for it in items:
        site = _site(it)
        if site:
            if prev:
                it.travel, it.travel_est = _leg(ctx, prev, site)
            prev = site
    out, clock = [], ctx.start
    for it in items:
        if it.packed:
            out.append(it)
            continue
        gap_end = it.begin - (it.travel or 0)
        if gap_end - clock >= 60:
            out.append(Item(start=0 if it.kind == "lunch" else it.start, span=1, kind="free", begin=clock, end=gap_end))
        out.append(it)
        clock = it.end
    if ctx.end - clock >= 90:
        out.append(Item(start=2, span=1, kind="free", begin=clock, end=ctx.end))
    orders = {}
    for it in out:
        orders[it.start] = orders.get(it.start, 0) + 1
        it.order = orders[it.start]
    return out


def assemble(ctx: PlanContext, pinned_ids: dict[str, str], excluded_areas: list[str], verify_fn) -> AssembleResult:
    from dataclasses import replace
    from app.usecases.planning.gates import blueline_closed
    evaluator = Evaluator(ctx)
    areas = list(ctx.data.areas)
    rain_by_area = {a: _mode_for(ctx, a) == "rain" for a in areas}
    cap, gap, minimum = PACE_TABLE[pace_for(ctx)]
    slow = pace_for(ctx) == "slow"
    if ctx.end - ctx.start < 240:
        cap = min(cap, 2)
    counts = ctx.day_shape.counts
    if counts:
        cap = min(4, max(cap, sum(counts.values())))
    if ctx.end-ctx.start < 240:
        cap = min(cap, 2)
    minimum = min(minimum, (ctx.end - ctx.start) / 2)
    dropped, pins = [], {}
    for period, aid in pinned_ids.items():
        a = ctx.data.activities.get(aid)
        if a and _usable(evaluator.all(_mode_for(ctx, ctx.data.site_of(a).area))[aid], ctx):
            pins[period] = aid
        else:
            dropped.append(aid)
    pin_areas = {ctx.data.site_of(ctx.data.activities[aid]).area for aid in pins.values()}
    search_areas = sorted(pin_areas) if pins else ([a for a in areas if a not in excluded_areas] or areas)
    ranked = []
    usable_areas = set()
    lunch_required = ctx.start < 720 and ctx.end >= 810
    for area in areas:
        mode = _mode_for(ctx, area)
        cands = [ev for ev in evaluator.all(mode).values() if _usable(ev, ctx) and ctx.data.site_of(ev.act).area == area]
        if cands:
            usable_areas.add(area)
        if area not in search_areas:
            continue
        factors = {ev.act.id: base_score(ev.act, ctx) for ev in cands}
        cands.sort(key=lambda ev: (-weighted(factors[ev.act.id], 0), ev.act.id))
        cands = cands[:CANDIDATE_LIMIT] + [ev for ev in cands[CANDIDATE_LIMIT:] if ev.act.id in pins.values()]
        from app.usecases.planning.gates import hours_rows
        from app.usecases.planning.dates import parse_hm
        opens_by_id = {ev.act.id: [parse_hm(r.get("open")) for r in hours_rows(ev.act, ctx.day)] for ev in cands}
        duration = {ev.act.id: required_minutes(ev.act) for ev in cands}
        leg_cache, penalty_cache = {}, {}
        def leg(a, b):
            key = (a, b)
            if key not in leg_cache:
                leg_cache[key] = _leg(ctx, a, b)
            return leg_cache[key]
        def rec(items, clock, last_site, used, sites, tags, ate):
            acts = [it for it in items if it.act]
            if acts and (ate or not lunch_required):
                present = {it.act.id: "morning" if it.start == 0 else "afternoon" for it in acts}
                if all(aid in present and (p == "lunch" or present[aid] == p) for p, aid in pins.items()):
                    diff = sum(abs(sum(it.start == (0 if p == "morning" else 2) for it in acts) - n) for p, n in counts.items())
                    total = _finalize(items, ctx, mode)
                    occupied = sum(required_minutes(it.act) for it in acts)
                    key = (diff, occupied < minimum, -pref_coverage(items, ctx), -pref_match(items, ctx),
                           -rain_fullness(items, mode), -total, tuple((it.act.id, it.begin) for it in acts), area)
                    ranked.append((key, Assembled(area, mode, list(items), total, 0)))
            if not ate and lunch_required:
                begin = max(690, clock)
                if begin <= LUNCH_LATEST and begin + 60 <= ctx.end:
                    rec(items + [Item(1, 1, kind="lunch", begin=begin, end=begin+60)], begin+60, last_site, used, sites, tags, True)
            if len(acts) >= cap:
                return
            for ev in cands:
                a = ev.act
                if a.id in used or a.first_site in sites or tags.get(a.primary_tag, 0) >= 2:
                    continue
                if slow and duration[a.id] > SLOW_MAX_MINUTES and a.id not in pins.values():
                    continue
                m, est = leg(last_site, a.first_site)
                begin = clock + m + (gap if acts else 0)
                need = duration[a.id]
                hit = None
                # Wait for opening, at most sixty minutes. Cache exact time checks.
                opens = opens_by_id[a.id]
                starts = sorted({begin, *(o for o in opens if o is not None and begin <= o <= begin+60)})
                for start in starts:
                    if start+need > ctx.end:
                        continue
                    h = evaluator.time(a, start, start+need)
                    if not isinstance(h, Hit):
                        begin, hit = start, h
                        break
                if hit is None:
                    continue
                packed = not ate and a.band in (3, 4) and begin <= 720 and begin+need >= 780
                if lunch_required and not ate and not packed and begin+need > LUNCH_LATEST:
                    continue
                period = "afternoon" if ate else "morning"
                if not lunch_required:
                    period = "morning" if begin < 720 else "afternoon"
                tag = ctx.day_shape.period_tags.get(period)
                if tag and tag not in (a.primary_tag, a.secondary_tag):
                    continue
                start_slot = 0 if period == "morning" else 2
                span = 3 if packed else 1
                it = Item(start_slot, min(3-start_slot, span), a, [*ev.notices, *hit], list(ev.access), factors[a.id],
                          pinned=a.id in pins.values(), begin=begin, end=begin+need, travel=m if last_site else None, travel_est=est)
                pk = a.id, sum(h.level == "caution" for h in it.hits)
                if pk not in penalty_cache:
                    penalty_cache[pk] = penalty(a, ctx, it.hits, rain_mode=mode == "rain", access=it.access)
                it.multiplier = penalty_cache[pk]
                it.score = weighted(it.factors, 0) * it.multiplier
                extra = [Item(1, 1, kind="lunch", begin=720, end=780, packed=True)] if packed else []
                rec(items+[it]+extra, begin+need, a.first_site, used|{a.id}, sites|{a.first_site},
                    {**tags, a.primary_tag: tags.get(a.primary_tag, 0)+1}, ate or packed)
        rec([], ctx.start, None, set(), set(), {}, False)
    ranked.sort(key=lambda x: x[0])
    # 上位の組はお昼の場所まで決めてから比べ直す（体験に絡むお昼が入る組に W_LUNCH_SPOT を足す）
    head = []
    for key, candidate in ranked[:LUNCH_RERANK]:
        candidate.items = _finish(candidate.items, ctx)
        bonus = W_LUNCH_SPOT if any(it.kind == "lunch" and it.spot for it in candidate.items) else 0.0
        candidate.total += bonus
        head.append(((*key[:5], -round(-key[5] + bonus, 9), *key[6:]), candidate))
    head.sort(key=lambda x: x[0])
    ranked = head + ranked[LUNCH_RERANK:]
    chosen, chosen_key = None, None
    for i, (key, candidate) in enumerate(ranked):
        if i >= len(head):
            candidate.items = _finish(candidate.items, ctx)
        if not verify_fn(candidate, ctx):
            chosen, chosen_key = candidate, key
            chosen.free_slots = sum(it.is_free for it in chosen.items)
            acts = [it.act for it in chosen.items if it.act]
            for it in chosen.items:
                if it.act:
                    it.narrative = float(any(set(it.act.narrative_ids) & set(other.narrative_ids) for other in acts if other.id != it.act.id))
                    it.score = weighted(it.factors, it.narrative) * it.multiplier
            break
    mode = chosen.mode if chosen else _mode_for(ctx, search_areas[0]) if search_areas else "fair"
    return AssembleResult(chosen, evaluator.all(mode), any(a != chosen.area for a in usable_areas) if chosen else bool(usable_areas), dropped, rain_by_area, blueline_closed(ctx),
                          count_unavailable=bool(chosen_key and chosen_key[0]), search_areas=search_areas)
