"""価値の問いへの答えを読んで状態に当てる（聞き取りの途中の、価値カードへの返事）。
"""
from __future__ import annotations

import re
from datetime import datetime

from app.catalog.activity_store import PlanningData, get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanAction, PlanPayload, PlanState, ValueId
from app.usecases.i18n import t as tr
from app.usecases.pending_reply import pending_answer
from app.usecases.planning.condition_mentions import (
    _CHILD_JA,
    _COMPANIONS,
    _COMPANIONS_EN,
    car_mention,
    safety_mentions,
)
from app.usecases.planning.date_proposals import carry_period
from app.usecases.planning.dates import JST, find_date_phrases
from app.usecases.planning.engine import build_plan, plan
from app.usecases.planning.evidence import evidence_ok
from app.usecases.planning.origin import stated_origin
from app.usecases.planning.preferences import _push_history, apply_value_words, choose_values
from app.usecases.planning.question_turn import finalize_turn_question
from app.usecases.planning.turn_args import Applied, PlanDayArgs, PlanTurn
from app.usecases.planning.value_mentions import _OMAKASE_VALUES, _mask_value_names, value_mentions
from app.usecases.text import nfkc


def pending_values_answer_guard(turn: PlanTurn) -> bool:
    """Only a short answer to the displayed values question, without other intake facts."""
    shown = turn.plan_payload
    if not (shown and shown.status == "need_question" and shown.question
            and shown.question.key == "values"):
        return False
    if not pending_answer(shown, turn.user_text, turn.lang, (turn.now or datetime.now(JST)).date(), get_planning_data()):
        return False
    if stated_origin(turn.user_text, get_planning_data(), turn.lang):
        return False
    text = nfkc(turn.user_text).lower()
    today = (turn.now or datetime.now(JST)).date()
    # A shortcut must not swallow other requests or intake facts.
    # 価値の問いへの答えでは「〜を知りたい」は問いではない（learn の答え）。疑問の形・疑問詞だけを問いとみる
    asks = bool(re.search(r"[?？]|どこ|いつ|なに|何|どう|どれ|いくら|ですか|ますか|でしょうか|教えて|\b(?:what|where|when|which|how (?:much|long|far|do|can)|is there|are there|can i|can we)\b", text))
    if (len(text) > 160 or asks or re.search(r"\d", text)
            or find_date_phrases(text, today) or safety_mentions(text) or car_mention(text)
            or re.search(r"雨が心配|\bworried about rain\b", text)
            or _CHILD_JA.search(text) or _COMPANIONS.search(text) or _COMPANIONS_EN.search(text)
            or re.search(r"(?<!自転)車|ペット|犬|猫|同行|二人|三人|夫婦|午前|午後|朝|昼|夜|夕方|時刻|週|曜日|今日|明日|来月|今月|今度|\b(?:car|children|kids?|party|friends?|family|couple|two|three|morning|afternoon|evening|night|noon|hours?|time|week|month|today|tomorrow)\b", text)
            or _mask_value_names(re.sub(r"鳥海山|鳥海|mt\.? ?chokai|chokai", "", text)) != re.sub(r"鳥海山|鳥海|mt\.? ?chokai|chokai", "", text)):
        return False  # 公園そのもの（鳥海山）は場所の指定ではない。ほかの地名・体験名は LLM の道すじへ
    return bool(text.strip())


def pending_values_action(turn: PlanTurn) -> PlanAction | None:
    """Recognized free text answers the latest values question just like a tap."""
    if not pending_values_answer_guard(turn):
        return None
    text = turn.user_text
    likes, _ = value_mentions(text, turn.lang, broad=True)
    if likes:
        return PlanAction(kind="set_condition", key="values", value=",".join(likes[:2]))
    if _OMAKASE_VALUES.search(turn.user_text):
        return PlanAction(kind="set_condition", key="values", value="omakase")
    return None


async def answer_pending_values(turn: PlanTurn, settings: Settings) -> PlanPayload | None:
    action = pending_values_action(turn)
    if action is None:
        return None
    _, dislikes = value_mentions(turn.user_text, turn.lang, broad=True)
    return await apply_pending_values_answer(turn, settings, action, dislikes)


async def apply_pending_values_answer(
    turn: PlanTurn, settings: Settings, action: PlanAction, dislikes: list[ValueId],
) -> PlanPayload:
    """Shared tap-equivalent application; router persists observations and transcript."""
    now = turn.now or datetime.now(JST)
    state = turn.current_state()
    apply_value_words(state, [], dislikes, source="text")
    if turn.weather is not None:
        payload = plan(state, now, turn.weather, action, data=get_planning_data(settings), lang=turn.lang)
    else:
        payload = await build_plan(state, action, now=now, settings=settings, lang=turn.lang)
    # 計画61：価値の札に話題の語で答えたときも、受け止めではその語を映す。
    if payload.question and not any(value_mentions(turn.user_text, turn.lang)):
        topic = re.search(r'紅葉|温泉|滝|autumn leaves|fall colors|hot springs?|waterfalls?', turn.user_text, re.I)
        if topic:
            ack = tr('intake.topic', turn.lang, topic=topic[0])
            payload.question.lead = ack + (' ' if turn.lang == 'en' else '')
            payload.question.text = payload.question.lead + tr('values.cards_after_ack', turn.lang)
    payload = await finalize_turn_question(payload, turn, settings)
    shown = turn.plan_payload
    if payload.status == "need_experience":
        payload.notes, payload.date_chips = list(shown.notes), list(shown.date_chips)  # pyright: ignore[reportOptionalMemberAccess]
    else:
        carry_period(shown, payload, turn.lang)  # pyright: ignore[reportArgumentType]
    turn.payloads.append(payload)
    return payload


def _apply_values(args: PlanDayArgs, out: Applied, state: PlanState, text: str, lang: str, data: PlanningData, *,
                  explicit: bool) -> None:
    likes, dislikes = value_mentions(text, lang)
    for item in args.values:
        evidence = _mask_value_names(item.evidence, data).strip()
        if _OMAKASE_VALUES.search(item.evidence or ""):
            # 「おまかせで」から価値を推さない（計画32 の対話の台本 EXP-003：「景色を大事にしますね」と出た）
            out.dropped.append("values:" + item.value)
            continue
        if (item.value in (likes if item.direction == "like" else dislikes) or item.value in value_mentions(item.evidence, lang)[item.direction != "like"]) and evidence_ok(item.evidence, text) and evidence and evidence_ok(evidence, _mask_value_names(text, data)):
            dest = likes if item.direction == "like" else dislikes
            if item.value not in dest:
                dest.append(item.value)
        else:
            out.dropped.append("values:" + item.value)
    if explicit and (likes or _OMAKASE_VALUES.search(text)):
        out.state.chosen_values = []
        if likes:
            choose_values(out.state, likes[:2], source="text")
        if "values" not in out.state.asked:
            out.state.asked.append("values")
        _push_history(out.state, "choose", ",".join(likes[:2]) or "omakase", "values", None)
        if dislikes:
            apply_value_words(out.state, [], dislikes, source="text")
    else:
        recent = [h for h in out.state.history if h.seq > max((h.seq for h in state.history), default=0) and h.kind == "value" and h.reason == "refine"]
        observed = {h.target for h in recent}
        apply_value_words(out.state, [v for v in likes if v not in observed],
                          [v for v in dislikes if v not in observed], source="refine")
        for value in likes:
            if value not in out.state.chosen_values and len(out.state.chosen_values) < 2:
                out.state.chosen_values.append(value)
