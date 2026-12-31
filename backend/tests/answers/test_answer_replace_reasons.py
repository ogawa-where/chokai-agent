"""answer_replace の理由は schema の AnswerReplaceReason の値だけ（本文が確認の案内だけのときも SSE が落ちない）"""

from __future__ import annotations

from typing import get_args

import pytest
from langchain_core.messages import HumanMessage

from app.core.settings import Settings
from app.schemas.chat import AnswerReplaceReason
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.chat_turn.sse_events import NO_GROUNDED_ANSWER
from app.usecases.planning.core.turn_args import PlanTurn
from tests.support.chat_fakes import ScriptedChatModel, only


@pytest.mark.asyncio
async def test_answer_of_only_a_confirmation_note_is_replaced_without_breaking_the_stream():
    model = ScriptedChatModel(script=[{"content": "詳しくは窓口でご確認ください。"}])
    events = [
        e
        async for e in stream_chat_turn(
            [HumanMessage(content="こんにちは")],
            llm=model,
            plan_turn=PlanTurn(lang="ja"),
            settings=Settings(answer_check_enabled=True),
        )
    ]
    assert events[-1]["event"] == "done"
    (replaced,) = only(events, "answer_replace")
    assert replaced["text"] == NO_GROUNDED_ANSWER
    assert set(replaced["reasons"]) <= set(get_args(AnswerReplaceReason))
