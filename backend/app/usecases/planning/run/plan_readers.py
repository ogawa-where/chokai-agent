"""表示中のプランがあるとき、発話が「プランを組み直す・直す依頼」か、通常の計画経路で読むものかを決める。
既存の語の判定と、直しの操作の読み取りの両方を見る。
"""

from __future__ import annotations

import re
from datetime import datetime

from app.catalog.activity_store import PlanningData, get_planning_data
from app.schemas.plan import PlanState
from app.usecases.dialogue.question_intent import explicit_plan_request, question_not_plan
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.apply.condition_phrases import condition_only
from app.usecases.planning.core.dates import JST, find_date_phrases
from app.usecases.planning.core.origin import explicit_origin, stated_destination
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.condition_mentions import car_mention, safety_mentions
from app.usecases.planning.read.date_proposals import proposes_date, turn_anchor
from app.usecases.planning.read.day_shape import day_shape_actions, day_shape_request
from app.usecases.planning.read.edit_parse import edit_turn_requested, is_plan_question, removal_requested
from app.usecases.planning.read.edit_request import absent_kind_removal, boundary_request, ops_from_text
from app.usecases.planning.read.edit_restore import restore_request
from app.usecases.planning.read.preference_mentions import (
    explicit_interest_mentions,
    named_effort,
    wish_interest_mentions,
)
from app.usecases.planning.read.request_kind import (
    asks_fact_beyond_plan,
    aversion_request,
    has_question_clause_after_request,
    is_question,
    lunch_request,
    safety_question,
    wants_another_plan,
)
from app.usecases.planning.read.value_mentions import value_mentions
from app.usecases.planning.write.directions import requested
from app.usecases.planning.write.previous_plan import reuse_requested


def only_date_changed(args: PlanDayArgs, prev: PlanState, user_text: str, now: datetime, data: PlanningData) -> bool:
    """date_text を除いた引数で、表示中のプランの状態が何も変わらないか（条件・嗜好・時刻・チップ・注記）。"""
    rest = apply_args(
        args.model_copy(update={"date_text": None}),
        prev,
        user_text,
        now.date(),
        data,
        now_minutes=now.hour * 60 + now.minute,
        date_from_text=False,
        time_from_text=False,
    )
    return not rest.changed and not rest.chips and not rest.warnings


def normal_plan_readers(turn: PlanTurn) -> bool:
    """操作の形では保持できない既存の読み取りは通常の計画経路へ渡す。"""
    if safety_question(turn.user_text) or (
        question_not_plan(turn.user_text, turn.lang) and not (turn.plan_payload and turn.plan_payload.status == "ok")
    ):
        return False
    if explicit_plan_request(turn.user_text) and not (turn.plan_payload and turn.plan_payload.status == "ok"):
        return True
    if reuse_requested(turn.user_text):
        return True
    if requested(turn.user_text):
        return True
    text = turn.user_text
    today = (turn.now or datetime.now(JST)).date()
    if condition_only(text, today) and not is_question(text):
        return True
    if stated_destination(text, get_planning_data(), turn.lang):
        return True
    if explicit_origin(text, get_planning_data(), turn.lang):
        return True
    if turn.ask_only or is_plan_question(text):
        return True
    # 種類を最後・最初へ置く依頼、プランに無い種類を外す依頼は、関心の語を含んでも好みの経路にしない
    if (
        (boundary_request(text, get_planning_data()) and any(o.op == "move" for o in ops_from_text(text, turn)))
        or absent_kind_removal(text, turn.latest or turn.plan_payload, get_planning_data())
        or restore_request(text, turn.latest or turn.plan_payload, get_planning_data())
        or (removal_requested(text, get_planning_data()) and any(o.op == "remove" for o in ops_from_text(text, turn)))
    ):  # 「温泉は要らない」も、好みではなくその体験を外す直し
        return False
    if any(
        (o.op == "set_lunch" and o.target)
        or o.kind in ("relaxed", "one", "scenic", "short_walk", "water_break", "longer", "earlier", "local", "indoor")
        or (o.op == "fewer" and "詰め込みすぎ" in text)
        for o in ops_from_text(text, turn)
    ):
        return False
    if asks_fact_beyond_plan(text):
        return True
    if is_question(text):
        # 「自然体験を組み込めないですか」は問いの形の直し。
        return not (
            edit_turn_requested(turn)
            or any(
                o.op in ("fewer", "more", "set_start", "set_end") or (o.op == "set_lunch" and lunch_request(text))
                for o in ops_from_text(text, turn)
            )
        )
    if (
        find_date_phrases(text, today, turn_anchor(turn))
        or proposes_date(text, today, turn_anchor(turn))
        or safety_mentions(text)
        or car_mention(text)
        or explicit_interest_mentions(text, turn.lang)
        or wish_interest_mentions(text, turn.lang)
        or any(value_mentions(text, turn.lang))
    ):
        return True
    if aversion_request(text):
        return True
    shape = day_shape_actions(text)
    if any(key != "count_total" for key, _ in shape):
        return True
    # 午後からは既存の13時という意味を維持し、行程の固定による拒否を避ける。
    return bool(re.search(r"午後から|early afternoon|時間.*歩け|hours?.*walk", text, re.I))


def recognized_plan_request(turn: PlanTurn) -> bool:
    """既存の判定か操作の読み取りが認識した依頼。"""
    if safety_question(turn.user_text) or (
        question_not_plan(turn.user_text, turn.lang) and not (turn.plan_payload and turn.plan_payload.status == "ok")
    ):
        return False
    if explicit_plan_request(turn.user_text) and not (turn.plan_payload and turn.plan_payload.status == "ok"):
        return True
    if reuse_requested(turn.user_text):
        return True
    if requested(turn.user_text):
        return True
    if turn.ask_only or is_plan_question(turn.user_text):
        return False
    if is_question(turn.user_text) and not (
        edit_turn_requested(turn)
        or has_question_clause_after_request(turn.user_text)
        or (
            find_date_phrases(turn.user_text, (turn.now or datetime.now(JST)).date(), turn_anchor(turn))
            and (
                proposes_date(turn.user_text, (turn.now or datetime.now(JST)).date(), turn_anchor(turn))
                or re.search(r"\b(?:go|make|change|switch)\b", turn.user_text, re.I)
            )
        )
        or wants_another_plan(turn.user_text, date_changed=True)
    ):
        if not ops_from_text(turn.user_text, turn):
            return False
    return (
        edit_turn_requested(turn)
        or day_shape_request(turn.user_text)
        or bool(named_effort(turn.user_text))
        or normal_plan_readers(turn)
        or bool(ops_from_text(turn.user_text, turn))
    )
