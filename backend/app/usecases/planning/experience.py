"""Pure, deterministic experience choices before asking for travel conditions."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from app.crud.activity_store import PlanningData
from app.schemas.plan import PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.schemas.weather import WeatherContext
from app.usecases.i18n import t
from app.usecases.planning import assemble, render, scoring
from app.usecases.planning.context import PlanContext
from app.usecases.planning.dates import JST
from app.usecases.planning.preferences import area_name


@dataclass
class ExperienceDecision:
    kind: Literal['clear', 'options', 'ask', 'none']
    question: Question | None = None
    liked: list[str] = field(default_factory=list)
    season_out: list[str] = field(default_factory=list)
    option_ids: list[str] = field(default_factory=list)


# 鳥海山へ行く・登る・歩く意図は、地名を伏せる前の文で山の意図として読む（L2-JA-EXP-003）。「あたりで」「Mt. Chokai」だけは読まない
_GO_TO_CHOKAI = (r'鳥海山\s*へ|鳥海(?:山)?\s*(?:に|へ|を|まで)\s*(?:行|い[きくけこ]|登|のぼ|歩|あるき|あるく|向か)'
                 r'|\b(?:go(?:ing)? to|climb(?:ing)?|hik(?:e|ing)|walk(?:ing)? (?:up|on|in)|head(?:ing)? (?:to|up))\s+(?:mt\.?\s*|mount\s+)?chokai\b')


def decide(state: PlanState, now: datetime, weather: WeatherContext | None,
           data: PlanningData, lang: str, *, area: str | None,
           place_label: str | None, exclude: set[str] | None = None) -> ExperienceDecision:
    now = now.astimezone(JST)
    today = now.date()
    known = state.conditions.visit_date.value
    probe = state.model_copy(deep=True)
    if known is not None and known >= today:
        day = known
    else:
        probe.conditions.visit_date.value = today
        day = today + timedelta(days=1) if PlanContext.build(data, probe, now, None).day_over else today
    probe.conditions.visit_date.value = day
    probe.conditions.visit_date.status = 'confirmed'
    ctx = PlanContext.build(data, probe, now, weather if known is not None else None)
    evaluator = assemble.Evaluator(ctx)
    candidates = []
    blocked = Counter()
    for act in sorted(data.activities.values(), key=lambda a: a.id):
        if exclude is not None and act.id in exclude:
            continue
        act_area = data.site_of(act).area
        if state.conditions.areas.value and act_area not in state.conditions.areas.value:
            continue
        if area is not None and act_area != area:
            continue
        mode = assemble._mode_for(ctx, act_area)
        ev = evaluator.all(mode)[act.id]
        if ev.block and ev.block.rule.id in ('PLAN-SEASON', 'PLAN-SEASON-EDGE'):
            blocked[act.primary_tag] += 1
        if assemble._usable(ev, ctx) and ev.placements:
            score = scoring.weighted(scoring.base_score(act, ctx), 0.0) * scoring.penalty(
                act, ctx, list(ev.notices), rain_mode=mode == 'rain', access=ev.access)
            candidates.append((score, ev, act_area, mode))
    candidates.sort(key=lambda c: (-c[0], c[1].act.id))
    liked = sorted((tag for tag, i in state.interests.items() if i.mean >= assemble.LIKED_MIN and not i.avoid),
                   key=lambda tag: (-state.interests[tag].mean, tag))
    # 季節外：その関心が主タグの体験が期間外で2件以上外れ、組める体験（主・副タグ）が1件以下（実機：滝が5件組めるのに
    # 「多くが季節外」と出た。2026-10-24）
    counts = Counter(c[1].act.primary_tag for c in candidates)
    usable = Counter(tag for c in candidates for tag in {c[1].act.primary_tag, c[1].act.secondary_tag} if tag)
    from app.usecases.plan_day import mask_place_names
    season = [tag for tag in liked if blocked[tag] >= 2 and usable[tag] <= 1
              and (tag != 'mountain'
                   or (state.interests[tag].status == 'confirmed' and not state.interests[tag].evidence)
                   or state.interests[tag].registered
                   or re.search(r'山|登|のぼ|hiking|hike|mountain|climbing', mask_place_names(state.interests[tag].evidence or ''), re.I)
                   or re.search(_GO_TO_CHOKAI, state.interests[tag].evidence or '', re.I))]
    result = ExperienceDecision('none', liked=liked, season_out=season)
    if len(candidates) < (1 if exclude is not None else 2):
        return result
    matching = [c for c in candidates if {c[1].act.primary_tag, c[1].act.secondary_tag} & set(liked)]
    if exclude is None and not (state.intake and "values" in state.asked) and liked and not season and (len(matching) == 1 or len({c[2] for c in matching}) == 1):
        result.kind = 'clear'
        return result
    omakase = QuestionOption(answer=t('answer.omakase', lang), label=t('option.omakase', lang), action=PlanAction(kind='chip', chip_id='omakase'))
    if exclude is None and not liked and area is None and not state.conditions.areas.value and not (state.intake and "values" in state.asked):
        tags = sorted(counts, key=lambda tag: (-counts[tag], tag))[:6]
        result.kind = 'ask'
        result.option_ids = tags
        result.question = Question(kind='interest', key='interest', text=t('experience.ask', lang, place=place_label) if place_label else t('experience.ask_any', lang),
            options=[*[QuestionOption(answer=t('answer.interest', lang, tag=render.tag_label(data, tag, lang)), label=render.tag_label(data, tag, lang),
                      action=PlanAction(kind='set_condition', key='interest', value=tag)) for tag in tags], omakase])
        return result
    picks = []
    def pick(pool, fill=False, also=()):
        pool = [c for c in pool if c not in picks]
        if pool:
            areas = {c[2] for c in picks}
            tags = {c[1].act.primary_tag for c in picks}
            # 2つ選んだ人には、もう一方の価値も持つ体験を先に（札が1つの価値だけに寄ると、組んだ日にもう一方が入らない。
            # 計画32 の被覆率の評価：両方の被覆が A 30% → C 37%）
            pool.sort(key=lambda c: (c[2] in areas, c[1].act.primary_tag in tags if fill else False,
                                     -sum(data.value_tags.get(c[1].act.id, {}).get(v, 0) for v in also),
                                     -c[0], c[1].act.id))
            picks.append(pool[0])
    for tag in liked:
        if len(picks) == 3:
            break
        pick([c for c in candidates if c[1].act.primary_tag == tag])
    for value in state.chosen_values:
        if len(picks) == 3:
            break
        for strength in (2, 1):
            pool = [c for c in candidates if data.value_tags.get(c[1].act.id, {}).get(value) == strength and c not in picks]
            if pool:
                pick(pool, also=[v for v in state.chosen_values if v != value])
                break
    for tag in liked:
        if len(picks) == 3:
            break
        pick([c for c in candidates if tag in (c[1].act.primary_tag, c[1].act.secondary_tag)])
    while len(picks) < min(3, len(candidates)):
        pick(candidates, fill=True)
    if len(picks) < (1 if exclude is not None else 2):
        result.kind = 'clear'
        return result
    # 会話で言った関心か、登録で利用者が選んだ関心だけ引用する（LLM の推測や既定値は言わない）
    spoken = [tag for tag in liked if state.interests[tag].evidence or state.interests[tag].registered]
    tags = t('experience.and', lang).join(render.tag_label(data, tag, lang) for tag in (season or spoken)[:2])
    if season:
        text = t('experience.season', lang, tags=tags) + (' ' if lang == 'en' else '') + t('experience.now', lang)
    elif state.chosen_values:
        shorts = (" and " if lang == "en" else "と").join(data.value_labels[v]["short_en" if lang == "en" else "short_ja"] for v in state.chosen_values)
        text = t("values.cards", lang, values=shorts)
    elif spoken:
        text = t('experience.liked', lang, tags=tags)
    else:
        text = t('experience.area', lang, place=place_label) if place_label else t('experience.area_any', lang)
    if season and state.chosen_values:
        shorts = (" and " if lang == "en" else "と").join(data.value_labels[v]["short_en" if lang == "en" else "short_ja"] for v in state.chosen_values)
        text = t('experience.season', lang, tags=tags) + (' ' if lang == 'en' else '') + t('values.cards', lang, values=shorts)
    options = []
    for _, ev, act_area, _mode in picks:
        act = ev.act
        reason = card_reason(act, state, ctx, lang)
        options.append(QuestionOption(answer=t("answer.experience", lang, title=act.name(lang)), label=act.name(lang), action=PlanAction(kind='set_condition', key='focus', value=act.id),
            activity_id=act.id, reason=reason,
            area=area_name(data, act_area, lang), duration=render.duration_label(act, lang)))
    result.kind = 'options'
    result.option_ids = [c[1].act.id for c in picks]
    result.question = Question(kind='experience', key='experience', text=text, options=[*options, more_option(lang)], free_text=False)
    return result


def card_reason(act, state, ctx, lang="ja"):
    """Quote one complete data sentence; only the selection context is templated."""
    data = ctx.data
    line = (data.experience_lines.get(act.id, {}).get(lang)
            or (act.raw.get("summary") or {}).get(lang) or "").strip()
    # Keep a complete sentence rather than truncating a fact or translating missing data.
    content = re.split(r"(?<=。)|(?<=[.!?])\s+", line, maxsplit=1)[0].rstrip("。.!?")
    central = next((v for v in state.chosen_values
                    if data.value_tags.get(act.id, {}).get(v) == 2), None)
    if central and content:
        label = data.value_labels[central]["short_en" if lang == "en" else "short_ja"]
        return (f"For {label}: {content}." if lang == "en"
                else f"「{label}」を大事にする方へ、{content}。")
    if assemble.in_peak(act, ctx):
        tag = scoring.season_fit(act, ctx.day)[1]
        season = t("season." + tag, lang)
        return (f"Now is the season for {season}: {content or act.name(lang)}." if lang == "en"
                else f"{season}の見ごろに、{content or act.name(lang)}。")
    tag = render.tag_label(data, act.primary_tag, lang)
    return (f"For an interest in {tag}: {content or act.name(lang)}." if lang == "en"
            else f"{tag}に関心のある方へ、{content or act.name(lang)}。")


def allowed(state, *, offer_options, first, added_tags, named, fact, warnings, hints):
    """One gate shared by values-first intake and the original experience step."""
    return (offer_options and first and "experience" not in state.asked and not state.pinned
            and state.focus is None and not added_tags and not named and not fact and not warnings and not hints)


def payload(state, before, now, weather, data, lang="ja", *, area=None, place_label=None):
    """Pure card selection shared by chat and /plan; no weather fetch here."""
    from app.usecases.planning.dates import weekday_ja
    from app.usecases.planning.intake import values_ack
    from app.usecases.planning.preferences import _push_history
    if area is None:
        remaining = [a for a in (state.conditions.areas.value or data.areas) if a not in state.excluded_areas]
        area = remaining[0] if len(remaining) == 1 else None
    decision = decide(state, now, weather, data, lang, area=area, place_label=place_label)
    if "experience" not in state.asked:
        state.asked.append("experience")
    if decision.kind != "none":
        _push_history(state, "experience", decision.kind, None,
                      ",".join(decision.option_ids if decision.kind in ("options", "ask") else decision.liked)[:200])
    if decision.kind not in ("options", "ask"):
        return None
    if decision.kind == "ask" and "interest" not in state.asked:
        state.asked.append("interest")
    ack = values_ack(before, state, data, lang)
    if ack:
        # 確認の1文のあとで価値を繰り返さない（「景色と、のんびりを大事にしますね。景色とのんびりを…」。計画32 の実機）
        text = decision.question.text
        if state.chosen_values:
            shorts = (" and " if lang == "en" else "と").join(
                data.value_labels[v]["short_en" if lang == "en" else "short_ja"] for v in state.chosen_values)
            text = text.replace(t("values.cards", lang, values=shorts), t("values.cards_after_ack", lang))
        decision.question.text = ack + (" " if lang == "en" else "") + text
    day = state.conditions.visit_date.value
    return PlanPayload(status="need_experience", date=day, weekday_ja=weekday_ja(day) if day else None,
                       plan_state=state, assumptions=render.assumptions(state, now.date(), data, lang),
                       question=decision.question)


_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December")


def _iso_date(value):
    from datetime import date as _date
    if isinstance(value, _date):
        return value
    try:
        return _date.fromisoformat(str(value)[:10])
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


def unavailable_reason(ctx, act, ev, lang="ja"):
    """計画67：判定の Hit を根拠に、札・固定解除・返答で同じ理由を使う。"""
    hit = ev.block
    if hit is None:
        return t("experience.reason.time", lang)
    rid = hit.rule.id
    key = None
    if rid == "GATE-ROAD-1":
        # 開通の実績日は、訪問日がその前（春の閉鎖中）のときだけ添える。11月の閉鎖に春の開通日は要らない。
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
    reason = t("experience.reason." + (key or "conditions"), lang)
    # 曜日・営業時間・締切など、判定で得た具体的な文を翻訳済みの形で添える。
    detail = render.what_text(hit, lang) or render.why_text(hit, lang)
    if not detail and key in ("weather", "volcano", "booking", "ferry", "closed", "snow", "bear", "age", "party", "mobility", "pets"):
        what, _, why = render.rule_text(hit.rule, lang)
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
            detail = t("experience.reason.range", lang, dates=("・" if lang != "en" else ", ").join(dict.fromkeys(spans)))
    if detail:
        detail = detail.rstrip("。.")
        if lang != "en" and reason.endswith("の"):
            # 「期間外の（…）ため」でなく「期間外（…）のため」
            reason = f"{reason[:-1]}（{detail}）の"
        else:
            reason = t("experience.reason.detail", lang, reason=reason, detail=detail)
    elif key is None:
        what, _, why = render.rule_text(hit.rule, lang)
        if what or why:
            reason = t("experience.reason.rule", lang, detail=(why or what).rstrip("。."))
    return reason


def unavailable(state, ctx, act, ev, lang="ja"):
    """Offer nearby usable experiences once for a blocked focus."""
    from app.schemas.plan import HistoryEntry
    if any(h.kind == "experience" and h.target == "unavailable" and h.reason == act.id for h in state.history):
        return None
    evaluator = assemble.Evaluator(ctx)
    pool = []
    original = ctx.data.value_tags.get(act.id, {})
    area = ctx.data.site_of(act).area
    for other in ctx.data.activities.values():
        mode = assemble._mode_for(ctx, ctx.data.site_of(other).area)
        candidate = evaluator.all(mode)[other.id]
        if other.id == act.id or not assemble._usable(candidate, ctx) or not candidate.placements:
            continue
        shared = sum(min(v, ctx.data.value_tags.get(other.id, {}).get(k, 0)) for k, v in original.items())
        score = scoring.weighted(scoring.base_score(other, ctx), 0) * scoring.penalty(other, ctx, candidate.notices, rain_mode=mode == "rain", access=candidate.access)
        pool.append(((-shared, other.primary_tag != act.primary_tag, ctx.data.site_of(other).area != area, -score, other.id), other))
    if not pool:
        return None
    pool.sort(key=lambda x: x[0])
    reason = unavailable_reason(ctx, act, ev, lang)
    options = [QuestionOption(label=a.name(lang), activity_id=a.id, action=PlanAction(kind="set_condition", key="focus", value=a.id),
                reason=card_reason(a, state, ctx, lang),
                area=area_name(ctx.data, ctx.data.site_of(a).area, lang), duration=render.duration_label(a, lang)) for _, a in pool[:3]]
    options.append(more_option(lang))
    state.history = [*state.history, HistoryEntry(seq=state.history[-1].seq+1 if state.history else 1,
                                                kind="experience", target="unavailable", reason=act.id)][-40:]
    state.focus = None
    return PlanPayload(status="need_experience", date=ctx.day, plan_state=state,
        question=Question(kind="experience", key="experience", text=t("experience.unavailable", lang, title=act.name(lang),
                          reason=reason), options=options, free_text=False))


def more_option(lang="ja"):
    """計画91：札の下の小さな1つのチップ。「他にないですか」と同じく、ほかの札をめくる。"""
    return QuestionOption(label=t('option.more_experiences', lang), answer=t('answer.more_experiences', lang),
                          action=PlanAction(kind='chip', chip_id='experience_more'))


def more_payload(shown, now, weather, data, lang="ja"):
    """計画58：既出の札を除いてめくる。尽きたら直前の札を残す。"""
    from app.usecases.planning.preferences import _push_history
    state = shown.plan_state.model_copy(deep=True)
    seen = {aid for h in state.history if h.kind == "experience" and h.target == "options"
            for aid in (h.change or "").split(",") if aid}
    shown_ids = [o.activity_id for o in shown.question.options if o.activity_id]
    if set(shown_ids) - seen:
        # 代替の札や古い snapshot も、次にめくった後で戻ってこないよう記録する。計画58
        _push_history(state, "experience", "options", None, ",".join(shown_ids))
    seen.update(shown_ids)
    remaining = [a for a in (state.conditions.areas.value or data.areas) if a not in state.excluded_areas]
    decision = decide(state, now, weather, data, lang, area=remaining[0] if len(remaining) == 1 else None,
                      place_label=None, exclude=seen)
    payload = shown.model_copy(deep=True)
    payload.plan_state = state
    if decision.kind == "options":
        decision.question.text = t("experience.more", lang)
        payload.question = decision.question
        _push_history(state, "experience", "options", None, ",".join(decision.option_ids))
    else:
        payload.question.text = t("experience.exhausted", lang)
        payload.question.options = [o for o in payload.question.options
                                    if not (o.action.kind == "chip" and o.action.chip_id == "experience_more")]
    return payload
