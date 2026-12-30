"""プランの枠（時刻表）・テーマ・昼食・リンクを組み立てる。"""

from __future__ import annotations

from datetime import date as Date
from datetime import timedelta
from urllib.parse import urlsplit

from app.catalog.activity_store import PREF_KEY, Activity
from app.schemas.plan import (
    Link,
    LunchInfo,
    LunchOption,
    Point,
    Slot,
    Theme,
    Tozan,
    number_stays,
)
from app.usecases.i18n import arg_text, t
from app.usecases.planning.core.assemble import (
    AssembleResult,
)
from app.usecases.planning.core.dates import hm, parse_hm
from app.usecases.planning.core.gates import closed_rule_msg
from app.usecases.planning.core.lunch import food_line
from app.usecases.planning.core.plan_context import (
    SLOT_NAMES,
    PlanContext,
    tag_label,
)
from app.usecases.planning.core.templates import NOTE_WINTER_ROAD, TOZAN_NOTE, T  # noqa: F401
from app.usecases.planning.write.render_assumptions import capitalize_first
from app.usecases.planning.write.render_notices import link_for, merge_notices, notice_of
from app.usecases.planning.write.render_notices import rule_text as rule_text
from app.usecases.planning.write.render_notices import unavailable_reason as unavailable_reason
from app.usecases.planning.write.render_reason import duration_label, liked_interests, reason_for

MAPS_URL = "https://www.google.com/maps/search/?api=1&query={lat},{lon}"


def _tozan(a: Activity, ctx: PlanContext, lang: str = "ja") -> Tozan | None:
    if not a.climbing_notification:
        return None
    pref = PREF_KEY.get(ctx.data.site_of(a).prefecture, "")
    prefs = {PREF_KEY.get(ctx.data.sites[s].prefecture, "") for s in a.site_ids} | {pref}
    ids = [i for p in ("akita", "yamagata") if p in prefs for i in (f"tozan_{p}",)]
    ids += ["tozan_akita_eshinsei"] if "akita" in prefs else []
    ids += ["yamap"]
    return Tozan(required=True, links=[l for i in ids if (l := link_for(ctx, i, lang))], note=t("note.tozan", lang))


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
    liked_tags = liked_interests(ctx)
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
                interest_label=capitalize_first(tag_label(ctx.data, a.primary_tag, lang)),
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
