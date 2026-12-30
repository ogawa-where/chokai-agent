"""発話がプランの編集の依頼か（edit_requested）の判定。

チャットのルーティング（chat_turn）と意図の規則判定（intent_router）の両方が使うため、どちらにも属さない置き場所に置く。
"""

from __future__ import annotations

import logging
import re

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.apply.condition_phrases import condition_only
from app.usecases.planning.read import edit_request as edit_read
from app.usecases.planning.read.day_shape import day_shape_request
from app.usecases.planning.read.edit_parse import (
    _operation_text,
    edit_turn_requested,
    is_plan_question,
    is_plan_reflection,
)
from app.usecases.planning.read.edit_remove import negated_removal
from app.usecases.planning.read.edit_request import absent_kind_removal, boundary_request
from app.usecases.planning.read.edit_restore import restore_request
from app.usecases.planning.read.preference_mentions import named_effort
from app.usecases.planning.read.request_kind import (
    asks_fact_beyond_plan,
    has_question_clause_after_request,
    is_question,
    lunch_request,
)

logger = logging.getLogger(__name__)


_EDIT_CUES = re.compile(
    r"増や|減ら|少なく|多く|もっと|いっぱい|たくさん|遅く|早く|出発|帰り|帰着|お昼|昼食|ランチ|外し|入れ|替え|変え|移し|延ば|縮め|\b(?:more|fewer|less|later|earlier|leave|start|back|lunch|add|remove|drop|swap|replace|move|extend)\b",
    re.I,
)


def edit_requested(turn):
    """発話がプランの編集の依頼か（質問・条件の言い直し・プランへの感想は除く）。"""
    if condition_only(turn.user_text) and not is_question(turn.user_text):
        return False
    if negated_removal(turn.user_text):  # 「温泉は外さないで」「Don't drop the hot spring」は直しの依頼ではない
        return False
    if is_plan_question(turn.user_text) or is_plan_reflection(turn.user_text):
        return False
    # 体力の値の言い直し（「しっかりじゃなくて普通で」）は条件の変更。plan_day が読む（edit_plan の fewer にしない）
    if named_effort(turn.user_text):
        return False
    data = get_planning_data()
    if not turn.ask_only and (
        (
            boundary_request(turn.user_text, data)
            and any(o.op == "move" for o in edit_read.ops_from_text(turn.user_text, turn))
        )
        or absent_kind_removal(turn.user_text, turn.latest or turn.plan_payload, data)
        or restore_request(turn.user_text, turn.latest or turn.plan_payload, data)
    ):
        return True
    if not turn.ask_only and any(
        o.kind in ("longer", "earlier", "local", "scenic", "short_walk", "water_break") or o.op == "move"
        for o in edit_read.ops_from_text(turn.user_text, turn)
    ):
        return True
    if (
        not turn.ask_only
        and not asks_fact_beyond_plan(turn.user_text)
        and any(
            o.op in ("fewer", "more", "set_start", "set_end") or (o.op == "set_lunch" and lunch_request(turn.user_text))
            for o in edit_read.ops_from_text(turn.user_text, turn)
        )
    ):
        return True
    if (
        turn.ask_only
        or is_question(turn.user_text)
        or asks_fact_beyond_plan(turn.user_text)
        or has_question_clause_after_request(turn.user_text)
    ):
        return False
    if re.search(r"について|どんな|詳しく|荷物|\b(?:more about|tell me|bags?|luggage)\b", turn.user_text, re.I):
        return False
    return bool(
        edit_turn_requested(turn)
        or day_shape_request(turn.user_text)
        or _EDIT_CUES.search(_operation_text(turn.user_text))
        or re.search(r"やっぱり.*(?:時|[:：]).*から", turn.user_text)
    )
