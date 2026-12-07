"""frozen: chat_turn・conversations などが `plan_day.<名前>` で使っている名前だけの暫定の再公開。

planning の中身は役割ごとのサブパッケージ（planning/__init__.py の説明）にあり、外のモジュールは各モジュールを直接 import する。
このファイルは、まだ直していない chat_turn・conversations・saved_plans・intent_router・question_writer のためだけに残す。
それらを直接 import に直したら、このファイルごと消す（planning/legacy.py と同じ扱い）。
"""
from __future__ import annotations

from datetime import datetime

from app.schemas.plan import PlanAction
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.area_mentions import area_mentions
from app.usecases.planning.read.date_proposals import carry_period
from app.usecases.planning.read.day_shape import day_shape_request
from app.usecases.planning.read.edit_parse import edit_turn_requested
from app.usecases.planning.read.preference_mentions import named_effort as _named_effort
from app.usecases.planning.read.request_kind import (
    FACT_WORDS,
    asks_fact_beyond_plan,
    bare_recommendation,
    has_question_clause_after_request,
    is_question,
    lunch_request,
    safety_question,
    wants_plan_first,
)
from app.usecases.planning.read.request_kind import (
    NO as _NO,
)
from app.usecases.planning.read.request_kind import (
    YES as _YES,
)
from app.usecases.planning.read.request_kind import (
    short_reply as _short_reply,
)
from app.usecases.planning.run.pending_answers import (
    SITUATIONAL_WORDS as _SITUATIONAL_WORDS,
)
from app.usecases.planning.run.pending_answers import (
    answer_pending_values,
    apply_pending_values_answer,
    pending_intake_action,
    pending_values_answer_guard,
)
from app.usecases.planning.run.plan_readers import normal_plan_readers, recognized_plan_request
from app.usecases.planning.run.run_plan_day import answer_pending_intake, current_plan_block, run_plan_day
from app.usecases.planning.write.answer_text import (
    kept_reason as _kept_reason,
)
from app.usecases.planning.write.answer_text import (
    pending_question_text,
    plan_answer_text,
    shown_activity_hint,
    strip_change_log,
    unchanged_preference_text,
)
from app.usecases.question_intent import conditional_consultation, question_not_plan

__all__ = ['FACT_WORDS', 'JST', '_NO', '_SITUATIONAL_WORDS', '_YES', 'PlanAction', 'PlanDayArgs', 'PlanTurn', '_kept_reason', '_named_effort', '_short_reply', 'answer_pending_intake', 'answer_pending_values', 'apply_pending_values_answer', 'area_mentions', 'asks_fact_beyond_plan', 'bare_recommendation', 'carry_period', 'conditional_consultation', 'current_plan_block', 'datetime', 'day_shape_request', 'edit_turn_requested', 'has_question_clause_after_request', 'is_question', 'lunch_request', 'normal_plan_readers', 'pending_intake_action', 'pending_question_text', 'pending_values_answer_guard', 'plan_answer_text', 'question_not_plan', 'recognized_plan_request', 'run_plan_day', 'safety_question', 'shown_activity_hint', 'strip_change_log', 'unchanged_preference_text', 'wants_plan_first']
