"""前提・天気・直し方のチップ・日付と時刻の候補を組み立てる。"""

from __future__ import annotations

from app.schemas.plan import (
    Assumption,
    Chip,
    DateChip,
    OptionItem,
    TimeChip,
    WeatherSummary,
)
from app.usecases.i18n import t, weather_text
from app.usecases.planning.apply.preferences import END_SUNSET, YOUNGEST_LABELS, day_end_of
from app.usecases.planning.core.assemble import (
    LIKED_MIN,
    AssembleResult,
    area_pref,
)
from app.usecases.planning.core.dates import date_chip_candidates, hm, md_label
from app.usecases.planning.core.plan_context import (
    DAY_END_MAX,
    DAY_START,
    EFFORT_LABELS,
    PlanContext,
    tag_label,
)
from app.usecases.planning.write.render_reason import liked_interests


def capitalize_first(s: str) -> str:
    """見出し・選択肢の語は先頭を大文字に（英語の関心名は文の中で使うので小文字で持つ。日本語は変わらない）。"""
    return s[:1].upper() + s[1:]


def _interest_assumption(ctx_state, data, lang: str) -> Assumption:
    """関心の前提（好む・避ける）の 1 行を組む。"""
    liked = [
        x
        for x, i in sorted(ctx_state.interests.items(), key=lambda y: (-y[1].mean, y[0]))
        if i.mean > 0 and not i.avoid
    ]
    avoid = [x for x, i in sorted(ctx_state.interests.items()) if i.avoid]
    sep = t("sep.list", lang)
    val = sep.join(capitalize_first(tag_label(data, x, lang)) for x in liked) if liked else t("val.no_interest", lang)
    if avoid:
        val += t("val.avoid", lang, tags=sep.join(tag_label(data, x, lang) for x in avoid))
    inferred = not liked or any(ctx_state.interests[x].status != "confirmed" for x in liked)
    return Assumption(
        key="interest",
        label=t("label.interest", lang),
        value_label=val,
        inferred=inferred,
        options=[OptionItem(value=k, label=capitalize_first(tag_label(data, k, lang))) for k in data.tag_labels],
    )


def _effort_assumption(c, lang: str) -> Assumption:
    """体力の前提の 1 行を組む。"""
    e = c.effort.value

    def effort_label(k: str) -> str:
        return t("val.effort", lang, label=t(f"effort.{k}", lang), desc=t(f"effort_desc.{k}", lang))

    return Assumption(
        key="effort",
        label=t("label.effort", lang),
        value_label=effort_label(e),
        inferred=c.effort.status != "confirmed",
        options=[OptionItem(value=k, label=effort_label(k)) for k in EFFORT_LABELS],
    )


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
    out.append(_effort_assumption(c, lang))
    out.append(_interest_assumption(ctx_state, data, lang))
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
    liked = [t for t in liked_interests(ctx) if ctx.interests[t].mean >= LIKED_MIN]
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
        liked = liked_interests(ctx)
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
