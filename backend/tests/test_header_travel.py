import json

import pytest

from app.usecases.geo.travel_estimate import travel_estimate_answer


@pytest.mark.parametrize("question", ["移動時間ってどうやって出してるの？", "移動時間は正確？", "渋滞は考慮してる？"])
def test_japanese(question):
    assert (
        travel_estimate_answer(question)
        == "移動時間は、道路地図（OpenStreetMap）の経路の距離から出した目安です。渋滞・工事・季節の通行止めは入っていないので、少し余裕を見てください。"
    )


@pytest.mark.parametrize(
    "question",
    [
        "How are travel times calculated?",
        "Are travel times accurate?",
        "Does traffic get taken into account?",
        "How do you calculate travel times?",
        "Do you consider traffic?",
    ],
)
def test_english(question):
    assert "OpenStreetMap" in travel_estimate_answer(question, "en")
    assert "seasonal road closures" in travel_estimate_answer(question, "en")


@pytest.mark.parametrize(
    "question",
    [
        "天気は？",
        "移動時間を短くして",
        "丸池様までの移動時間は？",
        "渋滞を避けてプランを変えて",
        "Shorten the travel time",
        "How long does it take to reach Maruike?",
    ],
)
def test_unrelated(question):
    assert travel_estimate_answer(question) is None


def test_question_summary():
    from app.schemas.plan import PlanPayload
    from app.usecases.planning.write.plan_summary import question_summary

    shown = PlanPayload(status="ok", plan_state={})
    for lang, question in [("ja", "移動時間は正確？"), ("en", "Are travel times accurate?")]:
        assert json.loads(question_summary(shown, lang=lang, user_text=question)) == {
            "status": "unchanged",
            "answer": travel_estimate_answer(question, lang),
        }


@pytest.mark.asyncio
@pytest.mark.parametrize("question", ["移動時間ってどうやって出してるの？", "Are travel times accurate?"])
async def test_chat_without_llm(question):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.schemas.plan import PlanPayload
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.tools import PlanTurn

    events = [
        event
        async for event in stream_chat_turn(
            [HumanMessage(content=question)],
            plan_turn=PlanTurn(
                plan_payload=PlanPayload(status="ok", plan_state={}), lang="en" if question.startswith("Are") else "ja"
            ),
            settings=Settings(),
        )
    ]
    assert [e["event"] for e in events] == ["token", "done"]
    assert "OpenStreetMap" in events[0]["data"]["text"]
    assert events[-1]["data"]["tool_calls"] == 0
    assert ("Travel times" if question.startswith("Are") else "移動時間は") in events[0]["data"]["text"]
