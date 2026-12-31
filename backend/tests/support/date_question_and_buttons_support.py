"""test_date_question_and_buttons.py と、それを読む試験が共有する部品。"""

from app.core.settings import Settings
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import route_turn
from tests.support.shown_plan_support import turn_of


async def route_after(shown, weather, text, prev):
    turn = turn_of(shown, weather, text)
    turn.prev_assistant = prev
    ctx = TurnContext(
        messages=[{"role": "assistant", "content": prev}, {"role": "user", "content": text}],
        settings=Settings(intent_llm_enabled=False),
        turn=turn,
    )
    events = [e async for e in route_turn(ctx)]
    return (events if ctx.answered else None), turn
