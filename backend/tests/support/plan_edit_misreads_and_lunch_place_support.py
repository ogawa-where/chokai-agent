"""test_plan_edit_misreads_and_lunch_place.py と、それを読む試験が共有する部品。"""

from app.core.settings import Settings
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import route_turn
from tests.support.plan_edit_support import shown_plan, turn_for


async def route(text, lang="ja", shown=None, weather=None, **ctx_args):
    """コードだけの経路（LLM を呼ぶ前の段）を通す。答えた段のイベントを返す。LLM のグラフに進むなら None。"""
    if shown is None:
        shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    ctx = TurnContext(
        messages=[{"role": "user", "content": text}], settings=Settings(intent_llm_enabled=False), turn=turn, **ctx_args
    )
    events = [e async for e in route_turn(ctx)]
    return events if ctx.answered else None, turn


def reply_of(events):
    return "".join(
        e["data"].text if hasattr(e["data"], "text") else e["data"].get("text", "")
        for e in events
        if e["event"] == "token"
    )


def plan_of(events):
    return next((e["data"] for e in events if e["event"] == "plan"), None)
