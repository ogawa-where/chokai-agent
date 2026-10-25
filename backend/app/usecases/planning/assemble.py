"""3枠への割り当て（docs/21 §5.2）。地域ごとに組み合わせを総当たりし、合計点が最大の組を採る。

- 枠: 午前 9:00〜12:00／昼 12:00〜13:00／午後 13:00〜終了（17:00 と日の入りの早い方）
- D3 は2枠（収まらなければ3枠）、D4 は3枠すべて。昼は D1 の食・温泉・屋内、無ければ「昼食・休憩」
- 捨てる組: 同じ体験（または同じ代表点の体験）を2回／同じ主タグが3枠以上／
  空の枠が2つ以上（候補が足りない地域しか無ければ例外）
- 固定（pinned）された枠は動かさない。固定があればその体験の地域だけで組む
- 同点は体験 ID の順（決定的）。組んだプランは verify（判定とは別に書いた検査）を通ったものだけ採る
- 天気: weather_mode=auto で地域の県に雨の予報があれば雨の日版（§5.3）
- 1枠に2件（D1b・実装メモ §13.x）: 午前・午後に D1 が1件だけ入ると枠が空きすぎるので、
  D1＋D1 か D1＋D2（所要の上限の和が枠に収まる）なら2件目を足す。2件目は点の上位 PAIR_TOP_N 件から、
  同じ地域・同じ主タグは1日2件まで・時刻の規則は「枠の開始＋1件目の所要」から評価。
  2件目の点が PAIR_MIN_SCORE を超えるときだけ足す（埋めるためだけの体験は入れない）。
  合計点では2件目を PAIR_WEIGHT 倍で数える（D3・D4 が短い体験の数に負けないように）
- 今日の計画（D1b）: 終わりが過ぎた枠は組まない。今の枠は今の時刻から（ctx.bounds・ctx.passed）
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.crud.activity_store import PREF_CODE, Activity
from app.usecases.planning.context import Evaluated, Hit, PlanContext
from app.usecases.planning.gates import evaluate, required_minutes, time_check
from app.usecases.planning.scoring import base_score, penalty, weighted


SLOT_WEIGHT = {1: 1, 2: 1, 3: 2, 4: 3}
PAIR_SLOTS = (0, 2)  # 2件を置ける枠（午前・午後）
PAIR_MIN_SCORE = 0.35  # 2件目に足す体験の点の下限。E3 で {0.3,0.35,0.4} は同点（eval/stage2）→ そのまま
PAIR_TOP_N = 8  # 2件目を探す候補の数（点の上位から。速さのため）
PAIR_WEIGHT = 0.5  # 合計点で2件目を数える重み。E3 で {0.3,0.5,0.7} は同点 → そのまま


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

    @property
    def is_free(self) -> bool:
        return self.act is None and self.start != 1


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


def _options(cands: list[Evaluated], ctx: PlanContext, mode: str) -> dict[int, list[Item]]:
    """開始枠ごとの置き方（体験×枠数）。"""
    out: dict[int, list[Item]] = {0: [], 1: [], 2: []}
    for ev in cands:
        f = base_score(ev.act, ctx)
        for (s, n), slot_hits in sorted(ev.placements.items()):
            hits = [*ev.notices, *slot_hits]
            p = penalty(ev.act, ctx, hits, rain_mode=(mode == "rain"), access=ev.access)
            out[s].append(Item(start=s, span=n, act=ev.act, hits=hits, access=list(ev.access), factors=f,
                               score=weighted(f, 0.0) * p))
    return out


def _finalize(items: list[Item], ctx: PlanContext, mode: str) -> float:
    """物語の点（同じ narrative_id が2件以上）を足して合計点を出す。点は覆う枠の数をかけて足す。"""
    acts = [it.act for it in items if it.act]
    total = 0.0
    for it in items:
        if it.act is None:
            continue
        shared = any(set(it.act.narrative_ids) & set(o.narrative_ids) for o in acts if o.id != it.act.id)
        it.narrative = 1.0 if shared else 0.0
        p = penalty(it.act, ctx, it.hits, rain_mode=(mode == "rain"), access=it.access)
        it.score = weighted(it.factors, it.narrative) * p
        # 区分の枠数で重みをつける（D3=2・D4=3。1日を占有する D4 が、短い体験3つに必ず負けないように）。
        # 所要が長くて3枠にはみ出した D3 は2のまま（はみ出した枠には点を付けない）。1枠の2件目は PAIR_WEIGHT
        w = PAIR_WEIGHT if it.order == 2 else min(it.span, SLOT_WEIGHT.get(it.act.band, 1))
        total += it.score * w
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
        w = PAIR_WEIGHT if it.order == 2 else min(it.span, SLOT_WEIGHT.get(a.band, 1))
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
    covered: set[int] = set()
    for it in items:
        if it.act is not None:
            covered |= set(range(it.start, it.start + it.span))
    return len(covered)


def _enumerate(opts: dict[int, list[Item]], pinned: dict[int, str],
               passed: frozenset[int] = frozenset()) -> list[list[Item]]:
    """3枠の組み合わせをすべて作る（同じ体験を2回使わない／同じ主タグは2枠まで）。過ぎた枠は飛ばす。"""
    results: list[list[Item]] = []

    def rec(slot: int, chosen: list[Item], used: set[str], tags: dict[str, int]) -> None:
        # used には体験 ID と代表点の場所 ID を入れる（同じ場所の体験を2枚にしない。例: 元滝とその滝めぐり）
        if slot >= 3:
            results.append(list(chosen))
            return
        if slot in passed:
            rec(slot + 1, chosen, used, tags)
            return
        want = pinned.get(slot)
        if want is None:
            chosen.append(Item(start=slot, span=1))
            rec(slot + 1, chosen, used, tags)
            chosen.pop()
        for it in opts[slot]:
            a = it.act
            if a.id in used or a.first_site in used or tags.get(a.primary_tag, 0) >= 2 or slot + it.span > 3:
                continue
            if want is not None and a.id != want:
                continue
            # 固定された枠を覆ってしまう置き方は採らない
            if any(s in pinned and pinned[s] != a.id for s in range(slot + 1, slot + it.span)):
                continue
            chosen.append(it)
            used |= {a.id, a.first_site}
            tags[a.primary_tag] = tags.get(a.primary_tag, 0) + 1
            rec(slot + it.span, chosen, used, tags)
            tags[a.primary_tag] -= 1
            used -= {a.id, a.first_site}
            chosen.pop()

    rec(0, [], set(), {})
    return results


def _copy(items: list[Item]) -> list[Item]:
    return [Item(start=i.start, span=i.span, act=i.act, hits=i.hits, access=i.access, factors=i.factors,
                 pinned=i.pinned, order=i.order, begin=i.begin, end=i.end) for i in items]


def _seconds(cands: list[Evaluated], ctx: PlanContext, mode: str) -> list[tuple[float, Evaluated]]:
    """2件目の候補（D1・D2）。時刻によらない点の上位 PAIR_TOP_N 件。"""
    out = []
    for ev in cands:
        if ev.act.band not in (1, 2) or not any(k[1] == 1 and k[0] in PAIR_SLOTS for k in ev.placements):
            continue
        sc = weighted(base_score(ev.act, ctx), 0.0) * penalty(
            ev.act, ctx, ev.notices, rain_mode=(mode == "rain"), access=ev.access)
        if sc > PAIR_MIN_SCORE:
            out.append((sc, ev))
    out.sort(key=lambda x: (-x[0], x[1].act.id))
    return out[:PAIR_TOP_N]


def _augment(items: list[Item], seconds: list[tuple[float, Evaluated]], ctx: PlanContext, mode: str,
             ev_time) -> list[Item] | None:
    """午前・午後に1件だけの D1・D2 があれば、2件目を足した組を返す（足せなければ None）。

    2件目は候補の点の高い順に、最初に条件を満たすものを採る（枠ごとに貪欲。枠は午前→午後の順）。
    """
    bounds = ctx.bounds
    used: set[str] = set()
    tags: dict[str, int] = {}
    for it in items:
        if it.act:
            used |= {it.act.id, it.act.first_site}
            tags[it.act.primary_tag] = tags.get(it.act.primary_tag, 0) + 1
    out: list[Item] = []
    added = False
    for it in items:
        out.append(it)
        a = it.act
        if a is None or it.span != 1 or it.start not in PAIR_SLOTS or a.band not in (1, 2):
            continue
        s0, s1 = bounds[it.start], bounds[it.start + 1]
        need1 = required_minutes(a)
        if s1 - s0 - need1 < 30:  # 2件目の入る余地が無い
            continue
        # 1件目は枠の開始から所要の分だけで収まること（後ろの時間を2件目に渡す）
        if isinstance(ev_time(a, s0, s0 + need1), Hit):
            continue
        for _, ev in seconds:
            b = ev.act
            if b.id in used or b.first_site in used or tags.get(b.primary_tag, 0) >= 2:
                continue
            if a.band == 2 and b.band == 2:
                continue
            need2 = required_minutes(b)
            if need1 + need2 > s1 - s0:
                continue
            r2 = ev_time(b, s0 + need1, s1)
            if isinstance(r2, Hit):
                continue
            hits = [*ev.notices, *r2]
            sc = weighted(base_score(b, ctx), 0.0) * penalty(b, ctx, hits, rain_mode=(mode == "rain"),
                                                             access=ev.access)
            if sc <= PAIR_MIN_SCORE:
                continue
            first = _copy([it])[0]
            first.begin, first.end = s0, s0 + need1
            out[-1] = first
            out.append(Item(start=it.start, span=1, act=b, hits=hits, access=list(ev.access),
                            factors=base_score(b, ctx), order=2, begin=s0 + need1, end=s1))
            used |= {b.id, b.first_site}
            tags[b.primary_tag] = tags.get(b.primary_tag, 0) + 1
            added = True
            break
    return out if added else None


# 午前が空きのプランを、これ以内の点差の「午前が埋まった組」に替える。§13.5 の 0.02［仮説］を eval/stage2 で
# {0,0.02,0.05,0.1} と比べた: 午前が空きのプランの割合はどれも0（同点の組への置き換えで足りる）。
# 規則（README §0-4）どおり最も小さい値（点の低い組へ置き換えない）
MORNING_TOLERANCE = 0.0


def _morning_empty(plan: Assembled, ctx: PlanContext) -> bool:
    """午前の枠が空き（自由時間）。今日の計画で午前が過ぎていれば空きとは数えない。"""
    return 0 not in ctx.passed and not any(it.act for it in plan.items if it.start == 0)


def _fill_morning(chosen: Assembled, key: tuple, ranked: list[tuple[tuple, Assembled]], ctx: PlanContext,
                  verify_fn) -> Assembled | None:
    """午前が空きのプランより、同じ地域・同じ好みの一致で、点がほぼ同じ（MORNING_TOLERANCE 以内）の
    「午前が埋まった組」があればそれを採る（例: 体験を午後から午前に移せる）。無ければ None（空きのまま）。

    午前が空きで昼・午後に体験があると、カードの1枚目が「自由時間」になって何も無い日に見える（§13.5）。
    """
    for k, plan in ranked:
        if plan.area != chosen.area or k[:4] != key[:4]:
            continue
        if -k[4] < -key[4] - MORNING_TOLERANCE:
            break  # 点の高い順に並んでいるので、ここから先は差が大きい
        if _morning_empty(plan, ctx):  # 固定は、どの組も守っている（_enumerate）
            continue
        if not verify_fn(plan, ctx):
            return plan
    return None


def assemble(ctx: PlanContext, pinned_ids: dict[str, str], excluded_areas: list[str],
             verify_fn) -> AssembleResult:
    from app.usecases.planning.context import SLOT_NAMES
    from app.usecases.planning.gates import blueline_closed

    evaluator = Evaluator(ctx)
    areas = list(ctx.data.areas)
    rain_by_area = {a: _mode_for(ctx, a) == "rain" for a in areas}

    # 固定: 体験が今も置けるか（地域・判定・その枠）を確かめ、置けないものは外す
    dropped: list[str] = []
    pin_area: str | None = None
    pinned: dict[int, str] = {}
    for name in SLOT_NAMES:
        aid = pinned_ids.get(name)
        if not aid:
            continue
        s = SLOT_NAMES.index(name)
        act = ctx.data.activities.get(aid)
        if act is None:
            dropped.append(aid)
            continue
        area = ctx.data.site_of(act).area
        ev = evaluator.all(_mode_for(ctx, area)).get(aid)
        ok = ev is not None and _usable(ev, ctx) and any(k[0] == s for k in ev.placements) and (
            pin_area is None or pin_area == area)
        if not ok:
            dropped.append(aid)
            continue
        pin_area = area
        pinned[s] = aid

    search_areas = [pin_area] if pin_area else [a for a in areas if a not in excluded_areas] or areas
    ranked: list[tuple[tuple, Assembled]] = []
    best_per_area: dict[str, bool] = {}
    for area in areas:
        mode = _mode_for(ctx, area)
        evs = evaluator.all(mode)
        cands = [ev for ev in evs.values() if _usable(ev, ctx) and ctx.data.site_of(ev.act).area == area]
        if not cands and area not in search_areas:
            best_per_area[area] = False
            continue
        combos = _enumerate(_options(cands, ctx, mode), pinned if area == pin_area else {}, ctx.passed)
        seconds = _seconds(cands, ctx, mode) if area in search_areas else []
        has_full = False
        for items in combos:
            items = _copy(items)
            for it in items:
                it.pinned = it.act is not None and pinned.get(it.start) == it.act.id
            if not any(it.act for it in items):
                continue
            free = sum(1 for it in items if it.is_free)
            has_full = has_full or free <= 1
            if area not in search_areas:
                continue
            variants = [items]
            more = _augment(items, seconds, ctx, mode, evaluator.time) if seconds else None
            if more is not None:
                variants.append(more)
            for v in variants:
                total = _finalize(v, ctx, mode)
                ids = tuple((it.start, it.order, it.act.id if it.act else "") for it in v)
                key = (0 if free <= 1 else 1, -round(pref_coverage(v, ctx), 6), -round(pref_match(v, ctx), 6),
                       -rain_fullness(v, mode), -round(total, 9), ids)
                ranked.append((key, Assembled(area=area, mode=mode, items=v, total=total, free_slots=free)))
        best_per_area[area] = has_full

    ranked.sort(key=lambda x: (x[0][:5], x[1].area, x[0][5]))
    chosen: Assembled | None = None
    chosen_key: tuple | None = None
    for key, plan in ranked:
        if not verify_fn(plan, ctx):
            chosen, chosen_key = plan, key
            break
    if chosen is not None and _morning_empty(chosen, ctx):
        chosen = _fill_morning(chosen, chosen_key, ranked, ctx, verify_fn) or chosen
    mode = chosen.mode if chosen else (_mode_for(ctx, search_areas[0]) if search_areas else "fair")
    other = any(ok for a, ok in best_per_area.items() if chosen is None or a != chosen.area)
    return AssembleResult(
        plan=chosen, evals=evaluator.all(mode), other_area_ok=other, dropped_pins=dropped,
        rain_by_area=rain_by_area, winter_road_closed=blueline_closed(ctx), search_areas=search_areas,
    )
