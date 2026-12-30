"""プランの枠・注意・理由・チップ・前提・天気・除外の説明を組み立てる。"""

from __future__ import annotations

import re
from datetime import date as Date
from datetime import timedelta
from typing import Any, cast
from urllib.parse import urlsplit

from app.catalog.activity_store import PREF_CODE, PREF_KEY, Activity, Rule
from app.clients.jma_client import warnings_for
from app.schemas.plan import (
    Alternative,
    Area,
    Assumption,
    Chip,
    DateChip,
    Decision,
    Excluded,
    ExcludedReason,
    Link,
    LunchInfo,
    LunchOption,
    Notice,
    OptionItem,
    PlanState,
    Point,
    Reason,
    ReasonFit,
    Slot,
    Theme,
    TimeChip,
    Tozan,
    WeatherSummary,
    number_stays,
)
from app.usecases.i18n import arg_text, english_rule_text, msg_text, t, weather_text
from app.usecases.planning.apply.preferences import END_SUNSET, YOUNGEST_LABELS, day_end_of
from app.usecases.planning.core import assemble
from app.usecases.planning.core.assemble import (
    LIKED_MIN,
    AssembleResult,
    Evaluator,
    Item,
    area_pref,
    in_peak,
    mode_for,
)
from app.usecases.planning.core.dates import date_chip_candidates, hm, md_label, parse_hm
from app.usecases.planning.core.gates import closed_rule_msg, rain_ok
from app.usecases.planning.core.lunch import food_line, lunch_areas
from app.usecases.planning.core.peak import result_text
from app.usecases.planning.core.plan_context import (
    DAY_END_MAX,
    DAY_START,
    EFFORT_LABELS,
    SLOT_NAMES,
    Hit,
    PlanContext,
    area_name,
    tag_label,
)
from app.usecases.planning.core.plan_view import rain_text_basis
from app.usecases.planning.core.scoring import interest_fit, season_fit
from app.usecases.planning.core.templates import NOTE_WINTER_ROAD, TOZAN_NOTE, T  # noqa: F401
from app.usecases.text import clip_words

LEVEL_ORDER = {"stop": 0, "caution": 1, "check": 2}


def _cap(s: str) -> str:
    """見出し・選択肢の語は先頭を大文字に（英語の関心名は文の中で使うので小文字で持つ。日本語は変わらない）。"""
    return s[:1].upper() + s[1:]


MAX_OPEN_NOTICES = 4
MAPS_URL = "https://www.google.com/maps/search/?api=1&query={lat},{lon}"


def rule_text(rule: Rule, lang: str = "ja") -> tuple[str, str, str]:
    """規則の文 (what, do, why)。lang="en" で英訳があれば英語、無ければ日本語のまま（空にしない）。"""
    en = rule.text_en if lang == "en" else None
    if not en:
        return rule.what, rule.do, rule.why
    what = en.get("what") or rule.what
    do = en.get("do") or rule.do
    why = en.get("why") or rule.why
    if lang == "en":
        what, do, why = (english_rule_text(text) for text in (what, do, why))
    return what, do, why


def _link(ctx: PlanContext, link_id: str | None, lang: str = "ja") -> Link | None:
    l = ctx.data.links.get(link_id or "")
    if not l:
        return None
    label = (l.get("label_en") or f"{urlsplit(l['url']).hostname} (Japanese page)") if lang == "en" else l["label"]
    return Link(label=label, url=l["url"])


def why_text(h: Hit, lang: str = "ja") -> str | None:
    """判定が組み立てた why（h.why_key があれば辞書から lang で、無ければ h.why のまま）。"""
    if h.why_key is None:
        return h.why
    _, _, rule_why = rule_text(h.rule, lang)
    return msg_text(h.why_key, h.why_args, lang, rule_why=rule_why)


def what_text(h: Hit, lang: str = "ja") -> str | None:
    """判定が組み立てた what（h.what_key があれば辞書から lang で、無ければ h.what のまま）。"""
    if h.what_key is None:
        return h.what
    rule_what, _, _ = rule_text(h.rule, lang)
    return msg_text(h.what_key, h.what_args, lang, rule_what=rule_what)


def do_text(h: Hit, lang: str = "ja") -> str | None:
    """判定が組み立てた do（h.do_key があれば辞書から lang で、無ければ h.do のまま）。"""
    if h.do_key is None:
        return h.do
    _, rule_do, _ = rule_text(h.rule, lang)
    return msg_text(h.do_key, h.do_args, lang, rule_do=rule_do)


def notice_of(h: Hit, ctx: PlanContext, act: Activity | None, lang: str = "ja") -> Notice:
    r = h.rule
    link_id = h.link_id or r.check_link_id
    by_pref = r.params.get("check_link_ids_by_pref") if r.params else None
    if by_pref and act is not None:
        link_id = by_pref.get(PREF_KEY.get(ctx.data.site_of(act).prefecture, ""), link_id)
    # 判定が組み立てた文は、辞書の key（what_key・why_key）があれば lang で、無ければ日本語のまま
    what, do, why = rule_text(r, lang)
    return Notice(
        rule_id=r.id,
        level=r.level,
        what=what_text(h, lang) if h.what is not None else what,
        do=do_text(h, lang) if h.do is not None else do,
        why=why_text(h, lang) if h.why is not None else why,
        link=_link(ctx, link_id, lang),
    )


def merge_notices(notices: list[Notice]) -> list[Notice]:
    """同じ文（what・do）の規則は 1 つにまとめ、中止→注意→確認の順に並べる。"""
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


def _liked(ctx: PlanContext) -> list[str]:
    return [t for t, i in sorted(ctx.interests.items(), key=lambda x: (-x[1].mean, x[0])) if i.mean > 0 and not i.avoid]


# プランの中で 1 回だけ言えばよい副句（同行者・体力・交通・段差）。全カードで繰り返すと単調になる
_ONCE_PER_PLAN = {"child", "effort", "transit", "accessibility"}
# 主句の長さの上限（日本語の全角 40 字、英語は半角 60 字でほぼ同じ幅）
_MAIN_CLAUSE_MAX = (40, 60)


# 引用は短い語句だけ（依頼文を丸ごと引くと「『…考えてほしい』とのことなので」のように不自然になる）
_QUOTE_MAX = (20, 40)


def _quotable(evidence: str, lang: str) -> bool:
    if lang == "en":
        return (
            len(evidence.split()) >= 2
            and not re.search(r"[ぁ-ゖァ-ヺ一-龯]", evidence)
            and len(evidence) <= _QUOTE_MAX[1]
        )
    return 4 <= len(evidence) <= _QUOTE_MAX[0]


def join_clauses(clauses: list[str], lang: str) -> str:
    """理由の句を文につなぐ。「…ので」で終わる句は次の句へ「、」でつなぐ。"""
    if lang == "en":
        return ". ".join(clauses)
    out = ""
    for i, clause in enumerate(clauses):
        if i:
            out += "、" if clauses[i - 1].endswith("ので") else "。"
        out += clause
    return out


class _ReasonParts:
    """1 つの体験の理由の句を集める。add は句の文を返しながら、コードと「合う点」の札を記録する。"""

    def __init__(self, it: Item, ctx: PlanContext, lang: str, used: set[str] | None):
        self.it, self.ctx, self.lang, self.used = it, ctx, lang, used
        self.a = cast(Activity, it.act)  # 呼ぶのは体験の入った行だけ
        self.codes: list[Any] = []  # Reason.code が取る決まった語のどれか（先頭が主句の code）
        self.fits: list[ReasonFit] = []
        self.sub: list[str] = []  # 副句（最大 2 つ）

    def add(self, code: str, key: str, label: str | None = None, fit_key: str | None = None, **args: Any) -> str:
        self.codes.append(code)
        if label:
            self.fits.append(ReasonFit(key=fit_key or code, label=label))
        return t(key, self.lang, **args)

    def peak_clause(self) -> str:
        tag = season_fit(self.a, self.ctx.day)[1]
        season = t("season." + tag, self.lang)
        plural = tag in ("autumn_leaves", "alpine_flower")
        return self.add(
            "season",
            "reason.peak" if plural else "reason.peak_single",
            t("fit.peak", self.lang, season=season),
            season=season,
        )

    def value_clause(self, value: str) -> str:
        ctx, lang = self.ctx, self.lang
        return self.add(
            "value",
            "reason.value",
            ctx.data.value_labels[value][f"short_{lang}"],
            fit_key=f"value:{value}",
            wish=t(f"value.wish.{value}", lang),
        )

    def secondary(self, code: str, key: str, label: str | None = None, **args: Any) -> None:
        if len(self.sub) >= 2:
            return
        if code in _ONCE_PER_PLAN and self.used is not None:
            if code in self.used:
                return
            self.used.add(code)
        self.sub.append(self.add(code, key, label, **args))

    def pinned(self) -> Reason:
        """体験カードで選んだ・ピン留めした体験の理由。"""
        a, ctx, lang = self.a, self.ctx, self.lang
        # 体験カードで選んだ体験は、利用者がピン留めしたのではないので「あなたが選んだ体験」と書く。
        chose = a.id not in ctx.explicit_pins
        text = self.add(
            "pinned", "reason.chosen" if chose else "reason.pinned", t("fit.chosen" if chose else "fit.pinned", lang)
        )
        clauses = [text]
        # 選んだ価値が中心の体験を固定したときは、その価値にも触れる
        pinned_value = next((v for v in ctx.chosen_values if ctx.data.value_tags.get(a.id, {}).get(v) == 2), None)
        if pinned_value:
            clauses.append(self.value_clause(pinned_value))
        if ctx.peak_first is True and in_peak(a, ctx):
            clauses.insert(1, self.peak_clause())
        return Reason(
            code="pinned",
            text=(". " if lang == "en" else "。").join(clauses),
            codes=self.codes,
            clauses=clauses,
            fits=self.fits,
        )

    def main(self, allow_variety: bool) -> tuple[list[str], str | None]:
        """主句（価値・関心・季節・ばらつきのいずれか）。戻りは（句, 価値で選ばれたか）。"""
        a, ctx, lang = self.a, self.ctx, self.lang
        clauses = []
        liked = _liked(ctx)
        tag_hit = next((tag for tag in (a.primary_tag, a.secondary_tag) if tag in liked), None)
        _, season_tag = season_fit(a, ctx.day)
        value_hit = next((v for v in ctx.chosen_values if ctx.data.value_tags.get(a.id, {}).get(v) == 2), None)
        if value_hit:
            clauses.append(self.value_clause(value_hit))
        if tag_hit:
            interest = ctx.interests[tag_hit]
            code = "interest" if interest.status == "confirmed" else "interest_inferred"
            label = tag_label(ctx.data, tag_hit, lang)
            # 本人の言葉は発話に実在する語句なので、推定の関心でも引く。ただし一語だけ（『滝』）は引かずタグで言う。
            # 主句は日本語 40 字・英語 60 字までなので、引用は枠の分を引いて切る
            if interest.evidence and interest.evidence in ctx.said and _quotable(interest.evidence, lang):
                budget = _MAIN_CLAUSE_MAX[lang == "en"] - len(t("reason.quote", lang, evidence=""))
                evidence = clip_words(interest.evidence, budget)
                clauses.append(self.add(code, "reason.quote", label, fit_key=tag_hit, evidence=evidence))
            else:
                clauses.append(self.add(code, f"reason.{code}", label, fit_key=tag_hit, tag=label))
        elif not value_hit and season_tag:
            season = t(f"season.{season_tag}", lang)
            peak = ctx.peak_first is True and in_peak(a, ctx)
            clauses.append(self.peak_clause() if peak else self.add("season", "reason.season", season, season=season))
        elif not value_hit and liked and allow_variety:
            clauses.append(self.add("variety", "reason.variety", tag=tag_label(ctx.data, liked[0], lang)))
        return clauses, value_hit

    def add_secondary_clauses(self, mode: str) -> None:
        """副句：見ごろ・雨・子ども・体力・公共交通・時間帯・バリアフリーを、最大 2 つまで。"""
        a, it, ctx, lang, secondary = self.a, self.it, self.ctx, self.lang, self.secondary
        # 価値の主句でも見ごろを副句の先頭に残す
        if ctx.peak_first is True and in_peak(a, ctx) and "season" not in self.codes:
            self.sub.insert(0, self.peak_clause())
            self.sub = self.sub[:2]
        if mode == "rain":
            if a.indoor_outdoor == "indoor" or a.weather <= 1:
                secondary("rain", "reason.rain", t("fit.rain", lang))
            elif a.weather == 2 and rain_ok(a):
                secondary("rain", "reason.rain_walk", t("fit.rain", lang))
        if ctx.youngest != "none" and a.difficulty == 1:
            suffix = "_inferred" if ctx.youngest_status != "confirmed" else ""
            secondary("child", "reason.child" + suffix, t("fit.child" + suffix, lang), duration=duration_label(a, lang))
        # 体力の句は歩く体験にだけ（入浴・ひと休みに「平らな道」は合わない）。推定の体力は言い切らない
        walk = a.category != "rest" and "onsen" not in (a.primary_tag, a.secondary_tag)
        inferred = "" if ctx.effort_status == "confirmed" else "_inferred"
        if walk and ctx.effort == "easy" and a.difficulty == 1:
            secondary("effort", "reason.easy" + inferred, t("fit.easy" + inferred, lang))
        elif walk and ctx.effort == "hard" and a.difficulty >= 3:
            secondary("effort", "reason.hard" + inferred, t("fit.hard" + inferred, lang))
        if not ctx.has_car and set(a.access_modes) & {"train", "route_bus", "shuttle_bus", "shared_taxi", "ferry"}:
            secondary("transit", "reason.transit", t("fit.transit", lang))
        if it.start == 1 and it.span == 1:
            secondary("lunch", "reason.lunch")
        elif it.start == 2 and ("onsen" in (a.primary_tag, a.secondary_tag) or a.category == "rest"):
            secondary("afternoon", "reason.afternoon")
        elif it.start == 0 and a.indoor_outdoor == "outdoor":
            secondary("morning", "reason.morning")
        accessibility = a.raw.get("accessibility") or {}
        if (ctx.has_75plus or ctx.wheelchair) and accessibility.get("wheelchair") == "accessible":
            confirmed = (ctx.has_75plus and ctx.has_75plus_status == "confirmed") or (
                ctx.wheelchair and ctx.wheelchair_status == "confirmed"
            )
            suffix = "" if confirmed else "_inferred"
            secondary("accessibility", "reason.accessibility" + suffix, t("fit.accessibility" + suffix, lang))


def reason_for(
    it: Item, ctx: PlanContext, mode: str, allow_variety: bool = True, lang: str = "ja", used: set[str] | None = None
) -> Reason:
    parts = _ReasonParts(it, ctx, lang, used)
    if it.pinned:
        return parts.pinned()
    clauses, value_hit = parts.main(allow_variety)
    main_code = parts.codes[0] if parts.codes else None
    # 価値が主句のときは、関心が副句の先頭になる
    parts.sub = clauses[1:] if value_hit else []
    if value_hit:
        clauses = clauses[:1]
    parts.add_secondary_clauses(mode)
    # 副句は別々の文にする（「、」でつなぐと読みにくい）。主句が無ければ最初の副句がカードの 1 行になる
    clauses.extend(parts.sub)
    if not clauses:
        clauses.append(parts.add("duration", "reason.duration", duration=duration_label(it.act, lang)))
    code = main_code or "none"
    if lang != "en" and clauses[-1].endswith("ので"):
        clauses[-1] += (
            "選びました"  # 続く句が無いのに「…ので」で切れた文にしない（続く句があれば join_clauses が「、」でつなぐ）
        )
    return Reason(code=code, text=join_clauses(clauses, lang), codes=parts.codes, clauses=clauses, fits=parts.fits)


def duration_label(a: Activity, lang: str = "ja") -> str:
    lo, hi = a.dmin, a.dmax

    def f(m: int) -> str:
        if m < 60:
            return t("dur.min", lang, m=m)
        return t("dur.hour", lang, h=m // 60) if m % 60 == 0 else t("dur.hour_min", lang, h=m // 60, m=m % 60)

    if lo and hi and lo != hi:
        # 単位が同じ範囲は「1–3 h」の形にそろえる
        if lo % 60 == 0 and hi % 60 == 0:
            return t("dur.range_h", lang, lo=lo // 60, hi=hi // 60)
        if hi < 60:
            return t("dur.range_min", lang, lo=lo, hi=hi)
        return t("dur.range", lang, lo=f(lo), hi=f(hi))
    if hi or lo:
        return t("dur.about", lang, d=f(hi or lo))
    return t(f"band.{a.band}", lang) if a.band in (1, 2, 3, 4) else ""


def _tozan(a: Activity, ctx: PlanContext, lang: str = "ja") -> Tozan | None:
    if not a.climbing_notification:
        return None
    pref = PREF_KEY.get(ctx.data.site_of(a).prefecture, "")
    prefs = {PREF_KEY.get(ctx.data.sites[s].prefecture, "") for s in a.site_ids} | {pref}
    ids = [i for p in ("akita", "yamagata") if p in prefs for i in (f"tozan_{p}",)]
    ids += ["tozan_akita_eshinsei"] if "akita" in prefs else []
    ids += ["yamap"]
    return Tozan(required=True, links=[l for i in ids if (l := _link(ctx, i, lang))], note=t("note.tozan", lang))


def source_links(a: Activity, lang: str = "ja") -> list[Link]:
    return _links_from_sources(a.raw.get("sources") or [], lang)


def _links_from_sources(sources: list[dict], lang: str = "ja") -> list[Link]:
    out: list[Link] = []
    for s in sources:
        url = s.get("url")
        if url and url.startswith(("http://", "https://")) and all(l.url != url for l in out):
            label = f"{s.get('organization', '')}「{s['title']}」" if s.get("title") else t("lunch.official", lang)
            if lang == "en":
                label = s.get("label_en") or f"{urlsplit(url).hostname} (Japanese page)"
            out.append(Link(label=label, url=url))
        if len(out) >= 2:
            break
    return out


def _lunch_links(spot, lang: str) -> list[Link]:
    return _links_from_sources(spot.sources, lang)


def _lunch_closed(rule: dict | None, day: Date, lang: str) -> str | None:
    if not rule:
        return None
    # 1 年分の日付を調べ、休みの規則の文言を日付ごとの文に使い回す
    texts = []
    for offset in range(366):
        date = Date(day.year, 1, 1) + timedelta(days=offset)
        msg = closed_rule_msg(rule, date)
        if msg and msg != ("t", "closed.shifted"):
            text = arg_text(msg, lang)
            if text not in texts:
                texts.append(text)
    if rule.get("unparsed"):
        texts.append(rule["unparsed"])
    return t("sep.list", lang).join(texts) or None


def build_slots(res: AssembleResult, ctx: PlanContext, lang: str = "ja") -> list[Slot]:
    plan = res.plan
    bounds = ctx.bounds
    slots: list[Slot] = []
    # 「◯◯のほかに…」と言えるのは、◯◯の体験が行程に入っているときだけ（安全の規則などで外れたのに前提にしない）
    liked_tags = _liked(ctx)
    has_liked = any(
        x.act and (x.act.primary_tag in liked_tags or x.act.secondary_tag in liked_tags)
        for x in (plan.items if plan is not None else ())
    )
    variety_used = False
    used_secondary: set[str] = set()  # 同行者・体力・交通の副句はプランで 1 回だけ
    for it in sorted(plan.items, key=lambda x: (x.begin if x.begin is not None else bounds[x.start], x.start, x.order)):
        name = SLOT_NAMES[it.start]
        # 1 枠に 2 件のときは、それぞれの時刻（1 件目＝枠の開始〜所要、2 件目＝その後〜枠の終わり）
        start = hm(it.begin if it.begin is not None else bounds[it.start])
        end = hm(it.end if it.end is not None else bounds[it.start + it.span])
        # 昼食・自由時間の行
        if it.act is None:
            lunch = it.kind == "lunch"
            spot = it.spot
            site = ctx.data.sites[spot.site_id] if spot else None
            info = None
            if lunch:
                checks = [t(k, lang) for k in it.lunch_checks]
                if it.packed:
                    owner = next((x.act for x in plan.items if x.act and x.begin <= 720 and x.end >= 780), None)
                    included = owner and any(
                        w in str({k: owner.raw.get(k) for k in ("subcategory", "summary", "notes", "price")})
                        for w in ("昼食付", "昼食つき")
                    )
                    checks.append(t("lunch.included" if included else "lunch.packed", lang))
                    if owner:
                        for nearby in ctx.data.lunch_spots.values():
                            if nearby.site_id in owner.site_ids:
                                checks.append(
                                    f"{nearby.name['en']} has {nearby.food['en']} (check opening hours)."
                                    if lang == "en"
                                    else f"{nearby.name['ja']}に{nearby.food['ja']}があります（営業は要確認）"
                                )
                pos = ctx.day_shape.lunch_position or "between"
                # 最初の 5 件の昼食カードは保存済みの payload との互換のため従来の文を使う
                info = LunchInfo(
                    links=_lunch_links(spot, lang) if spot else [],
                    kind_label=t("lunch.kind." + spot.kind, lang) if spot else None,
                    closed=_lunch_closed(spot.closed_rule, ctx.day, lang) if spot else None,
                    spot_id=spot.id if spot else None,
                    name=spot.name[lang] if spot else None,
                    food=(
                        food_line(spot, ctx.data, lang)
                        if spot.id not in {"LUNCH-0001", "LUNCH-0002", "LUNCH-0003", "LUNCH-0004", "LUNCH-0005"}
                        else spot.food[lang]
                    )
                    if spot
                    else None,
                    experience=spot.experience[lang] if spot else None,
                    hours=" / ".join(
                        r["open"] + ("–" if lang == "en" else "〜") + r["close"]
                        for r in (spot.hours or [])
                        if not r.get("months") or ctx.day.month in r["months"]
                    )
                    or None
                    if spot
                    else None,
                    checks=checks,
                    packed=it.packed,
                    position=pos,
                    near_label=ctx.data.sites[ctx.day_shape.lunch_near].display_name(lang)
                    if ctx.day_shape.lunch_near
                    else None,
                    options=[
                        LunchOption(
                            position=p,
                            label=t("lunch.option." + p, lang),
                            spot_name=s.name[lang] if s else None,
                            selected=p == pos,
                        )
                        for p, s in it.lunch_options.items()
                    ]
                    if len({s.id if s else None for s in it.lunch_options.values()}) >= 2
                    else [],
                )
            slots.append(
                Slot(
                    slot=name,
                    no=0,
                    span=1,
                    start=start,
                    end=end,
                    order_in_slot=it.order,
                    kind=("lunch" if spot else "lunch_placeholder") if lunch else "free",
                    title=spot.name[lang] if spot else t("slot.lunch_title" if lunch else "slot.free_title", lang),
                    lunch=info,
                    travel_minutes=it.travel,
                    travel_estimated=it.travel_est,
                    free_minutes=it.end - it.begin if not lunch else None,
                    point=Point(lat=site.lat, lon=site.lon, label=spot.name[lang]) if site else None,
                    maps_url=MAPS_URL.format(lat=site.lat, lon=site.lon) if site else None,
                )
            )
            continue
        # 体験の行
        a = it.act
        site = ctx.data.site_of(a)
        reason = reason_for(
            it, ctx, plan.mode, allow_variety=not variety_used and has_liked, lang=lang, used=used_secondary
        )
        variety_used = variety_used or reason.code == "variety"
        notices = merge_notices([notice_of(h, ctx, a, lang) for h in it.hits])
        access = [notice_of(h, ctx, a, lang) for h in it.access]
        verdict = (
            "check"
            if any(n.level in ("stop", "caution") for n in notices)
            or any(h.rule.id in ("PLAN-TAXI", "PLAN-ACCESS-DAYS") for h in it.access)
            else "ok"
        )
        slots.append(
            Slot(
                slot=name,
                no=0,
                span=it.span,
                start=start,
                end=end,
                kind="activity",
                activity_id=a.id,
                after_sunset=parse_hm(end) > ctx.base_end,
                order_in_slot=it.order,
                travel_minutes=it.travel,
                travel_estimated=it.travel_est,
                title=a.name(lang),
                duration_label=duration_label(a, lang),
                interest_label=_cap(tag_label(ctx.data, a.primary_tag, lang)),
                experience=ctx.data.experience_lines.get(a.id, {}).get(lang),
                value_tags=dict(ctx.data.value_tags[a.id]) if a.id in ctx.data.value_tags else None,
                reason=reason,
                verdict=verdict,
                pinned=it.pinned,
                notices=notices,
                access_notes=access,
                point=Point(lat=site.lat, lon=site.lon, label=site.display_name(lang)),
                maps_url=MAPS_URL.format(lat=site.lat, lon=site.lon),
                links=source_links(a, lang),
                tozan=_tozan(a, ctx, lang),
            )
        )
    return number_stays(slots)


def theme(res: AssembleResult, ctx: PlanContext, lang: str = "ja") -> Theme | None:
    """組んだ体験に属する語句だけを、時間順に使ってテーマの一文を作る。"""
    if res.plan is None:
        return None
    acts = [it.act for it in sorted(res.plan.items, key=lambda it: (it.start, it.order)) if it.act]
    candidates = []
    for nid, row in ctx.data.narratives.items():
        phrases = row.get("phrases", {})
        members = [a for a in acts if nid in a.narrative_ids and phrases.get(a.id, {}).get(lang)]
        if len(members) < 2 or not row.get("title", {}).get(lang):
            continue
        matching = sum(
            any(ctx.data.value_tags.get(a.id, {}).get(v, 0) >= 1 for v in ctx.chosen_values) for a in members
        )
        candidates.append((-len(members), -matching, nid, row, members))
    if candidates:
        _, _, nid, row, members = min(candidates, key=lambda x: x[:3])
        return Theme(
            kind="narrative",
            id=nid,
            text=t(
                "theme.narrative",
                lang,
                title=row["title"][lang],
                first=row["phrases"][members[0].id][lang],
                last=row["phrases"][members[-1].id][lang],
            ),
        )
    values = list(
        dict.fromkeys(
            v
            for v in ctx.chosen_values
            if ctx.data.value_labels.get(v, {}).get(f"short_{lang}")
            and any(ctx.data.value_tags.get(a.id, {}).get(v, 0) >= 1 for a in acts)
        )
    )
    if not values:
        return None
    labels = [ctx.data.value_labels[v][f"short_{lang}"] for v in values]
    return Theme(
        kind="values",
        id=",".join(values),
        text=t("theme.values.two" if len(labels) > 1 else "theme.values.one", lang, a=labels[0], b=labels[-1]),
    )


def free_label(minutes: int, lang: str = "ja") -> str:
    """自由時間の目安（30 分単位に丸める）。「約2時間」「約1時間半」「約30分」。"""
    q = max(1, round(minutes / 30))
    h, half = divmod(q, 2)
    if h == 0:
        return t("free.half_hour", lang)
    return t("free.hours_half" if half else "free.hours", lang, h=h)


def lift_common(slots: list[Slot]) -> list[Notice]:
    """2 枚以上のカードに同じ文で出る確認・注意を、当日に確かめることへ 1 回だけ移す。"""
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


def day_checks(
    res: AssembleResult, ctx: PlanContext, slots: list[Slot], lifted: list[Notice], lang: str = "ja"
) -> list[Notice]:
    acts = [ctx.data.activities[s.activity_id] for s in slots if s.kind == "activity"]
    prefs = sorted({PREF_KEY.get(ctx.data.site_of(a).prefecture, "") for a in acts} - {""})
    out: list[Notice] = []

    def add(rule_id: str, link_id: str | None = None) -> None:
        out.append(notice_of(Hit(T[rule_id], link_id=link_id), ctx, None, lang))

    outdoor_nature = [
        a
        for a in acts
        if a.indoor_outdoor != "indoor" and ctx.data.site_of(a).zone in ("foothill", "mountain", "summit")
    ]
    if outdoor_nature and 4 <= ctx.day.month <= 11:
        add("DAY-CHECK-BEAR", "kumadas" if "akita" in prefs else "yamagata_bear")
    if any(ctx.data.site_of(a).zone in ("mountain", "summit") for a in acts) or (
        ctx.day.month in (11, 12, 1, 2, 3, 4) and any(a.indoor_outdoor != "indoor" for a in acts)
    ):
        add("DAY-CHECK-ROAD", "akita_road" if "akita" in prefs else "yamagata_road")
    if any(ctx.data.site_of(a).zone == "island" for a in acts):
        add("DAY-CHECK-FERRY")
    pref = area_pref(ctx, res.plan.area) if res.plan else ""
    if ctx.forecast(pref) is None:
        add("DAY-CHECK-FORECAST", "jma_forecast_akita" if pref == "050000" else "jma_forecast_yamagata")
    if any(s.after_sunset for s in slots):
        out.append(
            Notice(
                rule_id="PLAN-EVENING", level="check", what=t("note.evening", lang, sunset=hm(ctx.sun.sunset)), do=""
            )
        )
    return merge_notices(lifted) + out


def _excluded_candidates(res: AssembleResult, ctx: PlanContext, placed: set[str]):
    # build_excluded が 5 件に絞る前の候補すべて（却下済み・避ける関心・配置済みは除く）
    return [
        (aid, ev)
        for aid, ev in res.evals.items()
        if ev.block is not None
        and aid not in ctx.dismissed
        and ev.act.primary_tag not in ctx.avoid
        and aid not in placed
    ]


def _block_reason_text(h: Any, lang: str) -> tuple[bool, str]:
    """判定が体験を外した理由の文。戻りは（英訳の what を使ったか, 文）。"""
    # 1 文の中で言語を混ぜない：判定が組み立てた what（日本語）や英訳の無い規則は、理由も日本語にする
    keyed = (h.what is None or h.what_key is not None) and (h.why is None or h.why_key is not None)
    en_what = lang == "en" and keyed and bool(h.rule.text_en)
    sl = "en" if en_what else "ja"
    r_what, _, r_why = rule_text(h.rule, sl)
    text = (what_text(h, sl) if h.what is not None else r_what) or ""
    why = why_text(h, sl) if h.why is not None else r_why
    if why:
        # 英語のプランで英訳の what を使ったときは空白で続ける。日本語の文のあとは「。」
        text = f"{text}{' ' if text.endswith(('.', '!', '?')) else '. '}{why}" if en_what else f"{text}。{why}"
    return en_what, text


def build_excluded(res: AssembleResult, ctx: PlanContext, placed: set[str], lang: str = "ja") -> list[Excluded]:
    """入れなかった体験（判定で除外したもの）を、嗜好の点の高い順に最大 5 件。"""
    evals = res.evals
    focus = set(res.search_areas) if res.search_areas and set(res.search_areas) != set(ctx.data.areas) else set()
    rows = []
    for aid, ev in _excluded_candidates(res, ctx, placed):
        a = ev.act
        fs, _ = season_fit(a, ctx.day)
        near = 0.0 if ev.block.rule.id in ("PLAN-SEASON", "PLAN-SEASON-UNKNOWN", "PLAN-EXPIRED") else 0.3
        # 地域を絞って組んだとき（「飛島で」など）は、その地域の体験の理由を先に出す
        other = 1 if focus and ctx.data.site_of(a).area not in focus else 0
        rows.append((other, -(interest_fit(a, ctx) + 0.5 * fs + near), aid, ev))
    rows.sort(key=lambda x: (x[0], x[1], x[2]))
    out = []
    for _, _, aid, ev in rows[:5]:
        a = ev.act
        h = ev.block
        en_what, text = _block_reason_text(h, lang)
        alts = []
        for alt in a.raw.get("alternatives") or []:
            alt_id = alt.get("activity_id")
            alt_ev = evals.get(alt_id)
            if alt_id in placed or (alt_ev is not None and alt_ev.block is None and alt_id not in ctx.dismissed):
                # 代わりの案の注記は英訳が無ければ公式ページの確認を促す
                note = alt.get("note")
                alts.append(
                    Alternative(
                        activity_id=alt_id,
                        title=ctx.data.activities[alt_id].name(lang),
                        note=arg_text(("q", note), lang) if note else note,
                    )
                )
        out.append(
            Excluded(
                activity_id=aid,
                title=a.name(lang),
                reason=ExcludedReason(rule_id=h.rule.id, level=h.rule.level, text=text),
                alternatives=alts,
            )
        )
    return out


def assumptions(ctx_state, today, data, lang: str = "ja") -> list[Assumption]:
    """前提の各語。default・inferred の語には印（inferred=True）。"""
    c = ctx_state.conditions
    out = []
    d = c.visit_date.value
    yes, no = t("val.yes", lang), t("val.no", lang)
    out.append(
        Assumption(
            key="visit_date",
            label=t("label.visit_date", lang),
            value_label=md_label(d, lang) if d else t("val.undecided", lang),
            inferred=c.visit_date.status != "confirmed",
            options=[
                OptionItem(value=x.isoformat(), label=t("date.chip", lang, lab=lab, m=x.month, d=x.day))
                for lab, x in date_chip_candidates(today, lang)
            ],
        )
    )
    out += time_assumptions(c, today, lang, evening_until=ctx_state.day.evening_until)
    out.append(
        Assumption(
            key="party_size",
            label=t("label.party_size", lang),
            value_label=t("val.people", lang, n=c.party_size.value),
            inferred=c.party_size.status != "confirmed",
            options=[OptionItem(value=str(n), label=t("val.people", lang, n=n)) for n in range(1, 7)],
        )
    )
    out.append(
        Assumption(
            key="youngest",
            label=t("label.youngest", lang),
            value_label=t(f"youngest.{c.youngest.value}", lang),
            inferred=c.youngest.status != "confirmed",
            options=[OptionItem(value=k, label=t(f"youngest.{k}", lang)) for k in YOUNGEST_LABELS],
        )
    )
    if c.has_75plus.value or c.has_75plus.status == "confirmed":
        out.append(
            Assumption(
                key="has_75plus",
                label=t("label.has_75plus", lang),
                value_label=yes if c.has_75plus.value else no,
                inferred=c.has_75plus.status != "confirmed",
                options=[OptionItem(value="true", label=yes), OptionItem(value="false", label=no)],
            )
        )
    car_yes, car_no = t("val.car_yes", lang), t("val.car_no", lang)
    out.append(
        Assumption(
            key="has_car",
            label=t("label.has_car", lang),
            value_label=car_yes if c.has_car.value else car_no,
            inferred=c.has_car.status != "confirmed",
            options=[OptionItem(value="true", label=car_yes), OptionItem(value="false", label=car_no)],
        )
    )
    for key in ("pets", "wheelchair"):
        cond = getattr(c, key)
        if cond.value:
            out.append(
                Assumption(
                    key=key,
                    label=t(f"label.{key}", lang),
                    value_label=yes,
                    inferred=cond.status != "confirmed",
                    options=[OptionItem(value="true", label=yes), OptionItem(value="false", label=no)],
                )
            )
    e = c.effort.value

    def effort_label(k: str) -> str:
        return t("val.effort", lang, label=t(f"effort.{k}", lang), desc=t(f"effort_desc.{k}", lang))

    out.append(
        Assumption(
            key="effort",
            label=t("label.effort", lang),
            value_label=effort_label(e),
            inferred=c.effort.status != "confirmed",
            options=[OptionItem(value=k, label=effort_label(k)) for k in EFFORT_LABELS],
        )
    )
    liked = [
        x
        for x, i in sorted(ctx_state.interests.items(), key=lambda y: (-y[1].mean, y[0]))
        if i.mean > 0 and not i.avoid
    ]
    avoid = [x for x, i in sorted(ctx_state.interests.items()) if i.avoid]
    sep = t("sep.list", lang)
    val = sep.join(_cap(tag_label(data, x, lang)) for x in liked) if liked else t("val.no_interest", lang)
    if avoid:
        val += t("val.avoid", lang, tags=sep.join(tag_label(data, x, lang) for x in avoid))
    inferred = not liked or any(ctx_state.interests[x].status != "confirmed" for x in liked)
    out.append(
        Assumption(
            key="interest",
            label=t("label.interest", lang),
            value_label=val,
            inferred=inferred,
            options=[OptionItem(value=k, label=_cap(tag_label(data, k, lang))) for k in data.tag_labels],
        )
    )
    return out


START_OPTIONS = ("9:00", "10:00", "11:00", "13:00", "14:00", "15:00")
END_OPTIONS = ("12:00", "13:00", "15:00", "16:00")


def time_assumptions(c, today, lang: str = "ja", evening_until: int | None = None) -> list[Assumption]:
    """前提の「出発」「終了」。出発の既定は 9:00（今日なら「今から」）、終了の既定は 17:00 と日の入りの早い方（日の入りで切れるときはそう書く）。"""
    d = c.visit_date.value
    st = c.start_time
    if st.value is not None:
        start_label = hm(st.value)
    else:
        start_label = t("time.now", lang) if d is not None and d == today else hm(DAY_START)
    cap = day_end_of(d)
    end = min(cap, c.end_time.value) if c.end_time.value is not None else cap
    if evening_until is not None:
        # 同意して日の終わりを延ばした行程は、延ばした帰りの時刻まで。PlanContext.end と同じく終了時刻は超えない
        extended = evening_until if c.end_time.value is None else min(evening_until, c.end_time.value)
        end = max(end, extended)
    sunset = d is not None and end == cap and cap < DAY_END_MAX
    end_label = t("val.until_sunset" if sunset else "val.until", lang, t=hm(end))
    return [
        Assumption(
            key="start_time",
            label=t("label.start_time", lang),
            value_label=start_label,
            inferred=st.status != "confirmed",
            options=[OptionItem(value=x, label=x) for x in START_OPTIONS],
        ),
        Assumption(
            key="end_time",
            label=t("label.end_time", lang),
            value_label=end_label,
            inferred=c.end_time.status != "confirmed",
            options=[
                *(OptionItem(value=x, label=x) for x in END_OPTIONS),
                OptionItem(value=END_SUNSET, label=t("val.sunset", lang)),
            ],
        ),
    ]


def weather_assumption(w: WeatherSummary, mode: str, lang: str = "ja") -> Assumption:
    """前提の「天気」（気象庁の予報）。天気の文は日本語のデータなので、英語では語の表で訳す（知らない語はそのまま）。"""
    if w.available:
        val = f"{weather_text(w.text, lang)}" + (t("val.pop", lang, pop=w.pop) if w.pop is not None else "")
    else:
        val = w.note or t("weather.no_forecast", lang)
    return Assumption(key="weather", label=t("label.weather", lang), value_label=val, inferred=False)


def uncombined_liked(res: AssembleResult, ctx: PlanContext) -> tuple[list[str], list[str]]:
    """(好み, プランに入らなかった好み)。好みが 2 つ以上あって入らないものがあるときだけ中身を返す。"""
    if res.plan is None:
        return [], []
    liked = [t for t in _liked(ctx) if ctx.interests[t].mean >= LIKED_MIN]
    placed = {it.act.primary_tag for it in res.plan.items if it.act} | {
        it.act.secondary_tag for it in res.plan.items if it.act and it.act.secondary_tag
    }
    missing = [t for t in liked if t not in placed]
    if len(liked) >= 2 and missing:
        return liked, missing
    return [], []


def focus_tags(liked: list[str], missing: list[str]) -> list[str]:
    """「◯◯を中心に」で選べる 2 つ：入らなかった好みの先頭と入った好みの先頭（好みの順）。3 つ以上でも入らなかった関心を選べるようにする。"""
    placed = [t for t in liked if t not in missing]
    pick = set(missing[:1] + placed[:1]) or set(liked[:2])
    if len(pick) < 2:
        pick |= set([t for t in liked if t not in pick][: 2 - len(pick)])
    return [t for t in liked if t in pick]


def chips(res: AssembleResult, ctx: PlanContext, extra: list[tuple[str, str]], lang: str = "ja") -> list[Chip]:
    """直し方のチップ（条件を満たすものを順に、4 つまで）。"""
    out: list[Chip] = [Chip(id=i, label=l) for i, l in extra]
    plan = res.plan

    def lab(x: str) -> str:
        return tag_label(ctx.data, x, lang)

    if ctx.pets and (plan is None or not any(it.act for it in plan.items)):
        # ペット同伴だと、同伴できると確認できる体験が無く 1 件も組めない（GATE-MOBILITY-4）。条件を外す道を先に示す
        out.append(Chip(id="no_pets", label=t("chip.no_pets", lang)))
    liked, missing = uncombined_liked(res, ctx)
    if liked:
        # 好みを同じ地域で一緒に組めない日は、どれを中心にするかを選んでもらう。注記が名指しする
        # 「ほかの地域で」も、4 つの上限で落ちないようにここで足す
        out += [Chip(id=f"focus:{x}", label=t("chip.focus", lang, tag=lab(x))) for x in focus_tags(liked, missing)]
        if res.other_area_ok:
            out.append(Chip(id="other_area", label=t("chip.other_area", lang)))
    if plan is not None:
        rainy = res.rain_by_area.get(plan.area, False) or ctx.rainy(area_pref(ctx, plan.area))
        if plan.mode == "fair" and rainy:
            out.append(Chip(id="rain_mode", label=t("chip.rain_mode", lang)))
        elif plan.mode == "rain":
            out.append(Chip(id="fair_mode", label=t("chip.fair_mode", lang)))
    mountain = ctx.interests.get("mountain")
    if ctx.effort != "hard" and mountain is not None and mountain.mean > 0 and not mountain.avoid:
        # 山が好きでも、体力「ふつう」以下では登山（L4）は出ないので、上げる道をチップで示す
        out.append(Chip(id="harder", label=t("chip.harder", lang)))
    if ctx.effort != "easy":
        out.append(Chip(id="easier", label=t("chip.easier", lang)))
    if ctx.has_car:
        out.append(Chip(id="no_car", label=t("chip.no_car", lang)))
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
                    if (
                        ev.block is None
                        and ev.act.primary_tag not in in_plan
                        and ctx.data.site_of(ev.act).area == plan.area
                        and ev.act.primary_tag not in ctx.avoid
                    ):
                        counts[ev.act.primary_tag] = counts.get(ev.act.primary_tag, 0) + 1
                tag = min(counts, key=lambda x: (-counts[x], x)) if counts else None
            if tag:
                out.append(Chip(id=f"more:{tag}", label=t("chip.more", lang, tag=lab(tag))))
    if res.other_area_ok:
        out.append(Chip(id="other_area", label=t("chip.other_area", lang)))
    if (
        len(out) < 2
        and ctx.difficulty_cap is None
        and plan is not None
        and any(it.act and it.act.difficulty >= 2 for it in plan.items)
    ):
        out.append(Chip(id="steep", label=t("chip.steep", lang)))
    seen: set[str] = set()
    uniq = [c for c in out if not (c.id in seen or seen.add(c.id))]
    return uniq[:4]


def date_chips(today, from_tomorrow: bool = False, lang: str = "ja") -> list[DateChip]:
    """日付の候補。from_tomorrow は今日の行程が終わったとき（今日を出さない）。英語は "Sat 10/18"。"""
    return [
        DateChip(id=f"date:{d.isoformat()}", label=t("date.chip", lang, lab=lab, m=d.month, d=d.day), date=d)
        for lab, d in date_chip_candidates(today, lang)
        if not (from_tomorrow and d <= today)
    ]


TIME_NOW_CHIP = "time:now"  # 「今から」。/plan（plan_action.apply_plan_action）が今の時刻の「time:<分>」に直す
# (辞書の key, 分)。ラベルは 午後から・14時・15時（英語は From 1 pm・From 2 pm・From 3 pm）
TIME_CHOICES = (("time.afternoon", 13 * 60), ("time.14", 14 * 60), ("time.15", 15 * 60))
TIME_MORNING = ("time.morning", 9 * 60)  # 朝から（9時）


def time_chips(is_today: bool, lang: str = "ja") -> list[TimeChip]:
    """出発時刻の候補。先頭は、今日なら「今から」、明日以降なら「朝から（9時）」。"""
    if is_today:
        first = TimeChip(id=TIME_NOW_CHIP, label=t("time.now", lang), minutes=None)
    else:
        first = TimeChip(id=f"time:{TIME_MORNING[1]}", label=t(TIME_MORNING[0], lang), minutes=TIME_MORNING[1])
    return [first, *(TimeChip(id=f"time:{m}", label=t(k, lang), minutes=m) for k, m in TIME_CHOICES)]


def weather_summary(res: AssembleResult, ctx: PlanContext, lang: str = "ja") -> WeatherSummary:
    w = ctx.weather
    pref = area_pref(ctx, res.plan.area) if res.plan else "050000"
    fc = ctx.forecast(pref)
    if w is None:
        return WeatherSummary(available=False, note=t("weather.failed", lang))
    if fc is None:
        far = (ctx.day - ctx.now.date()).days >= 7
        return WeatherSummary(
            fetched_at=w.fetched_at,
            available=False,
            note=t("weather.no_forecast" if far or w.forecast_ok else "weather.failed", lang),
        )
    return WeatherSummary(
        fetched_at=w.fetched_at,
        issued_at=w.forecast_issued.get(pref),
        text=fc.weather_text,
        weather_code=fc.weather_code,
        pop=fc.pop,
        temp_max=fc.temp_max,
        rainy=ctx.rainy(pref),
        available=True,
    )


def _said_word(tag: str, evidence: str, lang: str) -> str:
    """利用者が言った関心の語（「滝を見に行きたい」なら「滝」）。タグ名より本人の言葉で言うために使う。"""
    from app.usecases.planning.read.preference_mentions import INTEREST_WORDS, en_word, mask_place_names

    ja, en = INTEREST_WORDS[cast(Any, tag)]
    evidence = mask_place_names(evidence)  # 「鳥海の滝」の「海」を拾わない
    match = re.search(
        en_word(en) if lang == "en" or not re.search(r"[ぁ-ゖァ-ヺ一-龯]", evidence) else ja, evidence, re.I
    )
    return match[0] if match else ""


def blocked_wish_notes(res: AssembleResult, ctx: PlanContext, lang: str = "ja") -> list[str]:
    """言われた関心の体験が安全の規則（GATE-*）でどれも入らなかったとき、その理由を 1 文で言う。"""
    if res.plan is None:
        return []
    placed = {it.act.id for it in res.plan.items if it.act}
    placed_tags = {tag for it in res.plan.items if it.act for tag in (it.act.primary_tag, it.act.secondary_tag) if tag}
    out = []
    for tag, interest in ctx.interests.items():
        if (
            not interest.evidence
            or interest.evidence not in ctx.said
            or interest.avoid
            or interest.mean <= 0
            or tag in placed_tags
        ):
            continue
        blocked = [
            ev
            for aid, ev in res.evals.items()
            if ev.block is not None
            and ev.block.rule.id.startswith("GATE-")
            and aid not in placed
            and tag in (ev.act.primary_tag, ev.act.secondary_tag)
            and aid not in ctx.dismissed
        ]
        # 安全の規則以外の理由（時間・点数）で入らなかった候補があるなら、規則のせいとは言えない
        spare = any(
            ev.block is None
            and aid not in placed
            and aid not in ctx.dismissed
            and tag in (ev.act.primary_tag, ev.act.secondary_tag)
            for aid, ev in res.evals.items()
        )
        if not blocked or spare:
            continue
        hit = blocked[0].block
        assert hit is not None  # blocked は block のある評価だけ
        if hit.rule.id == "GATE-ROAD-1" and res.winter_road_closed:
            continue  # 冬期閉鎖は note.winter_road が言っている
        label = _said_word(tag, interest.evidence, lang) or tag_label(ctx.data, tag, lang)
        if hit.rule.id == "GATE-SOLO-3":
            out.append(t("note.wish_solo_winter", lang, label=label))
        else:
            _, reason = _block_reason_text(hit, lang)
            out.append(t("note.wish_blocked", lang, label=label, reason=reason.removesuffix(".")))
    return out


def notes(res: AssembleResult, ctx: PlanContext, lang: str = "ja") -> list[str]:
    out = []
    if res.plan:
        first = next((it for it in res.plan.items if it.act), None)
        if first is not None and first.act is not None and ctx.start < DAY_START:
            travel = assemble.travel_leg(ctx, None, first.act.first_site)[0]
            if first.begin - ctx.start - travel >= 30:
                out.append(t("note.early_wait", lang, t=hm(first.begin)))
        out.extend(
            t(k, lang)
            for it in res.plan.items
            for k in it.lunch_checks
            if k in ("lunch.named_unavailable", "lunch.none_near")
        )
    if res.count_unavailable:
        out.append(t("note.count_unavailable", lang))
    if res.winter_road_closed:
        out.append(t("note.winter_road", lang))
    out.extend(blocked_wish_notes(res, ctx, lang))
    for aid in res.dropped_pins:
        a = ctx.data.activities.get(aid)
        ev = Evaluator(ctx).all(mode_for(ctx, ctx.data.site_of(a).area))[aid] if a else None
        reason = unavailable_reason(ctx, a, ev, lang) if ev else t("experience.reason.conditions", lang)
        out.append(t("note.pin_dropped", lang, title=a.name(lang) if a else aid, reason=reason))
    if res.plan is None:
        if res.search_areas and set(res.search_areas) != set(ctx.data.areas):
            names = t("sep.list", lang).join(area_name(ctx.data, a, lang) for a in res.search_areas)
            out.append(t("note.none_in_areas", lang, names=names))
        else:
            out.append(t("note.none_found", lang))
    return list(dict.fromkeys(out))


def area_of(res: AssembleResult, ctx: PlanContext, lang: str = "ja") -> Area | None:
    if res.plan is None:
        return None
    return Area(id=res.plan.area, name=area_name(ctx.data, res.plan.area, lang))


_CONTINUE = object()  # 段が結果を返さずに次の段へ進むときの印（None も正当な結果なので別に持つ）


class _DecisionsRun:
    """decisions の各段が共有する入力と途中の値。段が書いた値を、あとの段が読む。"""

    def __init__(
        self,
        res: AssembleResult,
        ctx: PlanContext,
        state: PlanState,
        weather: WeatherSummary,
        excluded: list[Excluded],
        slots: list[Slot],
        lang: str,
    ) -> None:
        self.res = res
        self.ctx = ctx
        self.state = state
        self.weather = weather
        self.excluded = excluded
        self.slots = slots
        self.lang = lang
        self.area_line: Any = None
        self.conditions: Any = None
        self.focus: Any = None
        self.out: Any = None
        self.safety: Any = None
        self.tr: Any = None
        self.uncombined: Any = None
        self.weather_line: Any = None


def _decisions_weather_and_safety(r: _DecisionsRun) -> Any:
    """地域・好み・天気・安全の判断の文を集める。"""
    area_line, conditions, ctx, focus, lang, res, safety, state, uncombined, weather, weather_line = (
        r.area_line,
        r.conditions,
        r.ctx,
        r.focus,
        r.lang,
        r.res,
        r.safety,
        r.state,
        r.uncombined,
        r.weather,
        r.weather_line,
    )

    def tr(key: str, **args) -> str:
        return t("decision." + key, lang, **args)

    # 好みが 2 つ以上あるのに、この日の地域では全部を入れられないとき（前の好みが消えたように見えないように）
    liked, missing = uncombined_liked(res, ctx)
    if missing:
        focus = t("sep.or", lang).join(
            t("note.focus_chip", lang, chip=t("chip.focus", lang, tag=tag_label(ctx.data, x, lang)))
            for x in focus_tags(liked, missing)
        )
        other = t("note.other_area", lang) if res.other_area_ok else ""
        names = t("sep.list", lang).join(tag_label(ctx.data, x, lang) for x in missing)
        uncombined = Decision(
            key="uncombined", text=t("note.uncombined", lang, missing=names, focus=focus, other=other)
        )
    else:
        uncombined = None
    mode = res.plan.mode if res.plan else "fair"
    if weather.available:
        forecast = weather_text(weather.text or "", lang)
        if weather.pop is not None:
            forecast += t("sep.list", lang) + tr("pop", pop=weather.pop)
        weather_line = tr("forecast", day=md_label(ctx.day, lang), forecast=forecast)
    elif ctx.weather is not None and ((ctx.day - ctx.now.date()).days >= 7 or ctx.weather.forecast_ok):
        weather_line = tr("no_forecast", day=md_label(ctx.day, lang))
    else:
        weather_line = tr("failed")
    # 結果が空なら選ばれたモードは無いので、雨の日版を組んだとは言わない
    if res.plan is None:
        weather_line += tr("none")
    else:
        if state.weather_mode != "auto":
            weather_line += tr(f"request_{mode}")
        elif not weather.available:
            weather_line += tr("assume_fair")
        else:
            # 予報の文が雨でない（くもり・雪）のに雨の日版で組むときは、「雨の予報」と言い換えない
            weather_line += tr(
                {"cloudy": "mode_rain_likely", "snow": "mode_snow"}.get(
                    rain_text_basis(weather.text or ""), "mode_rain"
                )
                if mode == "rain"
                else f"mode_{mode}"
            )
    if not weather.available:
        weather_line += tr("check_forecast")

    # 気象警報・火山・クマの安全の判断
    areas = {ctx.data.site_of(it.act).area for it in res.plan.items if it.act} if res.plan else set(res.search_areas)
    municipalities = sorted({s.municipality for s in ctx.data.sites.values() if s.area in areas})
    safety = []
    if not ctx.warnings_known:
        safety.append(tr("warnings_unknown"))
    elif not ctx.warnings_apply:
        safety.append(tr("warnings_later"))
    else:
        warnings = [
            w for m in municipalities for w in warnings_for(ctx.weather, m) if w.level in ("special", "warning")
        ]
        safety.append(
            t("sep.list", lang).join(dict.fromkeys(f"{w.municipality}: {w.name}" for w in warnings))
            if warnings
            else tr("no_warnings")
        )
    level = ctx.volcano_level()
    if level is None:
        safety.append(tr("volcano_unknown"))
    else:
        key = "volcano_assumed" if ctx.weather.volcano.level is None else "volcano"
        safety.append(tr(key, level=level))
    for notice in ctx.data.notices:
        period = notice.get("period") or {}
        if (
            notice.get("type") == "bear_warning"
            and notice.get("status") == "active"
            and period.get("start")
            and period.get("end")
            and Date.fromisoformat(period["start"]) <= ctx.day <= Date.fromisoformat(period["end"])
        ):
            safety.append(tr("bear"))
            break

    # 条件と制約の判断
    constraints = []
    mountain = ctx.interests.get("mountain")
    if ctx.effort != "hard" and mountain and mountain.mean > 0 and not mountain.avoid:
        constraints.append(tr("mountain", effort=t(f"effort.{ctx.effort}", lang)))
    if ctx.difficulty_cap is not None:
        constraints.append(tr("steep"))
    if not ctx.has_car:
        constraints.append(tr("no_car"))
    conditions = tr(
        "conditions",
        party=ctx.party,
        youngest=t(f"youngest.{ctx.youngest}", lang),
        car=t("val.car_yes" if ctx.has_car else "val.car_no", lang),
        effort=t(f"effort.{ctx.effort}", lang),
        constraints="".join(constraints),
    ).rstrip()

    liked = _liked(ctx)
    area_line = (
        tr("interests", tags=t("sep.list", lang).join(tag_label(ctx.data, tag, lang) for tag in liked))
        if liked
        else tr("no_interests")
    )
    r.area_line = area_line
    r.conditions = conditions
    r.focus = focus
    r.safety = safety
    r.tr = tr
    r.uncombined = uncombined
    r.weather_line = weather_line
    return _CONTINUE


def _decisions_conditions(r: _DecisionsRun) -> Any:
    """条件（体力・年齢・車・同行者）の判断の文。"""
    area_line, conditions, ctx, excluded, focus, lang, out, res, safety, slots, tr, weather_line = (
        r.area_line,
        r.conditions,
        r.ctx,
        r.excluded,
        r.focus,
        r.lang,
        r.out,
        r.res,
        r.safety,
        r.slots,
        r.tr,
        r.weather_line,
    )
    if res.plan is None:
        area_line += tr("no_area")
    else:
        area = area_name(ctx.data, res.plan.area, lang)
        if any(it.pinned for it in res.plan.items):
            area_line += tr("pinned", area=area)
        elif res.search_areas and set(res.search_areas) != set(ctx.data.areas):
            area_line += tr(
                "other_area",
                area=area,
                excluded=t("sep.list", lang).join(
                    area_name(ctx.data, a, lang) for a in ctx.data.areas if a not in res.search_areas
                ),
            )
        else:
            area_line += tr("area", area=area)
    out = [
        Decision(key="weather", text=weather_line),
        Decision(key="safety", text=tr("safety", parts=t("sep.list", lang).join(safety))),
        Decision(key="conditions", text=conditions),
        Decision(key="area", text=area_line),
    ]
    if res.plan:
        focus = lunch_areas(res.plan.items, ctx, res.search_areas)
        meal = next((it for it in res.plan.items if it.spot), None)
        if meal is not None and meal.spot is not None and ctx.data.sites[meal.spot.site_id].area not in focus:
            previous = next((it for it in reversed(res.plan.items[: res.plan.items.index(meal)]) if it.act), None)
            following = next((it for it in res.plan.items[res.plan.items.index(meal) + 1 :] if it.act), None)
            anchor = previous or following
            minutes, estimated = assemble.travel_leg(
                ctx, anchor.act.first_site if anchor and anchor.act else None, meal.spot.site_id
            )
            explicit = bool(ctx.day_shape.lunch_spot or ctx.day_shape.lunch_near)
            if lang == "en":
                reason = (
                    "For your requested lunch location"
                    if explicit
                    else "No documented lunch option fits this itinerary in this area"
                )
                text = f"{reason}, travel to {meal.spot.name[lang]} (about {minutes} minutes by car)."
            else:
                reason = (
                    "ご希望の昼食の場所に合わせて"
                    if explicit
                    else "この辺りには資料にある昼食の場所で行程に合う候補がないので"
                )
                text = f"{reason}、{meal.spot.name[lang]}まで出ます（車 約{minutes}分）。"
            out.append(Decision(key="lunch_area", text=text))
    if ctx.peak_first is True:
        out.append(Decision(key="peak", text=result_text(res, ctx, slots, lang)))
    if excluded:
        reasons = list(dict.fromkeys(e.reason.text for e in excluded))[:2]
        if lang == "en":
            reasons = [reason.removesuffix(".") for reason in reasons]
        # 件数は出さない：候補の総数（他の地域も含む）は、行程の「入れなかった体験 N 件」（表示した数）と食い違って見える
        out.append(
            Decision(key="excluded", text=tr("excluded", reasons=("／" if lang == "ja" else "; ").join(reasons)))
        )
    activities = [s for s in slots if s.kind == "activity"]
    placed = tr("none")
    if activities:
        lunch = next((s for s in slots if s.lunch and not s.lunch.packed), None)
        placed = tr(
            "placed",
            count=len(activities),
            start=min(slots, key=lambda s: parse_hm(s.start)).start,
            end=max(slots, key=lambda s: parse_hm(s.end)).end,
            lunch=tr("lunch", time=lunch.start) if lunch else "",
        )
    out.append(Decision(key="placed", text=placed))
    r.area_line = area_line
    r.focus = focus
    r.out = out
    return _CONTINUE


def _decisions_result(r: _DecisionsRun) -> Any:
    """結果（置いた体験・除外・組み合わせられなかった好み）の判断の文を足して返す。"""
    out, uncombined = r.out, r.uncombined
    if uncombined:
        out.append(uncombined)
    return out


def decisions(
    res: AssembleResult,
    ctx: PlanContext,
    state: PlanState,
    weather: WeatherSummary,
    excluded: list[Excluded],
    slots: list[Slot],
    lang: str = "ja",
) -> list[Decision]:
    """実際の結果を説明する判断の文を作る（組み立てや門の判定は変えない）。"""
    r = _DecisionsRun(res, ctx, state, weather, excluded, slots, lang)
    for step in (_decisions_weather_and_safety, _decisions_conditions):
        result = step(r)
        if result is not _CONTINUE:
            return result
    return _decisions_result(r)


def travel_note(ctx, lang="ja"):
    text = (
        "Travel times are estimates from road distances. Check road closures, seasonal closures and bear sightings on the day."
        if lang == "en"
        else "移動時間は道路の距離からの目安です。通行止め・季節閉鎖・クマの出没は当日に確認してください。"
    )
    if not ctx.has_car:
        text += (
            " Without a car, driving times are still used (bus and taxi waits are not included)."
            if lang == "en"
            else "車なしでも車の所要時間で組んでいます（バス・タクシーの待ち時間は含みません）。"
        )
    return text


def unavailable_reason(ctx, act, ev, lang="ja"):
    """判定の Hit を根拠に、札・固定解除・返答で共通に使う「組めない理由」の文を返す。"""
    hit = ev.block
    if hit is None:
        return t("experience.reason.time", lang)
    rid = hit.rule.id
    key = None
    if rid == "GATE-ROAD-1":
        # 開通の実績日は、訪問日がその前（春の閉鎖中）のときだけ添える（11 月の閉鎖に春の開通日は要らない）
        road = ctx.data.activities.get("ACT-0605")
        for w in (road.raw.get("open_windows") or []) if road else []:
            s = _iso_date(w.get("start"))
            if w.get("basis") == "actual" and s and s.year == ctx.day.year and ctx.day < s:
                return t("experience.reason.actual_open", lang, date=_md_label(s, lang))
        return t("experience.reason.road", lang)
    if rid == "GATE-LEAD-1":
        dl = next((v[1] for k, v in (hit.why_args or ()) if k == "d" and isinstance(v, tuple) and v[0] == "dt"), None)
        if dl is not None:
            return t("experience.reason.deadline", lang, date=_md_label(dl, lang))
    if rid == "PLAN-SEASON-EDGE":
        return t("experience.reason.season_edge", lang)  # 期間の外ではなく、例年の期間の境目で今年の日程が分からない
    if "SEASON" in rid:
        key = "season_unknown" if "UNKNOWN" in rid else "season"
    elif "RAIN" in rid:
        key = "rain"
    elif "WX" in rid:
        key = "weather"
    elif "HOURS-CLOSED" in rid or "FAC" in rid:
        key = "closed"
    elif "EFFORT" in rid or "STEEP" in rid or rid == "PLAN-L5":
        return t("experience.reason.effort", lang, effort=t("effort." + ctx.effort, lang))
    elif "NOCAR" in rid or "ACCESS" in rid:
        key = "access"
    elif "BOOKING" in rid or "LEAD" in rid:
        key = "booking"
    elif "FERRY" in rid:
        key = "ferry"
    elif "VOL" in rid:
        key = "volcano"
    elif "DAY" in rid or "HOURS-TIME" in rid:
        key = "time"
    elif "STAY" in rid:
        key = "stay"
    elif "EXPIRED" in rid:
        key = "expired"
    elif "SNOW" in rid:
        key = "snow"
    elif "BEAR" in rid:
        key = "bear"
    elif "AGE" in rid:
        key = "age"
    elif "SOLO" in rid or "CAP" in rid:
        key = "party"
    elif rid in ("GATE-MOBILITY-3", "GATE-MOBILITY-4"):
        key = "pets"
    elif "MOBILITY" in rid or "WHEELCHAIR" in rid:
        key = "mobility"
    elif "PETS" in rid:
        key = "pets"
    if key == "rain":  # 予報の文が雪・くもり、または利用者の指定のときは「雨の予報の」と言わない
        key = {"snow": "rain_snow", "likely": "rain_likely", "asked": "rain_asked"}.get(
            ctx.rain_basis(PREF_CODE.get(ctx.data.site_of(act).prefecture, "")), "rain"
        )
    reason = t("experience.reason." + (key or "conditions"), lang)
    # 曜日・営業時間・締切など、判定で得た具体的な文を翻訳済みの形で添える
    detail = None if (key or "").startswith("rain") else what_text(hit, lang) or why_text(hit, lang)
    if not detail and key in (
        "weather",
        "volcano",
        "booking",
        "ferry",
        "closed",
        "snow",
        "bear",
        "age",
        "party",
        "mobility",
        "pets",
    ):
        what, _, why = rule_text(hit.rule, lang)
        detail = what or why
    if key == "season" and not detail:
        windows = act.raw.get("open_windows") or []
        dated = [w for w in windows if str(w.get("start", "")).startswith(str(ctx.day.year))]
        selected = dated or [w for w in windows if w.get("year") is None]
        spans = []
        for w in selected:
            if not (w.get("start") and w.get("end")):
                continue
            a, b = _md_label(w["start"], lang), _md_label(w["end"], lang)
            spans.append(a if a == b else (f"{a}〜{b}" if lang != "en" else f"{a} to {b}"))
        if spans:
            detail = t(
                "experience.reason.range", lang, dates=("・" if lang != "en" else ", ").join(dict.fromkeys(spans))
            )
    if detail:
        detail = detail.rstrip("。.")
        if lang != "en" and reason.endswith("の"):
            # 「期間外の（…）ため」でなく「期間外（…）のため」
            reason = f"{reason[:-1]}（{detail}）の"
        else:
            reason = t("experience.reason.detail", lang, reason=reason, detail=detail)
    elif key is None:
        what, _, why = rule_text(hit.rule, lang)
        if what or why:
            reason = t("experience.reason.rule", lang, detail=(why or what).rstrip("。."))
    return reason


_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _iso_date(value):
    if isinstance(value, Date):
        return value
    try:
        return Date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _md_label(value, lang):
    """日付（date・datetime・YYYY-MM-DD・MM-DD）を「6月1日」／“June 1”に。"""
    if hasattr(value, "month"):
        m, d = value.month, value.day
    else:
        parts = str(value)[:10].split("-")
        if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
            return str(value)
        m, d = int(parts[-2]), int(parts[-1])
    return f"{_MONTHS[m - 1]} {d}" if lang == "en" else f"{m}月{d}日"
