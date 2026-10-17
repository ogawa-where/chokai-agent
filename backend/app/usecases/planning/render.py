"""出力の組み立て（docs/21 §3.3・§6.4・§8.3・§8.5）。定型文・理由・チップ・前提の1行。

- 注意は gate_rules.json（とコードの定型文）の文をそのまま出す。同じ文の規則は1つにまとめ、
  4件を超えるカードは「確認」をたたむ（中止・注意は常に見せる）。2枚以上のカードに共通の
  確認・注意は「当日に確かめること」へ1回だけ出す
- 理由はコードが選ぶ（季節で選んだものを嗜好のおかげにしない）
"""
from __future__ import annotations

import re
from datetime import timedelta

from app.crud.activity_store import PREF_KEY, Activity, Rule
from app.schemas.plan import (
    Alternative,
    Area,
    Assumption,
    Chip,
    DateChip,
    Excluded,
    ExcludedReason,
    Link,
    Notice,
    OptionItem,
    Point,
    Reason,
    Slot,
    TimeChip,
    Tozan,
    WeatherSummary,
)
from app.usecases.planning.assemble import LIKED_MIN, AssembleResult, Item, area_pref
from app.usecases.planning.context import (
    BAND_DEFAULT_MINUTES,
    DAY_END_MAX,
    DAY_START,
    EFFORT_DESC,
    EFFORT_LABELS,
    SLOT_NAMES,
    Hit,
    PlanContext,
)
from app.usecases.planning.dates import Period, date_chip_candidates, hm, md_label, period_chip_candidates
from app.usecases.planning.preferences import END_SUNSET, YOUNGEST_LABELS, day_end_of
from app.usecases.planning.scoring import SEASON_LABELS, W_EFFORT, W_INTEREST, W_SEASON, interest_fit, season_fit
from app.usecases.planning.templates import NOTE_MAP, NOTE_NO_TRAVEL, NOTE_WINTER_ROAD, T, TOZAN_NOTE

LEVEL_ORDER = {"stop": 0, "caution": 1, "check": 2}
MAX_OPEN_NOTICES = 4
MAPS_URL = "https://www.google.com/maps/search/?api=1&query={lat},{lon}"


# ---------------------------------------------------------------------------
# 注意
# ---------------------------------------------------------------------------


_EN_PAREN = re.compile(r"\s*\([^)]*\)")


def _en_words(s: str) -> str:
    """英文の照合用の形（括弧の注記・please・句読点を落とし、小文字の語の並び）。"""
    s = re.sub(r"\bplease\b", " ", _EN_PAREN.sub("", s).lower())
    return " " + " ".join(re.findall(r"[a-z0-9]+", s)) + " "


def rule_text(rule: Rule, lang: str = "ja") -> tuple[str, str, str]:
    """規則の文 (what, do, why)。lang="en" で英訳（text_en）があれば英語、無ければ日本語のまま（空にしない）。

    英語の do が what にすでに含まれる（旧 EN_LEADS の規則は what に指示まで入っている）ときは do を出さない。
    """
    en = rule.text_en if lang == "en" else None
    if not en:
        return rule.what, rule.do, rule.why
    what = en.get("what") or rule.what
    do = en.get("do") or rule.do
    why = en.get("why") or rule.why
    if en.get("what") and en.get("do") and _en_words(do).strip() and _en_words(do) in _en_words(what):
        do = ""
    return what, do, why


def _link(ctx: PlanContext, link_id: str | None, lang: str = "ja") -> Link | None:
    l = ctx.data.links.get(link_id or "")
    if not l:
        return None
    label = l.get("label_en") if lang == "en" and l.get("label_en") else l["label"]
    return Link(label=label, url=l["url"])


def notice_of(h: Hit, ctx: PlanContext, act: Activity | None, lang: str = "ja") -> Notice:
    r = h.rule
    link_id = h.link_id or r.check_link_id
    by_pref = r.params.get("check_link_ids_by_pref") if r.params else None
    if by_pref and act is not None:
        link_id = by_pref.get(PREF_KEY.get(ctx.data.site_of(act).prefecture, ""), link_id)
    # 判定が組み立てた文（h.what など）は日本語のまま。規則の文だけ lang で選ぶ
    what, do, why = rule_text(r, lang)
    return Notice(
        rule_id=r.id, level=r.level, what=h.what if h.what is not None else what,
        do=h.do if h.do is not None else do,
        why=h.why if h.why is not None else why, link=_link(ctx, link_id, lang),
    )


def merge_notices(notices: list[Notice]) -> list[Notice]:
    """同じ文（what・do）の規則は1つにまとめ、中止→注意→確認の順に並べる。"""
    out: dict[tuple[str, str], Notice] = {}
    for n in notices:
        k = (n.what, n.do)
        if k in out:
            first = out[k]
            if n.rule_id != first.rule_id and n.rule_id not in first.merged_rule_ids:
                first.merged_rule_ids.append(n.rule_id)
            if LEVEL_ORDER[n.level] < LEVEL_ORDER[first.level]:
                first.level = n.level
            if first.link is None and n.link is not None:
                first.link = n.link
            continue
        out[k] = n.model_copy(deep=True)
    return sorted(out.values(), key=lambda n: (LEVEL_ORDER[n.level], n.rule_id))


def _collapse(notices: list[Notice]) -> list[Notice]:
    if len(notices) > MAX_OPEN_NOTICES:
        for n in notices:
            n.collapsed = n.level == "check"
    return notices


# ---------------------------------------------------------------------------
# 理由（§8.3）
# ---------------------------------------------------------------------------


def _liked(ctx: PlanContext) -> list[str]:
    return [t for t, i in sorted(ctx.interests.items(), key=lambda x: (-x[1].mean, x[0])) if i.mean > 0 and not i.avoid]


def reason_for(it: Item, ctx: PlanContext, mode: str, allow_variety: bool = True) -> Reason:
    a = it.act
    labels = ctx.data.tag_labels
    if it.pinned:
        return Reason(code="pinned", text="固定した予定です")
    if mode == "rain":
        return Reason(code="rain", text="雨でも楽しめるので")
    liked = _liked(ctx)
    tag_hit = next((t for t in (a.primary_tag, a.secondary_tag) if t and t in liked), None)
    fs, season_tag = season_fit(a, ctx.day)
    contrib = {
        "interest": W_INTEREST * interest_fit(a, ctx) if tag_hit else -1.0,
        "season": W_SEASON * fs if season_tag else -1.0,
        "effort": W_EFFORT * it.factors.get("effort", 0.0),
    }
    if liked and not tag_hit and contrib["season"] < 0 and allow_variety:
        return Reason(code="variety", text="いつもと違うものを1つ")
    best = max(contrib, key=lambda k: (contrib[k], k == "interest", k == "season"))
    if best == "interest":
        st = ctx.interests[tag_hit].status
        if st == "inferred":
            return Reason(code="interest_inferred", text=f"{labels[tag_hit]}に関心がありそうなので（推定）")
        return Reason(code="interest", text=f"{labels[tag_hit]}がお好きとのことなので")
    if best == "season":
        return Reason(code="season", text=f"今が見ごろなので（{SEASON_LABELS[season_tag]}）")
    if liked and not tag_hit and allow_variety:
        return Reason(code="variety", text="いつもと違うものを1つ")
    if it.start == 1 and it.span == 1:
        return Reason(code="lunch", text="昼の休憩をかねて")
    if a.indoor_outdoor != "outdoor" and a.difficulty <= 1:
        return Reason(code="effort", text="気軽に立ち寄れるので")
    return Reason(code="effort", text="歩く時間がちょうどよいので")


def duration_label(a: Activity) -> str:
    lo, hi = a.dmin, a.dmax

    def f(m: int) -> str:
        return f"{m}分" if m < 60 else (f"{m // 60}時間" if m % 60 == 0 else f"{m // 60}時間{m % 60}分")

    if lo and hi and lo != hi:
        return f"{f(lo)}〜{f(hi)}"
    if hi or lo:
        return f"約{f(hi or lo)}"
    return {1: "1時間未満", 2: "1〜3時間", 3: "3〜6時間", 4: "6時間以上"}.get(a.band, "")


# ---------------------------------------------------------------------------
# 枠・入れなかった体験・当日の確認
# ---------------------------------------------------------------------------


def _tozan(a: Activity, ctx: PlanContext, lang: str = "ja") -> Tozan | None:
    if not a.climbing_notification:
        return None
    pref = PREF_KEY.get(ctx.data.site_of(a).prefecture, "")
    prefs = {PREF_KEY.get(ctx.data.sites[s].prefecture, "") for s in a.site_ids} | {pref}
    ids = [i for p in ("akita", "yamagata") if p in prefs for i in (f"tozan_{p}",)]
    ids += ["tozan_akita_eshinsei"] if "akita" in prefs else []
    ids += ["yamap"]
    return Tozan(required=True, links=[l for i in ids if (l := _link(ctx, i, lang))], note=TOZAN_NOTE)


def _source_links(a: Activity) -> list[Link]:
    out: list[Link] = []
    for s in a.raw.get("sources") or []:
        url = s.get("url")
        if url and url.startswith(("http://", "https://")) and all(l.url != url for l in out):
            out.append(Link(label=f"{s.get('organization', '')}「{s.get('title', '')}」", url=url))
        if len(out) >= 2:
            break
    return out


def build_slots(res: AssembleResult, ctx: PlanContext, lang: str = "ja") -> list[Slot]:
    plan = res.plan
    bounds = ctx.bounds
    slots: list[Slot] = []
    no = 0
    variety_used = False
    for it in sorted(plan.items, key=lambda x: (x.start, x.order)):
        name = SLOT_NAMES[it.start]
        # 1枠に2件のときは、それぞれの時刻（1件目＝枠の開始〜所要、2件目＝その後〜枠の終わり）
        start = hm(it.begin if it.begin is not None else bounds[it.start])
        end = hm(it.end if it.end is not None else bounds[it.start + it.span])
        if it.act is None:
            lunch = it.start == 1
            slots.append(Slot(
                slot=name, no=0, span=1, start=start, end=end,
                kind="lunch_placeholder" if lunch else "free",
                title="昼食・休憩（地域内で）" if lunch else "自由時間",
            ))
            continue
        a = it.act
        no += 1
        site = ctx.data.site_of(a)
        reason = reason_for(it, ctx, plan.mode, allow_variety=not variety_used)
        variety_used = variety_used or reason.code == "variety"
        notices = merge_notices([notice_of(h, ctx, a, lang) for h in it.hits])
        access = [notice_of(h, ctx, a, lang) for h in it.access]
        verdict = "check" if any(n.level in ("stop", "caution") for n in notices) or any(
            h.rule.id in ("PLAN-TAXI", "PLAN-ACCESS-DAYS") for h in it.access) else "ok"
        slots.append(Slot(
            slot=name, no=no, span=it.span, start=start, end=end, kind="activity", activity_id=a.id,
            order_in_slot=it.order,
            title=a.title, duration_label=duration_label(a), interest_label=ctx.data.tag_labels[a.primary_tag],
            reason=reason, verdict=verdict, pinned=it.pinned, notices=notices,
            access_notes=access, point=Point(lat=site.lat, lon=site.lon, label=site.name),
            maps_url=MAPS_URL.format(lat=site.lat, lon=site.lon), links=_source_links(a), tozan=_tozan(a, ctx, lang),
        ))
    _mark_short_slots(plan.items, slots, bounds)
    return slots


SHORT_SLOT_RATIO = 0.5  # ［仮説］所要の上限が枠の長さのこれ以下なら「短め」
SHORT_SLOT_MIN_FREE = 60  # 自由時間がこれより短ければ出さない（今日の計画で枠が短いとき）


def free_label(minutes: int) -> str:
    """自由時間の目安（30分単位に丸める）。「約2時間」「約1時間半」「約30分」。"""
    q = max(1, round(minutes / 30))
    h, half = divmod(q, 2)
    if h == 0:
        return "約30分"
    return f"約{h}時間半" if half else f"約{h}時間"


def _mark_short_slots(items: list[Item], slots: list[Slot], bounds) -> None:
    """午前・午後に体験が1件だけで、所要の上限が枠の半分以下なら、自由時間の目安を添える（§15.2）。"""
    per_start: dict[int, list[Item]] = {}
    for it in items:
        if it.act is not None:
            per_start.setdefault(it.start, []).append(it)
    for start, its in per_start.items():
        if start not in (0, 2) or len(its) != 1 or its[0].span != 1:
            continue
        a = its[0].act
        length = bounds[start + 1] - bounds[start]
        need = a.dmax or BAND_DEFAULT_MINUTES.get(a.band, 360)
        free = length - need
        if need > length * SHORT_SLOT_RATIO or free < SHORT_SLOT_MIN_FREE:
            continue
        for s in slots:
            if s.activity_id == a.id:
                s.free_minutes = free
                s.free_note = f"この枠は短めです（自由時間 {free_label(free)}）"


def lift_common(slots: list[Slot]) -> list[Notice]:
    """2枚以上のカードに同じ文で出る確認・注意を、当日に確かめることへ1回だけ移す。"""
    count: dict[tuple[str, str, str], list[int]] = {}
    for s in slots:
        for n in s.notices:
            if n.level != "stop":
                count.setdefault((n.what, n.do, n.why), []).append(s.no)
    common_keys = {k for k, v in count.items() if len(v) >= 2}
    lifted: dict[tuple[str, str, str], Notice] = {}
    for s in slots:
        keep = []
        for n in s.notices:
            k = (n.what, n.do, n.why)
            if k in common_keys:
                if k not in lifted:
                    lifted[k] = n.model_copy(update={"applies_to": count[k], "collapsed": False})
                else:
                    for r in (n.rule_id, *n.merged_rule_ids):
                        if r != lifted[k].rule_id and r not in lifted[k].merged_rule_ids:
                            lifted[k].merged_rule_ids.append(r)
                continue
            keep.append(n)
        s.notices = _collapse(keep)
    return list(lifted.values())


def day_checks(res: AssembleResult, ctx: PlanContext, slots: list[Slot], lifted: list[Notice],
               lang: str = "ja") -> list[Notice]:
    acts = [ctx.data.activities[s.activity_id] for s in slots if s.kind == "activity"]
    prefs = sorted({PREF_KEY.get(ctx.data.site_of(a).prefecture, "") for a in acts} - {""})
    out: list[Notice] = []

    def add(rule_id: str, link_id: str | None = None) -> None:
        out.append(notice_of(Hit(T[rule_id], link_id=link_id), ctx, None, lang))

    outdoor_nature = [a for a in acts if a.indoor_outdoor != "indoor" and
                      ctx.data.site_of(a).zone in ("foothill", "mountain", "summit")]
    if outdoor_nature and 4 <= ctx.day.month <= 11:
        add("DAY-CHECK-BEAR", "kumadas" if "akita" in prefs else "yamagata_bear")
    if any(ctx.data.site_of(a).zone in ("mountain", "summit") for a in acts) or (
            ctx.day.month in (11, 12, 1, 2, 3, 4) and any(a.indoor_outdoor != "indoor" for a in acts)):
        add("DAY-CHECK-ROAD", "akita_road" if "akita" in prefs else "yamagata_road")
    if any(ctx.data.site_of(a).zone == "island" for a in acts):
        add("DAY-CHECK-FERRY")
    pref = area_pref(ctx, res.plan.area) if res.plan else ""
    if ctx.forecast(pref) is None:
        add("DAY-CHECK-FORECAST", "jma_forecast_akita" if pref == "050000" else "jma_forecast_yamagata")
    return merge_notices(lifted) + out


def build_excluded(res: AssembleResult, ctx: PlanContext, placed: set[str], lang: str = "ja") -> list[Excluded]:
    """入れなかった体験（判定で除外したもの）を、嗜好の点の高い順に最大5件。"""
    evals = res.evals
    focus = set(res.search_areas) if res.search_areas and set(res.search_areas) != set(ctx.data.areas) else set()
    rows = []
    for aid, ev in evals.items():
        a = ev.act
        if ev.block is None or aid in ctx.dismissed or a.primary_tag in ctx.avoid or aid in placed:
            continue
        fs, _ = season_fit(a, ctx.day)
        near = 0.0 if ev.block.rule.id in ("PLAN-SEASON", "PLAN-SEASON-UNKNOWN", "PLAN-EXPIRED") else 0.3
        # 地域を絞って組んだとき（「飛島で」など）は、その地域の体験の理由を先に出す（§13.5）
        other = 1 if focus and ctx.data.site_of(a).area not in focus else 0
        rows.append((other, -(interest_fit(a, ctx) + 0.5 * fs + near), aid, ev))
    rows.sort(key=lambda x: (x[0], x[1], x[2]))
    out = []
    for _, _, aid, ev in rows[:5]:
        a = ev.act
        h = ev.block
        r_what, _, r_why = rule_text(h.rule, lang)
        text = h.what if h.what is not None else r_what
        why = h.why if h.why is not None else r_why
        if why:
            # 英語の文（英訳の what）のあとは空白で続ける。日本語の文のあとは「。」
            en_what = h.what is None and r_what != h.rule.what
            text = f"{text} {why}" if en_what else f"{text}。{why}"
        alts = []
        for alt in a.raw.get("alternatives") or []:
            alt_id = alt.get("activity_id")
            alt_ev = evals.get(alt_id)
            if alt_id in placed or (alt_ev is not None and alt_ev.block is None and alt_id not in ctx.dismissed):
                alts.append(Alternative(activity_id=alt_id, title=ctx.data.activities[alt_id].title,
                                        note=alt.get("note")))
        out.append(Excluded(activity_id=aid, title=a.title,
                            reason=ExcludedReason(rule_id=h.rule.id, level=h.rule.level, text=text),
                            alternatives=alts))
    return out


# ---------------------------------------------------------------------------
# 前提の1行・チップ・天気
# ---------------------------------------------------------------------------


def assumptions(ctx_state, today, data) -> list[Assumption]:
    """前提の1行の各語。default・inferred の語には印（inferred=True）。"""
    c = ctx_state.conditions
    out = []
    d = c.visit_date.value
    out.append(Assumption(
        key="visit_date", label="日付", value_label=md_label(d) if d else "未定",
        inferred=c.visit_date.status != "confirmed",
        options=[OptionItem(value=x.isoformat(), label=f"{lab}（{x.month}/{x.day}）")
                 for lab, x in date_chip_candidates(today)],
    ))
    out += time_assumptions(c, today)
    out.append(Assumption(
        key="party_size", label="人数", value_label=f"{c.party_size.value}人",
        inferred=c.party_size.status != "confirmed",
        options=[OptionItem(value=str(n), label=f"{n}人") for n in range(1, 7)],
    ))
    out.append(Assumption(
        key="youngest", label="同行者", value_label=YOUNGEST_LABELS[c.youngest.value],
        inferred=c.youngest.status != "confirmed",
        options=[OptionItem(value=k, label=v) for k, v in YOUNGEST_LABELS.items()],
    ))
    if c.has_75plus.value or c.has_75plus.status == "confirmed":
        out.append(Assumption(
            key="has_75plus", label="75歳以上の方", value_label="あり" if c.has_75plus.value else "なし",
            inferred=c.has_75plus.status != "confirmed",
            options=[OptionItem(value="true", label="あり"), OptionItem(value="false", label="なし")],
        ))
    out.append(Assumption(
        key="has_car", label="車", value_label="車あり" if c.has_car.value else "車なし",
        inferred=c.has_car.status != "confirmed",
        options=[OptionItem(value="true", label="車あり"), OptionItem(value="false", label="車なし")],
    ))
    for key, lab in (("pets", "ペット"), ("wheelchair", "車椅子")):
        cond = getattr(c, key)
        if cond.value:
            out.append(Assumption(
                key=key, label=lab, value_label="あり", inferred=cond.status != "confirmed",
                options=[OptionItem(value="true", label="あり"), OptionItem(value="false", label="なし")],
            ))
    e = c.effort.value
    out.append(Assumption(
        key="effort", label="体力", value_label=f"{EFFORT_LABELS[e]}（{EFFORT_DESC[e]}）",
        inferred=c.effort.status != "confirmed",
        options=[OptionItem(value=k, label=f"{v}（{EFFORT_DESC[k]}）") for k, v in EFFORT_LABELS.items()],
    ))
    liked = [t for t, i in sorted(ctx_state.interests.items(), key=lambda x: (-x[1].mean, x[0]))
             if i.mean > 0 and not i.avoid]
    avoid = [t for t, i in sorted(ctx_state.interests.items()) if i.avoid]
    val = "・".join(data.tag_labels[t] for t in liked) if liked else "指定なし"
    if avoid:
        val += "（控える: " + "・".join(data.tag_labels[t] for t in avoid) + "）"
    inferred = not liked or any(ctx_state.interests[t].status != "confirmed" for t in liked)
    out.append(Assumption(
        key="interest", label="関心", value_label=val, inferred=inferred,
        options=[OptionItem(value=k, label=v) for k, v in data.tag_labels.items()],
    ))
    return out


START_OPTIONS = ("9:00", "10:00", "11:00", "13:00", "14:00", "15:00")
END_OPTIONS = ("12:00", "13:00", "15:00", "16:00")


def time_assumptions(c, today) -> list[Assumption]:
    """前提の1行の「出発」「終了」（設計書 2026-10-17 §5.2）。

    出発の既定は 9:00（推定の印。今日なら「今から」）。終了の既定は 17:00 と日の入りの早い方で、
    日の入りで切れるときは「16:58（日の入り）まで」と書く（終了時刻が日の入りで切られたときも同じ）。
    """
    d = c.visit_date.value
    st = c.start_time
    if st.value is not None:
        start_label = hm(st.value)
    else:
        start_label = "今から" if d is not None and d == today else hm(DAY_START)
    cap = day_end_of(d)
    end = min(cap, c.end_time.value) if c.end_time.value is not None else cap
    sunset = d is not None and end == cap and cap < DAY_END_MAX
    end_label = f"{hm(end)}（日の入り）まで" if sunset else f"{hm(end)}まで"
    return [
        Assumption(key="start_time", label="出発", value_label=start_label, inferred=st.status != "confirmed",
                   options=[OptionItem(value=x, label=x) for x in START_OPTIONS]),
        Assumption(key="end_time", label="終了", value_label=end_label,
                   inferred=c.end_time.status != "confirmed",
                   options=[*(OptionItem(value=x, label=x) for x in END_OPTIONS),
                            OptionItem(value=END_SUNSET, label="日の入り")]),
    ]


def weather_assumption(w: WeatherSummary, mode: str) -> Assumption:
    """前提の1行の「天気」（気象庁の予報。8日以上先は「予報はまだ出ていません」：§5.3）。"""
    if w.available:
        val = f"{w.text}" + (f"（降水確率{w.pop}%）" if w.pop is not None else "")
    else:
        val = w.note or "予報はまだ出ていません"
    val += "・雨の日版" if mode == "rain" else ""
    return Assumption(key="weather", label="天気", value_label=val, inferred=False)


def uncombined_liked(res: AssembleResult, ctx: PlanContext) -> tuple[list[str], list[str]]:
    """(好み, プランに入らなかった好み)。好みが2つ以上あって入らないものがあるときだけ中身を返す。

    「この日に同じ地域で一緒に組める体験がありませんでした」の注記と「◯◯を中心に」のチップの条件。
    """
    if res.plan is None:
        return [], []
    liked = [t for t in _liked(ctx) if ctx.interests[t].mean >= LIKED_MIN]
    placed = {it.act.primary_tag for it in res.plan.items if it.act} | {
        it.act.secondary_tag for it in res.plan.items if it.act and it.act.secondary_tag}
    missing = [t for t in liked if t not in placed]
    if len(liked) >= 2 and missing:
        return liked, missing
    return [], []


def focus_tags(liked: list[str], missing: list[str]) -> list[str]:
    """「◯◯を中心に」で選べる2つ：入らなかった好みの1番目と、入った好みの1番目（好みの順に並べる）。

    好みが2つなら上位2つと同じ。3つ以上のときに、上位2つだけだと入らなかった関心を選べないことがある。
    """
    placed = [t for t in liked if t not in missing]
    pick = set(missing[:1] + placed[:1]) or set(liked[:2])
    if len(pick) < 2:
        pick |= set([t for t in liked if t not in pick][:2 - len(pick)])
    return [t for t in liked if t in pick]


def chips(res: AssembleResult, ctx: PlanContext, extra: list[tuple[str, str]]) -> list[Chip]:
    """直し方のチップ（§6.4 の順に、条件を満たす4つまで）。"""
    out: list[Chip] = [Chip(id=i, label=l) for i, l in extra]
    plan = res.plan
    labels = ctx.data.tag_labels
    if ctx.pets and (plan is None or not any(it.act for it in plan.items)):
        # ペット同伴だと、同伴できると確認できる体験が無く1件も組めない（GATE-MOBILITY-4）。条件を外す道を先に示す
        out.append(Chip(id="no_pets", label="ペットを連れずに"))
    liked, missing = uncombined_liked(res, ctx)
    if liked:
        # 好みを同じ地域で一緒に組めない日は、どれを中心にするかを選んでもらう（2つ）。注記が名指しする
        # 「ほかの地域で」も、4つの上限で落ちないようにここで足す
        out += [Chip(id=f"focus:{t}", label=f"{labels[t]}を中心に") for t in focus_tags(liked, missing)]
        if res.other_area_ok:
            out.append(Chip(id="other_area", label="ほかの地域で"))
    if plan is not None:
        rainy = res.rain_by_area.get(plan.area, False) or ctx.rainy(area_pref(ctx, plan.area))
        if plan.mode == "fair" and rainy:
            out.append(Chip(id="rain_mode", label="雨の日版"))
        elif plan.mode == "rain":
            out.append(Chip(id="fair_mode", label="晴れの日版"))
    mountain = ctx.interests.get("mountain")
    if ctx.effort != "hard" and mountain is not None and mountain.mean > 0 and not mountain.avoid:
        # 山が好きでも、体力「ふつう」以下では登山（L4）は出ない（§6.2）。上げる道をチップで示す
        out.append(Chip(id="harder", label="しっかり歩く（登山も）"))
    if ctx.effort != "easy":
        out.append(Chip(id="easier", label="もっと楽に"))
    if ctx.has_car:
        out.append(Chip(id="no_car", label="車なしで"))
    if plan is not None:
        liked = _liked(ctx)
        placed = [it.act for it in plan.items if it.act]
        off = [a for a in placed if a.primary_tag not in liked]
        if off:
            tag = liked[1] if len(liked) >= 2 else None
            if tag is None:
                # 好みがまだ無いときは、プランに無い関心のうち地域で多いものを勧める
                in_plan = {a.primary_tag for a in placed}
                counts: dict[str, int] = {}
                for ev in res.evals.values():
                    if ev.block is None and ev.act.primary_tag not in in_plan and \
                            ctx.data.site_of(ev.act).area == plan.area and ev.act.primary_tag not in ctx.avoid:
                        counts[ev.act.primary_tag] = counts.get(ev.act.primary_tag, 0) + 1
                tag = min(counts, key=lambda t: (-counts[t], t)) if counts else None
            if tag:
                out.append(Chip(id=f"more:{tag}", label=f"もっと{labels[tag]}を"))
    if res.other_area_ok:
        out.append(Chip(id="other_area", label="ほかの地域で"))
    if len(out) < 2 and ctx.difficulty_cap is None and plan is not None and any(
            it.act and it.act.difficulty >= 2 for it in plan.items):
        out.append(Chip(id="steep", label="急な道を避ける"))
    seen: set[str] = set()
    uniq = [c for c in out if not (c.id in seen or seen.add(c.id))]
    return uniq[:4]


def date_chips(today, from_tomorrow: bool = False) -> list[DateChip]:
    """日付の候補。from_tomorrow は今日の行程が終わったとき（今日を出さない）。"""
    return [DateChip(id=f"date:{d.isoformat()}", label=f"{lab}（{d.month}/{d.day}）", date=d)
            for lab, d in date_chip_candidates(today) if not (from_tomorrow and d <= today)]


TIME_NOW_CHIP = "time:now"  # 「今から」。/plan（conversations.apply_plan_action）が今の時刻の「time:<分>」に直す
TIME_CHOICES = (("午後から", 13 * 60), ("14時", 14 * 60), ("15時", 15 * 60))
TIME_MORNING = ("朝から（9時）", 9 * 60)


def time_chips(is_today: bool) -> list[TimeChip]:
    """出発時刻の候補（need_time。設計書 2026-10-17 §5.2）。先頭は、今日なら「今から」、
    今日でない日（明日）なら「朝から（9時）」（前の晩に聞かれた人の多くは朝に出る）。"""
    if is_today:
        first = TimeChip(id=TIME_NOW_CHIP, label="今から", minutes=None)
    else:
        first = TimeChip(id=f"time:{TIME_MORNING[1]}", label=TIME_MORNING[0], minutes=TIME_MORNING[1])
    return [first, *(TimeChip(id=f"time:{m}", label=lab, minutes=m) for lab, m in TIME_CHOICES)]


def period_date_chips(period: Period, today, from_tomorrow: bool = False) -> list[DateChip]:
    """幅のある日付の語句（「1月中旬」）の期間の候補日（土日・祝日を先に4つまで）。"""
    first = today + timedelta(days=1) if from_tomorrow else today
    return [DateChip(id=f"date:{d.isoformat()}", label=lab, date=d)
            for lab, d in period_chip_candidates(period, first)]


def weather_summary(res: AssembleResult, ctx: PlanContext) -> WeatherSummary:
    w = ctx.weather
    pref = area_pref(ctx, res.plan.area) if res.plan else "050000"
    fc = ctx.forecast(pref)
    if w is None:
        return WeatherSummary(available=False, note="予報を取得できませんでした")
    if fc is None:
        far = (ctx.day - ctx.now.date()).days >= 7
        return WeatherSummary(
            fetched_at=w.fetched_at, available=False,
            note="予報はまだ出ていません" if far or w.forecast_ok else "予報を取得できませんでした",
        )
    return WeatherSummary(
        fetched_at=w.fetched_at, issued_at=w.forecast_issued.get(pref), text=fc.weather_text, pop=fc.pop,
        temp_max=fc.temp_max, rainy=ctx.rainy(pref), available=True,
    )


def notes(res: AssembleResult, ctx: PlanContext) -> list[str]:
    out = [NOTE_NO_TRAVEL, NOTE_MAP]
    if ctx.start_time is not None and ctx.earliest is not None and ctx.earliest > ctx.start_time:
        out.append("出発を今の時刻にしました")  # 今日で、出発時刻が今より前（§5.2）
    if res.winter_road_closed:
        out.append(NOTE_WINTER_ROAD)
    for aid in res.dropped_pins:
        a = ctx.data.activities.get(aid)
        out.append(f"固定していた「{a.title if a else aid}」は、今の条件では入れられないため外しました")
    # 好みが2つ以上あるのに、この日の地域では全部を入れられないとき（「〜も入れて」で前の好みが消えたように見えないように）
    liked, missing = uncombined_liked(res, ctx)
    if missing:
        labels = ctx.data.tag_labels
        focus = "か".join(f"「{labels[t]}を中心に」" for t in focus_tags(liked, missing))
        other = "。「ほかの地域で」で地域を切り替えることもできます" if res.other_area_ok else ""
        out.append(f"{'・'.join(labels[t] for t in missing)}は、この日に同じ地域で一緒に組める体験がありませんでした。"
                   f"{focus}で、中心にする関心を選べます{other}")
    if res.plan is None:
        if res.search_areas and set(res.search_areas) != set(ctx.data.areas):
            names = "・".join(ctx.data.areas[a] for a in res.search_areas)
            out.append(f"{names}では、この条件で組める体験が見つかりませんでした。"
                       "入れなかった理由を確認するか、ほかの地域を選んでください")
        else:
            out.append("この条件で組める体験が見つかりませんでした。条件を変えてお試しください")
    return out


def area_of(res: AssembleResult, ctx: PlanContext) -> Area | None:
    if res.plan is None:
        return None
    return Area(id=res.plan.area, name=ctx.data.areas[res.plan.area])

