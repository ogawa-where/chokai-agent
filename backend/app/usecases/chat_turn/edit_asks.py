"""LLM を呼ばずに、プランを変えない確認・聞き返しだけを返す段（質問の形の「外す」の確認）。
LLM の自由文に任せると、変えていないのに「外しますね」と答えることがあった。"""
from __future__ import annotations

from collections.abc import AsyncIterator

from app.catalog.activity_store import get_planning_data
from app.schemas.chat import TokenEvent
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.events import done_event, sse_event
from app.usecases.edit_request import edit_requested
from app.usecases.planning.read import edit_request as edit_read
from app.usecases.planning.run import edit_asks
from app.usecases.question_writer import plan_event_data


async def confirm_removal(ctx: TurnContext) -> AsyncIterator[dict]:
    """「温泉はいらないかな？」のような質問の形の「外す」に、「◯◯を外しますか？」と確認する。"""
    turn = ctx.turn
    if edit_requested(turn) and edit_read.ops_from_text(turn.user_text, turn):  # 文から操作が読めて実行される直しは、確認せず直す
        return
    payload = edit_asks.removal_confirmation(turn, get_planning_data(ctx.settings))
    if payload is not None:
        yield {'event': 'plan', 'data': plan_event_data(payload)}
        yield sse_event('token', TokenEvent(text=payload.change_note))
        yield done_event()


async def apply_lunch_place(ctx: TurnContext) -> AsyncIterator[dict]:
    """「お昼は道の駅でとりたいな」を、お昼の場所の指定として直す（地元の味の好みにしない）。"""
    turn = ctx.turn
    payload = edit_asks.lunch_place_reply(turn, get_planning_data(ctx.settings), ctx.settings)
    if payload is not None:
        yield {'event': 'plan', 'data': plan_event_data(payload)}
        yield sse_event('token', TokenEvent(text=payload.change_note))
        yield done_event()
