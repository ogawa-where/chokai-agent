"""`/chat` からプランを組む経路の入口（docs/21_stage2_design.md §6.5・§7.1・§7.3）。

中身は `usecases/planning/` の各モジュールに役割ごとに分かれている（読む順は下）。ここは、chat_turn・
conversations・tools・pending_reply など外のモジュールが `plan_day.<名前>` で使う名前だけを再公開する。

  turn_args       引数のモデル・スキーマ・PlanTurn・Applied（データの型）
  evidence 〜 name_match / *_mentions / request_kind / day_shape / date_proposals
                  発話の語句を読む（純粋な関数。状態は見ない）
  answer_text / plan_summary   答えの文と LLM に返す要約
  apply_args      LLM の引数を発話と照合して状態に当てる（§6.5 の検査）
  value_answers / intake_turn / edit_reply / plan_readers   聞き取り・直しへの答えと依頼の判定
  run_plan_day    plan_day の本体（段は shown_plan_stages・plan_build_stages）
カードの全体（PlanPayload）は `PlanTurn` に置き、chat_turn が SSE `plan` で直接クライアントへ送る。
"""
from __future__ import annotations

from datetime import datetime

from app.clients.jma_client import fetch_weather_context
from app.schemas.plan import PlanAction
from app.usecases.planning.answer_text import (
    NEED_DATE_TEXT,
    _kept_reason,
    day_over_text,
    need_time_text,
    pending_question_text,
    plan_answer_text,
    shown_activity_hint,
    strip_change_log,
    unchanged_preference_text,
)
from app.usecases.planning.area_mentions import (
    _AREA_GENERIC,
    _AREA_LANDMARKS,
    _AREA_READINGS,
    area_mention,
    area_mentions,
)
from app.usecases.planning.condition_mentions import car_mention
from app.usecases.planning.date_proposals import carry_period, resolve_date
from app.usecases.planning.dates import JST, find_date_phrases
from app.usecases.planning.day_shape import day_shape_request
from app.usecases.planning.edit_reply import edit_turn_requested
from app.usecases.planning.intake_turn import _SITUATIONAL_WORDS, pending_intake_action
from app.usecases.planning.name_match import _fold
from app.usecases.planning.plan_readers import normal_plan_readers, recognized_plan_request
from app.usecases.planning.plan_summary import question_summary, summarize_payload
from app.usecases.planning.preference_mentions import _INTEREST_WORDS, _named_effort
from app.usecases.planning.request_kind import (
    _NO,
    _YES,
    FACT_WORDS,
    _short_reply,
    asks_fact_beyond_plan,
    bare_recommendation,
    has_question_clause_after_request,
    is_question,
    lunch_request,
    safety_question,
    stop_questions_requested,
    wants_plan_first,
)
from app.usecases.planning.run_plan_day import answer_pending_intake, current_plan_block, run_plan_day
from app.usecases.planning.turn_args import PLAN_DAY_SCHEMA, EditArg, PlanDayArgs, PlanTurn
from app.usecases.planning.value_answers import (
    answer_pending_values,
    apply_pending_values_answer,
    pending_values_answer_guard,
)
from app.usecases.planning.value_mentions import _OMAKASE_VALUES, value_mentions
from app.usecases.prompts.plan import INSTRUCTION_OK
from app.usecases.question_intent import conditional_consultation, question_not_plan

__all__ = ['FACT_WORDS', 'INSTRUCTION_OK', 'JST', 'NEED_DATE_TEXT', 'PLAN_DAY_SCHEMA', '_AREA_GENERIC', '_AREA_LANDMARKS', '_AREA_READINGS', '_INTEREST_WORDS', '_NO', '_OMAKASE_VALUES', '_SITUATIONAL_WORDS', '_YES', 'EditArg', 'PlanAction', 'PlanDayArgs', 'PlanTurn', '_fold', '_kept_reason', '_named_effort', '_short_reply', 'answer_pending_intake', 'answer_pending_values', 'apply_pending_values_answer', 'area_mention', 'area_mentions', 'asks_fact_beyond_plan', 'bare_recommendation', 'car_mention', 'carry_period', 'conditional_consultation', 'current_plan_block', 'datetime', 'day_over_text', 'day_shape_request', 'edit_turn_requested', 'fetch_weather_context', 'find_date_phrases', 'has_question_clause_after_request', 'is_question', 'lunch_request', 'need_time_text', 'normal_plan_readers', 'pending_intake_action', 'pending_question_text', 'pending_values_answer_guard', 'plan_answer_text', 'question_not_plan', 'question_summary', 'recognized_plan_request', 'resolve_date', 'run_plan_day', 'safety_question', 'shown_activity_hint', 'stop_questions_requested', 'strip_change_log', 'summarize_payload', 'unchanged_preference_text', 'value_mentions', 'wants_plan_first']
