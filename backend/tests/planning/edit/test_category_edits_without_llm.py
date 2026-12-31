from unittest.mock import Mock

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.dialogue.question_intent import question_not_plan
from app.usecases.geo.travel_estimate import known_route_answer
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.plan_edit import run_plan_edit
from tests.planning.edit.test_edit_ops import turn


@pytest.mark.parametrize("text", ["日帰り温泉はどこがいい？", "滝はどれがいい？", "湿原はどこ？", "食事は何がいい？"])
def test_category_boundary(text):
    assert question_not_plan(text)


@pytest.mark.parametrize("text", ["全部屋内にできる？", "雨でも楽しめる条件にして", "屋外を減らして"])
@pytest.mark.asyncio
async def test_rain_edit_no_llm(monkeypatch, text):
    monkeypatch.setattr(
        "app.usecases.chat_turn.llm_factory.build_llm",
        Mock(side_effect=AssertionError("LLM must not invent itinerary")),
    )
    t = turn(text=text)
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}], plan_turn=t, settings=Settings(osrm_enabled=False)
        )
    ]
    assert "plan" in [e["event"] for e in events]
    assert t.payloads[-1].plan_state.weather_mode == "rain"


@pytest.mark.asyncio
async def test_concern_and_onsen_no_llm(monkeypatch):
    monkeypatch.setattr(
        "app.usecases.chat_turn.llm_factory.build_llm", Mock(side_effect=AssertionError("LLM forbidden"))
    )
    for text in ["これ雨だったら困るなあ", "日帰り温泉はどこがいい？"]:
        t = turn(text=text)
        events = [
            e
            async for e in stream_chat_turn(
                [{"role": "user", "content": text}], plan_turn=t, settings=Settings(osrm_enabled=False)
            )
        ]
        assert [e["event"] for e in events] == ["token", "done"]
        if "温泉" in text:
            assert sum(line.startswith("・") for line in events[0]["data"]["text"].splitlines()) == 2
            assert "あぽん西浜" in events[0]["data"]["text"]


def test_middle_and_light():
    t = turn(text="真ん中のを変えて")
    ids = [s.activity_id for s in t.plan_payload.slots if s.activity_id]
    assert len(ids) == 3
    assert ops_from_text(t.user_text, t)[0].target == ids[1]
    t.user_text = "お昼は軽めでいい"
    ops = ops_from_text(t.user_text, t)
    assert ops[0].kind == "light"
    result = run_plan_edit(ops, t)
    assert "軽食の候補は資料にありませんでした" in result.change_note


def test_route():
    answer = known_route_answer("道の駅鳥海から丸池様まで車で何分くらい？", get_planning_data())
    assert answer and "約" in answer


@pytest.mark.parametrize("text", ["お昼は軽めでいい", "お昼はさっと済ませたい", "軽食でいい"])
@pytest.mark.asyncio
async def test_light_stream_no_llm(monkeypatch, text):
    monkeypatch.setattr(
        "app.usecases.chat_turn.llm_factory.build_llm", Mock(side_effect=AssertionError("LLM forbidden"))
    )
    t = turn(text=text)
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}], plan_turn=t, settings=Settings(osrm_enabled=False)
        )
    ]
    assert [e["event"] for e in events] == ["plan", "token", "done"]
    assert "軽食の候補は資料にありませんでした" in events[1]["data"]["text"]
