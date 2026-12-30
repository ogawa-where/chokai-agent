"""結果を説明する判断の文（decisions）を段ごとに組み立てる。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date as Date
from typing import Any

from app.clients.jma_client import warnings_for
from app.schemas.plan import (
    Decision,
    Excluded,
    PlanState,
    Slot,
    WeatherSummary,
)
from app.usecases.i18n import t, weather_text
from app.usecases.planning.core import assemble
from app.usecases.planning.core.assemble import (
    AssembleResult,
)
from app.usecases.planning.core.dates import md_label, parse_hm
from app.usecases.planning.core.lunch import lunch_areas
from app.usecases.planning.core.peak import result_text
from app.usecases.planning.core.plan_context import (
    PlanContext,
    area_name,
    tag_label,
)
from app.usecases.planning.core.plan_view import rain_text_basis
from app.usecases.planning.write.render_assumptions import focus_tags, uncombined_liked
from app.usecases.planning.write.render_reason import liked_interests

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


def _weather_line(
    res: AssembleResult, ctx: PlanContext, weather: WeatherSummary, state: PlanState, tr: Callable[..., str], lang: str
) -> str:
    """天気の判断の一文（予報・降水確率・組んだモード）を組む。"""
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
    return weather_line


def _safety_lines(res: AssembleResult, ctx: PlanContext, tr: Callable[..., str], lang: str) -> list[str]:
    """気象警報・火山・クマの安全の判断の文を集める。"""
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
    return safety


def _conditions_line(ctx: PlanContext, tr: Callable[..., str], lang: str) -> str:
    """条件と制約の判断の一文（同行者・車・体力・制約）を組む。"""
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
    return conditions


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
    weather_line = _weather_line(res, ctx, weather, state, tr, lang)

    # 気象警報・火山・クマの安全の判断
    safety = _safety_lines(res, ctx, tr, lang)

    # 条件と制約の判断
    conditions = _conditions_line(ctx, tr, lang)

    liked = liked_interests(ctx)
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
