"""「この温泉は何時まで？」のように種類の語でプランの中の体験を指す質問。"""

import pytest

from app.core.settings import Settings
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.plan_reference import resolve_plan_kind
from tests.support.chat_fakes import ScriptedChatModel
from tests.support.plan_edit_support import shown_plan, turn_for

APON = "鳥海温泉保養センター あぽん西浜 日帰り入浴"


async def _stage(text, shown=None, weather=None):
    if shown is None:
        shown, weather = shown_plan("ja")
    turn = turn_for(shown, weather, text, "ja")
    ctx = TurnContext(messages=[{"role": "user", "content": text}], settings=Settings(), turn=turn)
    events = [e async for e in resolve_plan_kind(ctx)]
    return ctx, events


@pytest.mark.asyncio
async def test_this_hot_spring_becomes_the_one_in_the_plan():
    ctx, events = await _stage("この温泉は何時まで？")
    assert events == []
    assert ctx.turn.user_text == f"{APON}は何時まで？"
    assert ctx.messages[-1]["content"] == ctx.turn.user_text


@pytest.mark.asyncio
async def test_two_hot_springs_ask_which():
    shown, weather = shown_plan("ja")
    extra = next(s for s in shown.slots if s.activity_id == "ACT-1001").model_copy(
        update={"activity_id": "ACT-1002", "title": "眺海の湯"}
    )
    shown.slots.append(extra)
    ctx, events = await _stage("その温泉は何時まで？", shown, weather)
    assert [e["event"] for e in events] == ["token", "done"]
    assert "どれ" in events[0]["data"]["text"] and "眺海の湯" in events[0]["data"]["text"]
    assert ctx.turn.user_text == "その温泉は何時まで？"


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["この滝は何時まで？", "この温泉を外して", "温泉は何時まで？", "この温泉、入れて"])
async def test_other_sentences_are_left_alone(text):
    ctx, events = await _stage(text)
    assert events == [] and ctx.turn.user_text == text


@pytest.mark.asyncio
async def test_without_a_plan_nothing_changes():
    from app.usecases.planning.core.turn_args import PlanTurn

    turn = PlanTurn(user_text="この温泉は何時まで？", lang="ja")
    ctx = TurnContext(messages=[], settings=Settings(), turn=turn)
    assert [e async for e in resolve_plan_kind(ctx)] == [] and turn.user_text == "この温泉は何時まで？"


@pytest.mark.asyncio
async def test_the_question_is_not_answered_with_the_catalog_list():
    shown, weather = shown_plan("ja")
    turn = turn_for(shown, weather, "この温泉は何時まで？", "ja")
    llm = ScriptedChatModel(script=[{"content": "あぽん西浜の営業時間は資料では確認できません。"}])
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": "この温泉は何時まで？"}],
            llm=llm,
            plan_turn=turn,
            plan_payload=turn.plan_payload,
        )
    ]
    text = "".join(e["data"].get("text", "") for e in events if e["event"] == "token")
    assert "資料にある候補" not in text and "眺海の湯" not in text
    assert not any(e["event"] == "plan" for e in events)
