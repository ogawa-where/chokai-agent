"""表示中の直しの案への短い返事（はい・このまま）を、保存された操作へ戻す。
"""
from __future__ import annotations

from app.schemas.plan import PlanPayload
from app.usecases.planning.edit_parse import EditSpec, is_edit_request
from app.usecases.planning.request_kind import _NO, _YES, _short_reply
from app.usecases.planning.turn_args import PlanTurn


def edit_answer(shown: PlanPayload, text: str) -> EditSpec | None:
    """表示中の案への短い返事を、保存された操作へ戻す。"""
    q = shown.question
    if not q or q.kind != 'edit':
        return None
    word = _short_reply(text)
    yes = word in _YES
    for i, option in enumerate(q.options):
        if option.action.kind == 'edit' and (word == option.label.casefold() or (yes and i == 0)):
            return EditSpec.loads(option.action.value)  # pyright: ignore[reportArgumentType]
    return None


def edit_turn_requested(turn: PlanTurn) -> bool:
    return is_edit_request(turn.user_text) or bool(turn.plan_payload and turn.plan_payload.question and turn.plan_payload.question.kind == 'edit' and (edit_answer(turn.plan_payload, turn.user_text) is not None or _short_reply(turn.user_text) in _NO)) or bool(('移しましょうか？' in turn.prev_assistant or 'Shall I move it to the evening?' in turn.prev_assistant) and _short_reply(turn.user_text) in _YES)
