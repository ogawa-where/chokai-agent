"""closed origins, pending changes and self-description."""

import asyncio
from datetime import date

import pytest
from langchain_core.messages import HumanMessage

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanAction
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.planning.core.origin import winter_closed_origin
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import NOW, fair, state

D = get_planning_data()


def pending(day=date(2026, 11, 8), lang="ja"):
    st = state(day, has_car=True, end_time=17 * 60)
    st.intake = True
    st.asked = ["voi", "values", "party", "effort", "start_time", "stay"]
    st.prompted_time = True
    return plan(st, NOW, fair(day), data=D, lang=lang)


@pytest.mark.parametrize("day", [date(2026, 11, 8), date(2027, 7, 10)])
@pytest.mark.parametrize("path", ["initial", "unavailable", "closed", "unknown"])
def test_origin_options_use_travel_date(day, path):
    shown = pending(day)
    assert shown.question.key == "origin"
    if path != "initial":
        chip = {"unavailable": "origin:here", "closed": "origin:ORG-0013", "unknown": "origin:unknown-place"}[path]
        shown = plan(shown.plan_state, NOW, fair(day), data=D, action=PlanAction(kind="chip", chip_id=chip))
    if day.month == 7 and path == "closed":
        return  # 夏にはこの出発地を選べる。
    assert shown.question.key == "origin"
    ids = [o.action.chip_id for o in shown.question.options]
    assert ("origin:ORG-0013" in ids) == (day.month == 7)
    ctx = PlanContext.build(D, shown.plan_state, NOW, fair(day))
    by_id = {o.id: o for o in D.origins}
    assert all(not winter_closed_origin(by_id[c[7:]], ctx, D) for c in ids if c[7:] in by_id)


@pytest.mark.parametrize("lang,text", [("ja", "もっと早く帰りたい"), ("en", "can we finish earlier")])
def test_earlier_return_while_waiting_for_origin(lang, text):
    from app.usecases.planning.run.run_plan_day import answer_pending_intake

    shown = pending(lang=lang)
    assert shown.question.key == "origin"
    turn = PlanTurn(
        plan_payload=shown,
        user_text=text,
        now=NOW,
        weather=fair(shown.plan_state.conditions.visit_date.value),
        lang=lang,
    )
    result = asyncio.run(answer_pending_intake(turn, Settings(question_writer=False)))
    assert result.plan_state.conditions.end_time.value == 16 * 60
    assert result.question.key == "origin"
    assert ("16時までに" if lang == "ja" else "16:00") in result.question.text
    assert "迷ったら" not in result.question.text
    assert "If you're unsure" not in result.question.text


@pytest.mark.parametrize("text", ["ChatGPTとどう違うの？", "How are you different from ChatGPT?"])
def test_self_description_without_model(text):
    async def collect():
        return [e async for e in stream_chat_turn([HumanMessage(content=text)], settings=Settings())]

    events = asyncio.run(collect())
    reply = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert ("気象庁" in reply and "好み" in reply) or ("Meteorological" in reply and "preferences" in reply)
    assert not any(e["event"] in ("tool_start", "error") for e in events)


def test_earlier_return_through_chat_repeats_origin():
    shown = pending()
    text = "もっと早く帰りたい"
    turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(date(2026, 11, 8)), lang="ja")

    async def collect():
        return [
            e
            async for e in stream_chat_turn(
                [HumanMessage(content=text)], plan_turn=turn, settings=Settings(question_writer=False)
            )
        ]

    events = asyncio.run(collect())
    reply = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert "16時までに" in reply and "出発" in reply and "迷ったら" not in reply
    assert turn.payloads[-1].plan_state.conditions.end_time.value == 960
    assert not any(e["event"] in ("tool_start", "error") for e in events)
