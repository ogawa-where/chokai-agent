"""表示中のプランに文で編集を頼む試験の共通の材料（プランを組み、文を読んで直し、経路を通す）。"""

from app.core.settings import Settings
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import route_turn
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_plan_edit
from tests.support.edit_engine_inputs import DAY, NOW
from tests.support.planning_fakes import fair, state


def shown_plan(lang, include=None, day=DAY, start=540):
    weather = fair(day, now=NOW)
    st = state(day, party_size=2, start_time=start, has_car=True)
    st.day.include = include or {"ACT-1001": "afternoon"}
    return plan(st, NOW, weather, lang=lang), weather


def turn_for(shown, weather, text, lang):
    return PlanTurn(plan_payload=shown.model_copy(deep=True), user_text=text, lang=lang, now=NOW, weather=weather)


def run(text, lang, shown=None, weather=None):
    if shown is None:
        shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    ops = ops_from_text(text, turn)
    result = run_plan_edit(ops, turn)
    return ops, result, turn


def acts(p):
    return [s.activity_id for s in p.slots if s.activity_id]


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
