"""Pure, deterministic experience choices before asking for travel conditions."""
from __future__ import annotations

import re

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from app.crud.activity_store import PlanningData
from app.schemas.plan import PlanAction, PlanState, Question, QuestionOption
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


def decide(state: PlanState, now: datetime, weather: WeatherContext | None,
           data: PlanningData, lang: str, *, area: str | None,
           place_label: str | None) -> ExperienceDecision:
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
        act_area = data.site_of(act).area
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
    season = [tag for tag in liked if blocked[tag] >= 2 and usable[tag] <= 1]
    result = ExperienceDecision('none', liked=liked, season_out=season)
    if len(candidates) < 2:
        return result
    matching = [c for c in candidates if {c[1].act.primary_tag, c[1].act.secondary_tag} & set(liked)]
    if liked and not season and (len(matching) == 1 or len({c[2] for c in matching}) == 1):
        result.kind = 'clear'
        return result
    omakase = QuestionOption(answer=t('answer.omakase', lang), label=t('option.omakase', lang), action=PlanAction(kind='chip', chip_id='omakase'))
    place = place_label or t('experience.place', lang)
    if not liked and area is None:
        tags = sorted(counts, key=lambda tag: (-counts[tag], tag))[:6]
        result.kind = 'ask'
        result.option_ids = tags
        result.question = Question(kind='interest', key='interest', text=t('experience.ask', lang, place=place),
            options=[*[QuestionOption(answer=t('answer.interest', lang, tag=render.tag_label(data, tag, lang)), label=render.tag_label(data, tag, lang),
                      action=PlanAction(kind='set_condition', key='interest', value=tag)) for tag in tags], omakase])
        return result
    picks = []
    def pick(pool, fill=False):
        pool = [c for c in pool if c not in picks]
        if pool:
            areas = {c[2] for c in picks}
            tags = {c[1].act.primary_tag for c in picks}
            pool.sort(key=lambda c: (c[2] in areas, c[1].act.primary_tag in tags if fill else False,
                                     -c[0], c[1].act.id))
            picks.append(pool[0])
    for tag in liked:
        if len(picks) == 3:
            break
        pick([c for c in candidates if tag in (c[1].act.primary_tag, c[1].act.secondary_tag)])
    while len(picks) < min(3, len(candidates)):
        pick(candidates, fill=True)
    if len(picks) < 2:
        result.kind = 'clear'
        return result
    tags = t('experience.and', lang).join(render.tag_label(data, tag, lang) for tag in (season or liked)[:2])
    if season:
        text = t('experience.season', lang, tags=tags) + (' ' if lang == 'en' else '') + t('experience.now', lang)
    elif liked:
        text = t('experience.liked', lang, tags=tags)
    else:
        text = t('experience.area', lang, place=place)
    options = []
    for _, ev, act_area, mode in picks:
        act = ev.act
        start = sorted(ev.placements)[0][0]
        reason = render.reason_for(assemble.Item(start=start, span=1, act=act), ctx, mode,
                                   allow_variety=False, lang=lang)
        liked_tag = next((tag for tag in (act.primary_tag, act.secondary_tag) if tag in liked), None)
        detail = ((f"For {render.tag_label(data, liked_tag, lang)} lovers" if lang == "en" else f"{render.tag_label(data, liked_tag, lang)}がお好きな方に")
                  if liked_tag else _card_line(reason.clauses[0] if reason.clauses else t("reason.duration", lang, duration=render.duration_label(act, lang))))
        options.append(QuestionOption(answer=(t("answer.experience_unnamed", lang) if lang == "en" else t("answer.experience", lang, title=act.title)), label=act.title, action=PlanAction(kind='set_condition', key='focus', value=act.id),
            activity_id=act.id, detail=detail,
            area=area_name(data, act_area, lang), duration=render.duration_label(act, lang)))
    result.kind = 'options'
    result.option_ids = [c[1].act.id for c in picks]
    result.question = Question(kind='experience', key='experience', text=text, options=[*options, omakase])
    return result


def _card_line(clause: str) -> str:
    """札の理由の1行は言い切りに（「…関心がありそうなので」→「…関心がありそう」。文の途中で切れて見えた。計画30 の実機）。"""
    return re.sub(r"(?:な)?ので(?=（|$)", "", clause)
