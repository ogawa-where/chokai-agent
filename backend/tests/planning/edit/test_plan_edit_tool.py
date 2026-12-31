"""表示中の行程の編集を、ネットワークなしで検証する。"""

import json
from types import SimpleNamespace

import pytest

from app.core.settings import Settings
from app.schemas.plan import PlanPayload, PlanState
from app.usecases import plan_edit_tool as edits
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.chat_turn.agent_graph import build_graph
from app.usecases.chat_turn.graph_state import initial_state
from app.usecases.dialogue.edit_requested import edit_requested
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.tools import TOOLS, ToolContext, use_tool_context
from tests.support.chat_fakes import ScriptedChatModel
from tests.support.planning_fakes import NOW, fair


def shown(text="行く場所をちょっと減らして"):
    return PlanTurn(
        plan_payload=PlanPayload(status="ok", plan_state=PlanState()), user_text=text, now=NOW, weather=fair(NOW.date())
    )


@pytest.mark.parametrize(
    "text,want",
    [
        ("行く場所をちょっと減らして", True),
        ("もっといっぱい行きたい", True),
        ("もっと遅くに出発したい。11時とか", True),
        ("やっぱり10時から", True),
        ("昼食の場所も考えて", True),
        ("Make it more relaxed", True),
        ("Swap the horse riding for something by the sea", True),
        ("眺海の湯の料金は？", False),
        ("眺海の湯は何時に入れますか？", False),
        ("Can I leave my bags at the hot spring?", False),
    ],
)
def test_edit_cues(text, want):
    assert edit_requested(shown(text)) is want


def test_schema_matches_engine():
    engine = pytest.importorskip("app.usecases.planning.run.plan_edit")
    item = edits.EditPlanArgs.model_fields["ops"].annotation.__args__[0]
    assert item is engine.PlanEditOp
    assert item.model_json_schema() == engine.PlanEditOp.model_json_schema()
    schema = edits.edit_plan.args_schema.model_json_schema()["properties"]["ops"]
    assert schema["minItems"] == 1 and schema["maxItems"] == 4


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [None, "need_time", "no_plan", "ok"])
async def test_tools_per_turn(status):
    model = ScriptedChatModel(script=[{"content": "こんにちは。"}])
    graph = build_graph(model, settings=Settings(force_first_tool_call=False))
    turn = shown("こんにちは")
    turn.plan_payload = PlanPayload(status=status, plan_state=PlanState()) if status else None
    await graph.ainvoke(
        initial_state([{"role": "user", "content": "こんにちは"}]), {"configurable": {"plan_turn": turn}}
    )
    names = [s["function"]["name"] for s in model.seen_tools[-1]]
    assert ("edit_plan" in names) is (status == "ok")
    # プランが無いとき・質問待ちのときのあいさつには plan_day を渡さない（相談の語も答えも無い）
    assert ("plan_day" in names) is (status in ("ok", "no_plan"))
    assert "get_forecast" in names
    assert len(names) == (6 if status == "ok" else 5 if status == "no_plan" else 4)


@pytest.mark.asyncio
@pytest.mark.parametrize("ops", [[{"op": "fewer"}], [{"op": "broken"}], []])
async def test_tool_result_and_stream(monkeypatch, ops):
    turn = shown()
    payload = turn.plan_payload.model_copy(deep=True)
    payload.change_note = "午後の行き先を一つ減らしました。"
    payload.edit_result = dict(
        status="applied", applied=["fewer"], not_applied=[], reply=payload.change_note, changed=True
    )
    calls = []

    def run(ops, current, settings, *, user_text):
        calls.append((ops, current, user_text))
        from app.usecases.planning.core.turn_args import EditOutcome

        current.edit = EditOutcome("applied", payload, payload.change_note, "ops", [])
        return payload

    def block(*args, **kwargs):
        return "## 表示中のプラン\n1 10:00–11:00 眺海の湯"

    fake = SimpleNamespace(
        PlanEditOp=edits.PlanEditOp, run_plan_edit=run, plan_context_block=block, ops_from_text=lambda *a: []
    )
    monkeypatch.setattr(edits, "engine", lambda: fake)
    model = ScriptedChatModel(
        script=[
            {
                "preamble": "私が書いた行程です。",
                "tool_calls": [{"name": "edit_plan", "args": {"ops": ops}, "id": "edit1"}],
            },
            {"content": "捨てる説明です。"},
        ]
    )
    events = [
        e
        async for e in stream_chat_turn(
            messages=[{"role": "user", "content": turn.user_text}], plan_turn=turn, llm=model, settings=Settings()
        )
    ]
    assert not any(e["event"] == "error" for e in events), events
    assert calls
    assert len(model.seen_messages) == 1
    if ops and ops[0].get("op") == "fewer":
        assert calls[0][0][0].op == "fewer"
    else:
        assert calls[0][0] == []
    assert next(e["data"] for e in events if e["event"] == "plan")["change_note"] == payload.change_note
    text = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert payload.change_note in text
    assert "私が書いた" not in text and "捨てる説明" not in text
    assert next(e["data"] for e in events if e["event"] == "tool_end")["tool"] == "edit_plan"
    assert next(e["data"] for e in events if e["event"] == "edit_requested")["llm_ops"] == (
        ops if ops and ops[0].get("op") == "fewer" else []
    )
    assert next(e["data"] for e in events if e["event"] == "edit_result")["status"] == "applied"
    assert model.seen_tool_choice[0]["function"]["name"] == "edit_plan"
    assert "## 表示中のプラン" in model.seen_messages[0][0].content
    assert "## 現在のプラン" not in model.seen_messages[0][0].content
    assert turn.latest is payload
    assert payload.__pydantic_private__["_edit_tool_log"]["request"]["source"] == (
        "llm" if ops and ops[0].get("op") == "fewer" else "text"
    )


@pytest.mark.asyncio
async def test_invalid_ops_fall_back(monkeypatch):
    turn = shown()
    payload = turn.plan_payload
    payload.edit_result = dict(status="unchanged", applied=[], not_applied=[])
    received = []

    def run(ops, *args, **kwargs):
        received.append(ops)
        return payload

    monkeypatch.setattr(
        edits,
        "engine",
        lambda: SimpleNamespace(PlanEditOp=edits.PlanEditOp, run_plan_edit=run, ops_from_text=lambda *a: []),
    )
    with use_tool_context(ToolContext(plan_turn=turn)):
        result = json.loads(await edits.execute_edit([{"op": "broken"}]))
    assert received == [[]] and result["status"] == "unchanged"
    assert payload.__pydantic_private__["_edit_tool_log"]["request"]["source"] == "text"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,forced",
    [
        ("眺海の湯の料金は？", False),
        ("Tell me more about the hot spring", False),
        ("やっぱり10時から", True),
        ("17時には帰りたい", True),
        ("Could you cut the number of places a bit?", True),
        ("Getting back late is okay, so please add more destinations.", True),
        ("行く場所をちょっと減らしてください", True),
    ],
)
async def test_named_tool_choice(text, forced):
    turn = shown(text)
    model = ScriptedChatModel(script=[{"content": "確認します。"}])
    graph = build_graph(model, settings=Settings())
    await graph.ainvoke(initial_state([{"role": "user", "content": text}]), {"configurable": {"plan_turn": turn}})
    choice = model.seen_tool_choice[0]
    assert (isinstance(choice, dict) and choice["function"]["name"] == "edit_plan") is forced


@pytest.mark.asyncio
async def test_shown_block_acquires_missing_weather(monkeypatch):
    from app.usecases import plan_edit_tool
    from app.usecases.planning.run.engine import plan
    from tests.support.planning_fakes import state

    turn = PlanTurn(now=NOW, plan_payload=plan(state(NOW.date()), NOW, fair(NOW.date())))
    weather = fair(NOW.date())
    calls = []

    async def fetch(*, settings):
        calls.append(settings)
        return weather

    monkeypatch.setattr(plan_edit_tool, "fetch_weather_context", fetch)

    def block(payload, state, data, **kwargs):
        assert kwargs["weather"] is weather and kwargs["now"] == NOW
        return "## 表示中のプラン"

    monkeypatch.setattr(edits, "engine", lambda: SimpleNamespace(plan_context_block=block))
    settings = Settings()
    assert await edits.shown_plan_block(turn, settings) == "## 表示中のプラン"
    assert turn.weather is weather and calls == [settings]
    await edits.shown_plan_block(turn, settings)
    assert calls == [settings]


@pytest.mark.asyncio
async def test_shown_block_failure_logs_exception_and_uses_saved_block(monkeypatch, caplog):
    from app.usecases.planning.run.engine import plan
    from app.usecases.planning.run.run_plan_day import current_plan_block
    from tests.support.planning_fakes import state

    payload = plan(state(NOW.date()), NOW, fair(NOW.date()))
    turn = PlanTurn(now=NOW, weather=fair(NOW.date()), plan_payload=payload, user_text="こんにちは")

    def fail(*args, **kwargs):
        raise RuntimeError("context failed")

    monkeypatch.setattr(edits, "engine", lambda: SimpleNamespace(plan_context_block=fail))
    model = ScriptedChatModel(script=[{"content": "こんにちは。"}])
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": turn.user_text}],
            plan_turn=turn,
            llm=model,
            settings=Settings(force_first_tool_call=False),
        )
    ]
    assert not any(e["event"] == "error" for e in events)
    assert await current_plan_block(payload.plan_state, payload=payload) in model.seen_messages[0][0].content
    record = next(r for r in caplog.records if r.message == "今のプランの要約を作れなかった")
    assert record.levelname == "ERROR" and isinstance(record.exc_info[1], RuntimeError)
