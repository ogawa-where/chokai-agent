"""test_pending_question_routing.py と、それを読む試験が共有する部品。"""

from app.schemas.plan import PlanPayload, PlanState, Question


def card(key, options=()):
    status = {"visit_date": "need_date", "start_time": "need_time", "experience": "need_experience"}.get(
        key, "need_question"
    )
    return PlanPayload(
        status=status, plan_state=PlanState(), question=Question(key=key, text="question", options=list(options))
    )


def lang(text):
    return "en" if text.isascii() else "ja"


async def _graph_tools(text, shown):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.usecases.chat_turn.agent_graph import build_graph
    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.tools import TOOLS
    from tests.support.chat_fakes import ScriptedChatModel

    model = ScriptedChatModel(script=[{"content": "A response."}])
    turn = PlanTurn(plan_payload=shown, user_text=text, lang=lang(text))
    graph = build_graph(
        model, settings=Settings(), tools=[t for t in TOOLS if t.name in ("scope_note", "search_knowledge", "plan_day")]
    )
    await graph.ainvoke({"messages": [HumanMessage(content=text)]}, {"configurable": {"plan_turn": turn}})
    return model, turn
