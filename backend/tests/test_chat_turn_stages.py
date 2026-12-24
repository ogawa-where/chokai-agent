"""chat_turn パッケージの段（finalize・agent_run・entry）を単体で固定するテスト。

stream_chat_turn 全体では通りにくい分岐（質問のターンの補足・変更なしの返事・前置きの破棄・
段の打ち切り）を、段の関数を直接呼んで確かめる。LLM とネットワークは使わない。
"""
from __future__ import annotations

import pytest

from app.core.settings import Settings
from app.usecases.chat_turn import agent_run, finalize
from app.usecases.chat_turn.answer_stream import AnswerStreamer
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import run_stages
from app.usecases.planning.core.turn_args import PlanTurn


def make_run(turn: PlanTurn | None = None, *, plan_mode: bool = False, held: dict | None = None,
             held_order: list | None = None, **fields) -> agent_run.AgentRun:
    ctx = TurnContext(messages=[], settings=Settings(), turn=turn or PlanTurn())
    inputs = agent_run.RunInputs(graph=None, lang="ja", lang_block=None, plan_block=None, sun_text=None, hint=None)
    run = agent_run.AgentRun(ctx=ctx, inputs=inputs, streamer=AnswerStreamer(48))
    run.hold.plan_mode = plan_mode
    run.hold.held = held or {}
    run.hold.held_order = held_order or []
    for key, value in fields.items():
        setattr(run, key, value)
    return run


async def collect(gen) -> list[dict]:
    return [event async for event in gen]


@pytest.mark.asyncio
async def test_question_hints_are_streamed_when_the_answer_is_not_replaced():
    turn = PlanTurn(question=True, hints=["補足A", "補足B"])
    run = make_run(turn, answer=["本文"])
    body, events = await finalize.append_question_hints(run, finalize.FinalBody())
    assert [e["event"] for e in events] == ["token"]
    assert events[0]["data"]["text"] == "\n\n補足A\n\n補足B"
    assert run.answer == ["本文", "\n\n補足A\n\n補足B"]
    assert body.exclude_from == len("本文")
    assert body.replacement is None


@pytest.mark.asyncio
async def test_question_hints_are_appended_to_the_replacement_text():
    turn = PlanTurn(question=True, hints=["補足"])
    run = make_run(turn, answer=["元の本文"])
    body, events = await finalize.append_question_hints(
        run, finalize.FinalBody().replaced_by("直した本文", ["assertion"]))
    assert events == []
    assert body.replacement == finalize.Replacement("直した本文\n\n補足", ("assertion",))
    assert body.exclude_from == len("直した本文")


@pytest.mark.asyncio
async def test_failed_plan_day_with_a_change_claim_is_replaced_by_unchanged_notice():
    from app.schemas.plan import PlanPayload, PlanState

    shown = PlanPayload(status="ok", plan_state=PlanState())
    turn = PlanTurn(plan_payload=shown)
    run = make_run(turn, plan_mode=True, held={"r1": ["並べ直しました。"]}, held_order=["r1"])
    events = await collect(finalize.settle_plan_turn(run))
    assert [e["data"]["text"] for e in events] == ["プランは変えていません。"]
    assert run.answer == ["プランは変えていません。"]


def test_model_end_drops_the_preamble_of_a_tool_calling_generation_in_plan_mode():
    from langchain_core.messages import AIMessage

    run = make_run(plan_mode=True, held={"r1": ["前置き"]}, held_order=["r1"])
    out = AIMessage(content="", tool_calls=[{"name": "search_knowledge", "args": {}, "id": "c1"}])
    assert agent_run.on_model_end(run, "r1", {"data": {"output": out}}) == []
    assert "r1" not in run.hold.held


def test_plan_tool_end_for_a_question_turn_emits_the_edit_log_and_leaves_plan_mode():
    from app.schemas.plan import PlanPayload, PlanState

    shown = PlanPayload(status="ok", plan_state=PlanState())
    shown.__pydantic_private__ = {"_edit_tool_log": {"request": {"a": 1}, "result": {"b": 2}}}
    turn = PlanTurn(plan_payload=shown, question=True, user_text="駐車場は？")
    run = make_run(turn, plan_mode=True, held={"r1": ["x"]}, held_order=["r1"], tool_calls_seen=1)
    events = agent_run.on_tool_end(run, "t1", {"name": "plan_day", "data": {"output": None}})
    assert [e["event"] for e in events] == ["edit_requested", "edit_result", "tool_end"]
    assert run.hold.plan_mode is False and run.hold.held == {} and run.hold.held_order == []
    assert run.finished is False


def test_plan_tool_end_for_a_delegated_unchanged_edit_finishes_the_turn():
    from app.schemas.plan import PlanPayload, PlanState

    shown = PlanPayload(status="ok", plan_state=PlanState())
    turn = PlanTurn(plan_payload=shown, question=True, user_text="お昼を変えて")
    run = make_run(turn, plan_mode=True, tool_calls_seen=1)
    events = agent_run.on_tool_end(run, "t1", {"name": "edit_plan", "data": {"output": None}})
    assert [e["event"] for e in events] == ["tool_end", "token", "done"]
    assert events[1]["data"]["text"] == "プランは変えていません。"
    assert events[0]["data"]["tool"] == "edit_plan"
    assert run.finished is True


@pytest.mark.asyncio
async def test_run_stages_stops_at_the_first_stage_that_answers():
    ctx = TurnContext(messages=[], settings=Settings(), turn=PlanTurn())
    seen = []

    async def silent(c):
        seen.append("silent")
        return
        yield

    async def answers(c):
        seen.append("answers")
        yield {"event": "token", "data": {"text": "a"}}
        yield {"event": "done", "data": {}}

    async def never(c):
        seen.append("never")
        yield {"event": "token", "data": {"text": "b"}}

    events = await collect(run_stages(ctx, [silent, answers, never]))
    assert [e["event"] for e in events] == ["token", "done"]
    assert seen == ["silent", "answers"] and ctx.answered is True
