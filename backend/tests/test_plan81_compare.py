import pytest

from app.usecases.proposals import comparison_answer, diff_proposals


def plans():
    a = {
        "slots": [
            {
                "no": 1,
                "slot": "afternoon",
                "kind": "activity",
                "activity_id": "a",
                "title": "元滝伏流水",
                "start": "13:00",
            }
        ],
        "departure": {"time": "09:00"},
    }
    b = {
        "slots": [
            {"no": 1, "slot": "afternoon", "kind": "activity", "activity_id": "b", "title": "丸池様", "start": "14:00"}
        ],
        "departure": {"time": "13:00"},
    }
    return [{"proposal_no": i + 1, "payload": p} for i, p in enumerate([a, b])]


def test_same_replacement_add_remove_and_times():
    a, b = [r["payload"] for r in plans()]
    assert diff_proposals(a, a) == []
    assert [r["key"] for r in diff_proposals(a, b)] == ["afternoon", "departure"]
    assert diff_proposals(a, {"slots": []})[0]["b"] == ""
    assert diff_proposals({"slots": []}, a)[0]["a"] == ""
    assert diff_proposals({}, {"return_leg": {"time": "17:00"}})[0]["key"] == "return"


def test_number_reference_and_evaluation():
    for question in [
        "案1と2の違いは？",
        "1案目と2案目を比べて",
        "最初の案と今の案の違いは？",
        "前の案と比べて",
        "案1のほうがいい？",
    ]:
        answer = comparison_answer(question, plans(), 2)
        assert "元滝伏流水 → 丸池様" in answer
        assert "09:00 → 13:00" in answer
    assert "お好みで" in comparison_answer("どっちの案がいい？", plans(), 2)
    assert comparison_answer("どっちがいい？", plans(), 2) is None  # 案への言及が無ければ触らない
    assert comparison_answer("丸池様と元滝の違いは？", plans(), 2) is None
    assert comparison_answer("案1に戻して", plans(), 2) is None
    assert comparison_answer("天気は？", plans(), 2) is None
    assert comparison_answer("案9との違いは？", plans(), 2) == "案は1つだけです。"
    assert comparison_answer("案の違いは？", plans()[:1], 1).startswith("比べられる案はまだ 1 つです")
    assert "Afternoon" in comparison_answer("Compare proposal 1 and 2", plans(), 2, "en")


def test_lunch_and_shared_identity():
    lunch = {"slot": "lunch", "kind": "lunch", "title": "道の駅", "lunch": {"spot_id": "spot"}}
    assert diff_proposals({"slots": [lunch]}, {"slots": []}) == [{"key": "lunch", "a": "道の駅", "b": ""}]


@pytest.mark.asyncio
async def test_chat_answers_without_llm_or_new_snapshot():
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.schemas.plan import PlanPayload
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.tools import PlanTurn

    shown = PlanPayload(status="ok", plan_state={}, comparison_proposals=plans(), proposal_no=2)
    events = [
        event
        async for event in stream_chat_turn(
            [HumanMessage(content="案1と2の違いは？")], plan_turn=PlanTurn(plan_payload=shown), settings=Settings()
        )
    ]
    assert [e["event"] for e in events] == ["token", "done"]
    assert "元滝伏流水 → 丸池様" in events[0]["data"]["text"]
    assert events[-1]["data"]["tool_calls"] == 0
