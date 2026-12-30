"""移動の条件を聞く前に、体験の札（候補カード）を決定的に選ぶ。"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from app.catalog.activity_store import PlanningData
from app.schemas.plan import HistoryEntry, PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.schemas.weather import WeatherContext
from app.usecases.i18n import t
from app.usecases.planning.apply.preferences import push_history
from app.usecases.planning.core import assemble, scoring
from app.usecases.planning.core.dates import JST, weekday_ja
from app.usecases.planning.core.plan_context import Evaluated, PlanContext, area_name
from app.usecases.planning.read.preference_mentions import mask_place_names
from app.usecases.planning.write import intake_cards, render, render_assumptions, render_reason
from app.usecases.planning.write.render_notices import unavailable_reason


@dataclass
class ExperienceDecision:
    kind: Literal["clear", "options", "ask", "none"]
    question: Question | None = None
    liked: list[str] = field(default_factory=list)
    season_out: list[str] = field(default_factory=list)
    option_ids: list[str] = field(default_factory=list)


# 鳥海山へ行く・登る・歩く意図は、地名を伏せる前の文で山の意図として読む。「あたりで」「Mt. Chokai」だけは読まない
_GO_TO_CHOKAI = (
    r"鳥海山\s*へ|鳥海(?:山)?\s*(?:に|へ|を|まで)\s*(?:行|い[きくけこ]|登|のぼ|歩|あるき|あるく|向か)"
    r"|\b(?:go(?:ing)? to|climb(?:ing)?|hik(?:e|ing)|walk(?:ing)? (?:up|on|in)|head(?:ing)? (?:to|up))\s+(?:mt\.?\s*|mount\s+)?chokai\b"
)


# 札の候補：（点, 判定, 地域, モード）
_Candidate = tuple[float, Evaluated, str, str]


def _probe_context(state: PlanState, now: datetime, weather: WeatherContext | None, data: PlanningData) -> PlanContext:
    """訪問日（決まっていなければ今日、過ぎていれば明日）で状況を作り直す。"""
    today = now.date()
    known = state.conditions.visit_date.value
    probe = state.model_copy(deep=True)
    if known is not None and known >= today:
        day = known
    else:
        probe.conditions.visit_date.value = today
        day = today + timedelta(days=1) if PlanContext.build(data, probe, now, None).day_over else today
    probe.conditions.visit_date.value = day
    probe.conditions.visit_date.status = "confirmed"
    return PlanContext.build(data, probe, now, weather if known is not None else None)


def _score_candidates(
    state: PlanState, data: PlanningData, ctx: PlanContext, area: str | None, exclude: set[str] | None
) -> tuple[list[_Candidate], Counter[str]]:
    """組める体験を点の高い順に並べる。戻りは（候補 (点, 判定, 地域, モード), 季節外で外れた数をタグごとに）。"""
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
        mode = assemble.mode_for(ctx, act_area)
        ev = evaluator.all(mode)[act.id]
        if ev.block and ev.block.rule.id in ("PLAN-SEASON", "PLAN-SEASON-EDGE"):
            blocked[act.primary_tag] += 1
        if assemble.is_usable(ev, ctx) and ev.placements:
            score = scoring.weighted(scoring.base_score(act, ctx), 0.0) * scoring.penalty(
                act, ctx, list(ev.notices), rain_mode=mode == "rain", access=ev.access
            )
            candidates.append((score, ev, act_area, mode))
    candidates.sort(key=lambda c: (-c[0], c[1].act.id))
    return candidates, blocked


def _season_out_tags(
    state: PlanState, liked: list[str], candidates: list[_Candidate], blocked: Counter[str]
) -> list[str]:
    # 季節外：その関心が主タグの体験が期間外で 2 件以上外れ、組める体験（主・副タグ）が 1 件以下
    usable = Counter(tag for c in candidates for tag in {c[1].act.primary_tag, c[1].act.secondary_tag} if tag)
    return [
        tag
        for tag in liked
        if blocked[tag] >= 2
        and usable[tag] <= 1
        and (
            tag != "mountain"
            or (state.interests[tag].status == "confirmed" and not state.interests[tag].evidence)
            or state.interests[tag].registered
            or re.search(
                r"山|登|のぼ|hiking|hike|mountain|climbing", mask_place_names(state.interests[tag].evidence or ""), re.I
            )
            or re.search(_GO_TO_CHOKAI, state.interests[tag].evidence or "", re.I)
        )
    ]


def _interest_question(
    counts: Counter[str], data: PlanningData, lang: str, place_label: str | None
) -> tuple[Question, list[str]]:
    """関心がまだ分からないとき、組める体験の多いタグから選ぶ問い。戻りは（問い, 選択肢に出したタグ）。"""
    omakase = QuestionOption(
        answer=t("answer.omakase", lang),
        label=t("option.omakase", lang),
        action=PlanAction(kind="chip", chip_id="omakase"),
    )
    tags = sorted(counts, key=lambda tag: (-counts[tag], tag))[:6]
    question = Question(
        kind="interest",
        key="interest",
        text=t("experience.ask", lang, place=place_label) if place_label else t("experience.ask_any", lang),
        options=[
            *[
                QuestionOption(
                    answer=t("answer.interest", lang, tag=render.tag_label(data, tag, lang)),
                    label=render.tag_label(data, tag, lang),
                    action=PlanAction(kind="set_condition", key="interest", value=tag),
                )
                for tag in tags
            ],
            omakase,
        ],
    )
    return question, tags


def _pick_cards(
    state: PlanState, data: PlanningData, candidates: list[_Candidate], liked: list[str]
) -> list[_Candidate]:
    """札に出す体験を最大 3 つ：関心の主タグ→選んだ価値→関心の副タグ→点の順に埋める。"""
    picks = []

    def pick(pool, fill=False, also=()):
        pool = [c for c in pool if c not in picks]
        if pool:
            areas = {c[2] for c in picks}
            tags = {c[1].act.primary_tag for c in picks}
            # 2 つ選んだ人には、もう一方の価値も持つ体験を先に（札が 1 つの価値に寄ると、組んだ日にもう一方が入らない）
            pool.sort(
                key=lambda c: (
                    c[2] in areas,
                    c[1].act.primary_tag in tags if fill else False,
                    -sum(data.value_tags.get(c[1].act.id, {}).get(v, 0) for v in also),
                    -c[0],
                    c[1].act.id,
                )
            )
            picks.append(pool[0])

    for tag in liked:
        if len(picks) == 3:
            break
        pick([c for c in candidates if c[1].act.primary_tag == tag])
    for value in state.chosen_values:
        if len(picks) == 3:
            break
        for strength in (2, 1):
            pool = [
                c for c in candidates if data.value_tags.get(c[1].act.id, {}).get(value) == strength and c not in picks
            ]
            if pool:
                pick(pool, also=[v for v in state.chosen_values if v != value])
                break
    for tag in liked:
        if len(picks) == 3:
            break
        pick([c for c in candidates if tag in (c[1].act.primary_tag, c[1].act.secondary_tag)])
    while len(picks) < min(3, len(candidates)):
        pick(candidates, fill=True)
    return picks


def _cards_text(
    state: PlanState, data: PlanningData, liked: list[str], season: list[str], lang: str, place_label: str | None
) -> str:
    """札の上に出す問いの文：季節外・選んだ価値・言った関心・地域のどれを引くか。"""
    # 会話で言った関心か、登録で利用者が選んだ関心だけ引用する（LLM の推測や既定値は言わない）
    spoken = [tag for tag in liked if state.interests[tag].evidence or state.interests[tag].registered]
    tags = t("experience.and", lang).join(render.tag_label(data, tag, lang) for tag in (season or spoken)[:2])
    if season:
        text = t("experience.season", lang, tags=tags) + (" " if lang == "en" else "") + t("experience.now", lang)
    elif state.chosen_values:
        shorts = (" and " if lang == "en" else "と").join(
            data.value_labels[v]["short_en" if lang == "en" else "short_ja"] for v in state.chosen_values
        )
        text = t("values.cards", lang, values=shorts)
    elif spoken:
        text = t("experience.liked", lang, tags=tags)
    else:
        text = t("experience.area", lang, place=place_label) if place_label else t("experience.area_any", lang)
    if season and state.chosen_values:
        shorts = (" and " if lang == "en" else "と").join(
            data.value_labels[v]["short_en" if lang == "en" else "short_ja"] for v in state.chosen_values
        )
        text = (
            t("experience.season", lang, tags=tags)
            + (" " if lang == "en" else "")
            + t("values.cards", lang, values=shorts)
        )
    return text


def decide(
    state: PlanState,
    now: datetime,
    weather: WeatherContext | None,
    data: PlanningData,
    lang: str,
    *,
    area: str | None,
    place_label: str | None,
    exclude: set[str] | None = None,
) -> ExperienceDecision:
    now = now.astimezone(JST)
    ctx = _probe_context(state, now, weather, data)
    candidates, blocked = _score_candidates(state, data, ctx, area, exclude)
    liked = sorted(
        (tag for tag, i in state.interests.items() if i.mean >= assemble.LIKED_MIN and not i.avoid),
        key=lambda tag: (-state.interests[tag].mean, tag),
    )
    counts = Counter(c[1].act.primary_tag for c in candidates)
    season = _season_out_tags(state, liked, candidates, blocked)
    result = ExperienceDecision("none", liked=liked, season_out=season)
    if len(candidates) < (1 if exclude is not None else 2):
        return result
    matching = [c for c in candidates if {c[1].act.primary_tag, c[1].act.secondary_tag} & set(liked)]
    if (
        exclude is None
        and not (state.intake and "values" in state.asked)
        and liked
        and not season
        and (len(matching) == 1 or len({c[2] for c in matching}) == 1)
    ):
        result.kind = "clear"
        return result
    if (
        exclude is None
        and not liked
        and area is None
        and not state.conditions.areas.value
        and not (state.intake and "values" in state.asked)
    ):
        result.kind = "ask"
        result.question, result.option_ids = _interest_question(counts, data, lang, place_label)
        return result
    picks = _pick_cards(state, data, candidates, liked)
    if len(picks) < (1 if exclude is not None else 2):
        result.kind = "clear"
        return result
    text = _cards_text(state, data, liked, season, lang, place_label)
    options = []
    for _, ev, act_area, _mode in picks:
        act = ev.act
        reason = card_reason(act, state, ctx, lang)
        options.append(
            QuestionOption(
                answer=t("answer.experience", lang, title=act.name(lang)),
                label=act.name(lang),
                action=PlanAction(kind="set_condition", key="focus", value=act.id),
                activity_id=act.id,
                reason=reason,
                area=area_name(data, act_area, lang),
                duration=render_reason.duration_label(act, lang),
            )
        )
    result.kind = "options"
    result.option_ids = [c[1].act.id for c in picks]
    result.question = Question(
        kind="experience", key="experience", text=text, options=[*options, more_option(lang)], free_text=False
    )
    return result


def card_reason(act, state, ctx, lang="ja"):
    """データの 1 文をそのまま引用し、選んだ文脈だけ定型で添える。"""
    data = ctx.data
    line = (data.experience_lines.get(act.id, {}).get(lang) or (act.raw.get("summary") or {}).get(lang) or "").strip()
    # 事実を途中で切ったり欠けたデータを訳したりせず、完結した 1 文だけ残す
    content = re.split(r"(?<=。)|(?<=[.!?])\s+", line, maxsplit=1)[0].rstrip("。.!?")
    central = next((v for v in state.chosen_values if data.value_tags.get(act.id, {}).get(v) == 2), None)
    if central and content:
        label = data.value_labels[central]["short_en" if lang == "en" else "short_ja"]
        return f"For {label}: {content}." if lang == "en" else f"「{label}」を大事にする方へ、{content}。"
    if assemble.in_peak(act, ctx):
        tag = scoring.season_fit(act, ctx.day)[1]
        season = t("season." + tag, lang)
        return (
            f"Now is the season for {season}: {content or act.name(lang)}."
            if lang == "en"
            else f"{season}の見ごろに、{content or act.name(lang)}。"
        )
    tag = render.tag_label(data, act.primary_tag, lang)
    return (
        f"For an interest in {tag}: {content or act.name(lang)}."
        if lang == "en"
        else f"{tag}に関心のある方へ、{content or act.name(lang)}。"
    )


def allowed(state, *, offer_options, first, added_tags, named, fact, warnings, hints):
    """価値先行の聞き取りと従来の体験の札の、共通の出し分け条件。"""
    return (
        offer_options
        and first
        and "experience" not in state.asked
        and not state.pinned
        and state.focus is None
        and not added_tags
        and not named
        and not fact
        and not warnings
        and not hints
    )


def payload(state, before, now, weather, data, lang="ja", *, area=None, place_label=None):
    """チャットと /plan で共通の札の選択（天気の取得はしない）。"""
    if area is None:
        remaining = [a for a in (state.conditions.areas.value or data.areas) if a not in state.excluded_areas]
        area = remaining[0] if len(remaining) == 1 else None
    decision = decide(state, now, weather, data, lang, area=area, place_label=place_label)
    if "experience" not in state.asked:
        state.asked.append("experience")
    if decision.kind != "none":
        push_history(
            state,
            "experience",
            decision.kind,
            None,
            ",".join(decision.option_ids if decision.kind in ("options", "ask") else decision.liked)[:200],
        )
    if decision.kind not in ("options", "ask"):
        return None
    if decision.kind == "ask" and "interest" not in state.asked:
        state.asked.append("interest")
    ack = intake_cards.values_ack(before, state, data, lang)
    if ack:
        # 確認の 1 文のあとで価値を繰り返さない
        text = decision.question.text
        if state.chosen_values:
            shorts = (" and " if lang == "en" else "と").join(
                data.value_labels[v]["short_en" if lang == "en" else "short_ja"] for v in state.chosen_values
            )
            text = text.replace(t("values.cards", lang, values=shorts), t("values.cards_after_ack", lang))
        decision.question.text = ack + (" " if lang == "en" else "") + text
    day = state.conditions.visit_date.value
    return PlanPayload(
        status="need_experience",
        date=day,
        weekday_ja=weekday_ja(day) if day else None,
        plan_state=state,
        assumptions=render_assumptions.assumptions(state, now.date(), data, lang),
        question=decision.question,
    )


def more_option(lang="ja"):
    """札の下に置く小さなチップ。押すとほかの札をめくる。"""
    return QuestionOption(
        label=t("option.more_experiences", lang),
        answer=t("answer.more_experiences", lang),
        action=PlanAction(kind="chip", chip_id="experience_more"),
    )


def more_payload(shown, now, weather, data, lang="ja"):
    """既出の札を除いてめくる。尽きたら直前の札を残す。"""
    state = shown.plan_state.model_copy(deep=True)
    seen = {
        aid
        for h in state.history
        if h.kind == "experience" and h.target == "options"
        for aid in (h.change or "").split(",")
        if aid
    }
    shown_ids = [o.activity_id for o in shown.question.options if o.activity_id]
    if set(shown_ids) - seen:
        # 代替の札や古い snapshot も、次にめくった後で戻ってこないよう記録する
        push_history(state, "experience", "options", None, ",".join(shown_ids))
    seen.update(shown_ids)
    remaining = [a for a in (state.conditions.areas.value or data.areas) if a not in state.excluded_areas]
    decision = decide(
        state,
        now,
        weather,
        data,
        lang,
        area=remaining[0] if len(remaining) == 1 else None,
        place_label=None,
        exclude=seen,
    )
    payload = shown.model_copy(deep=True)
    payload.plan_state = state
    if decision.kind == "options":
        question = decision.question
        assert question is not None  # kind == "options" の決定は問いを持つ
        question.text = t("experience.more", lang)
        payload.question = question
        push_history(state, "experience", "options", None, ",".join(decision.option_ids))
    else:
        payload.question.text = t("experience.exhausted", lang)
        payload.question.options = [
            o
            for o in payload.question.options
            if not (o.action.kind == "chip" and o.action.chip_id == "experience_more")
        ]
    return payload


def unavailable(state, ctx, act, ev, lang="ja"):
    """選んだ体験が組めないとき、近い代わりの体験を 1 度だけ出す。"""
    if any(h.kind == "experience" and h.target == "unavailable" and h.reason == act.id for h in state.history):
        return None
    evaluator = assemble.Evaluator(ctx)
    pool = []
    original = ctx.data.value_tags.get(act.id, {})
    area = ctx.data.site_of(act).area
    for other in ctx.data.activities.values():
        mode = assemble.mode_for(ctx, ctx.data.site_of(other).area)
        candidate = evaluator.all(mode)[other.id]
        if other.id == act.id or not assemble.is_usable(candidate, ctx) or not candidate.placements:
            continue
        shared = sum(min(v, ctx.data.value_tags.get(other.id, {}).get(k, 0)) for k, v in original.items())
        score = scoring.weighted(scoring.base_score(other, ctx), 0) * scoring.penalty(
            other, ctx, candidate.notices, rain_mode=mode == "rain", access=candidate.access
        )
        pool.append(
            (
                (-shared, other.primary_tag != act.primary_tag, ctx.data.site_of(other).area != area, -score, other.id),
                other,
            )
        )
    if not pool:
        return None
    pool.sort(key=lambda x: x[0])
    reason = unavailable_reason(ctx, act, ev, lang)
    options = [
        QuestionOption(
            label=a.name(lang),
            activity_id=a.id,
            action=PlanAction(kind="set_condition", key="focus", value=a.id),
            reason=card_reason(a, state, ctx, lang),
            area=area_name(ctx.data, ctx.data.site_of(a).area, lang),
            duration=render_reason.duration_label(a, lang),
        )
        for _, a in pool[:3]
    ]
    options.append(more_option(lang))
    state.history = [
        *state.history,
        HistoryEntry(
            seq=state.history[-1].seq + 1 if state.history else 1,
            kind="experience",
            target="unavailable",
            reason=act.id,
        ),
    ][-40:]
    state.focus = None
    return PlanPayload(
        status="need_experience",
        date=ctx.day,
        plan_state=state,
        question=Question(
            kind="experience",
            key="experience",
            text=t("experience.unavailable", lang, title=act.name(lang), reason=reason),
            options=options,
            free_text=False,
        ),
    )
