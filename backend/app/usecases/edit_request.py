"""発話がプランの編集の依頼か（edit_requested）の判定。

チャットのルーティング（chat_turn）と意図の規則判定（intent_router）の両方が使うため、どちらにも属さない置き場所に置く。
"""
from __future__ import annotations

import logging
import re

from app.catalog.activity_store import get_planning_data
from app.usecases import plan_day as plan_day_module
from app.usecases.plan_day import (
    asks_fact_beyond_plan,
    day_shape_request,
    has_question_clause_after_request,
)
from app.usecases.planning import edit_ops
from app.usecases.planning.condition_phrases import condition_only
from app.usecases.planning.edit_ops import absent_kind_removal, boundary_request
from app.usecases.planning.edit_parse import _operation_text, is_plan_question, is_plan_reflection

logger = logging.getLogger(__name__)


_EDIT_CUES = re.compile(r'増や|減ら|少なく|多く|もっと|いっぱい|たくさん|遅く|早く|出発|帰り|帰着|お昼|昼食|ランチ|外し|入れ|替え|変え|移し|延ば|縮め|\b(?:more|fewer|less|later|earlier|leave|start|back|lunch|add|remove|drop|swap|replace|move|extend)\b', re.I)


def edit_requested(turn):
    """発話がプランの編集の依頼か（質問・条件の言い直し・プランへの感想は除く）。"""
    if condition_only(turn.user_text) and not plan_day_module.is_question(turn.user_text):
        return False
    if is_plan_question(turn.user_text) or is_plan_reflection(turn.user_text):
        return False
    # 計画62：体力の値の言い直し（「しっかりじゃなくて普通で」）は条件の変更。plan_day が読む（edit_plan の fewer にしない）
    if plan_day_module._named_effort(turn.user_text):
        return False
    data = get_planning_data()
    if not turn.ask_only and ((boundary_request(turn.user_text, data) and any(o.op == 'move' for o in edit_ops.ops_from_text(turn.user_text, turn)))
                              or absent_kind_removal(turn.user_text, turn.latest or turn.plan_payload, data)):
        return True
    if not turn.ask_only and any(
            o.kind in ('longer', 'earlier', 'local', 'scenic', 'short_walk', 'water_break') or o.op == 'move'
            for o in edit_ops.ops_from_text(turn.user_text, turn)):
        return True
    if not turn.ask_only and not asks_fact_beyond_plan(turn.user_text) and any(
            o.op in ('fewer', 'more', 'set_start', 'set_end') or (o.op == 'set_lunch' and plan_day_module.lunch_request(turn.user_text))
            for o in edit_ops.ops_from_text(turn.user_text, turn)):
        return True
    if turn.ask_only or plan_day_module.is_question(turn.user_text) or asks_fact_beyond_plan(turn.user_text) or has_question_clause_after_request(turn.user_text):
        return False
    if re.search(r'について|どんな|詳しく|荷物|\b(?:more about|tell me|bags?|luggage)\b', turn.user_text, re.I):
        return False
    return bool(plan_day_module.edit_turn_requested(turn) or day_shape_request(turn.user_text) or _EDIT_CUES.search(_operation_text(turn.user_text))
                or re.search(r'やっぱり.*(?:時|[:：]).*から', turn.user_text))
