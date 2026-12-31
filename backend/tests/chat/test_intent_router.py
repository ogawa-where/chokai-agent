import asyncio
import json
from datetime import UTC
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.settings import Settings
from app.usecases.dialogue.intent_router import Intent, build_intent_llm, classify_intent, resolve_intent
from app.usecases.planning.read.edit_parse import explicit_operation, is_edit_request
from tests.support.chat_fakes import ScriptedChatModel

INCIDENT = "※ 冬期閉鎖のため、鉾立・大平（5合目）方面の体験は入れていませんについて詳しく教えて"


@pytest.mark.parametrize(
    "text",
    [
        INCIDENT,
        "温泉は入れていません",
        "温泉は入れていない",
        "温泉は入れない",
        "温泉は入らない",
        "温泉は組み込まれていない",
        "温泉を外してについて詳しく教えて",
        "「温泉に入れて」ってどういうこと？",
        "追加とは？",
    ],
)
def test_no_operation(text):
    assert not is_edit_request(text)
    assert not explicit_operation(text)
    from app.usecases.dialogue.edit_requested import edit_requested
    from app.usecases.planning.core.turn_args import PlanTurn

    assert not edit_requested(PlanTurn(user_text=text))


@pytest.mark.parametrize("state", ["shown_plan", "intake", "empty"])
@pytest.mark.parametrize("name", ["question", "edit", "new_plan", "answer", "feedback", "chat"])
@pytest.mark.asyncio
async def test_classifier(state, name):
    model = ScriptedChatModel(script=[{"content": json.dumps(dict(intent=name, confidence=0.9))}])
    assert await classify_intent(INCIDENT, {"state": state}, llm=model) == Intent(intent=name, confidence=0.9)
    assert INCIDENT in model.seen_messages[0][-1].content
    assert "組み込まれていない" in model.seen_messages[0][0].content


@pytest.mark.parametrize(
    "content",
    [
        "oops",
        "[]",
        "{}",
        '{"intent":"bogus","confidence":1}',
        '{"intent":"edit","confidence":2}',
        '{"intent":"edit","confidence":true}',
        '{"intent":"edit","confidence":"0.9"}',
        '{"intent":"edit","confidence":NaN}',
    ],
)
@pytest.mark.asyncio
async def test_invalid(content):
    assert await classify_intent("x", {}, llm=ScriptedChatModel(script=[{"content": content}])) is None


@pytest.mark.asyncio
async def test_errors_and_timeout(monkeypatch):
    from app.usecases.dialogue import intent_router

    class Broken:
        async def ainvoke(self, messages):
            raise RuntimeError("offline")

    assert await classify_intent("x", {}, llm=Broken()) is None
    original = asyncio.wait_for

    async def fast_timeout(coro, timeout):
        assert timeout == 3
        return await original(coro, 0.001)

    class Slow:
        async def ainvoke(self, messages):
            await asyncio.sleep(10)

    monkeypatch.setattr(intent_router.asyncio, "wait_for", fast_timeout)
    assert await classify_intent("x", {}, llm=Slow()) is None


@pytest.mark.parametrize(
    "rule,llm,confidence,selected",
    [
        ("edit", "question", 0.7, "question"),
        ("new_plan", "question", 0.99, "question"),
        ("edit", "question", 0.69, "edit"),
        ("question", "edit", 0.99, "question"),
        ("answer", "question", 0.99, "answer"),
        ("edit", "feedback", 0.99, "edit"),
    ],
)
def test_resolution(rule, llm, confidence, selected):
    chosen, log = resolve_intent(rule, Intent(intent=llm, confidence=confidence))
    assert chosen == selected
    assert log["rule"] == rule and log["llm"] == llm and log["selected"] == selected
    assert log["adopted"] == ("llm" if chosen != rule else "rule")
    assert resolve_intent(rule, None) == (rule, None)


def test_client_config(monkeypatch):
    from app.usecases.backends import llm_pool

    captured = {}

    def build(settings, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace()

    monkeypatch.setattr(llm_pool, "build_chat_model", build)
    build_intent_llm(Settings())
    assert captured["timeout"] == 3 and captured["max_retries"] == 0
    assert captured["temperature"] == 0 and captured["max_tokens"] == 64
    assert captured["model_kwargs"]["response_format"]["type"] == "json_schema"


def test_client_builds_without_user_warning():
    """response_format を直接渡すと langchain が毎ターン UserWarning を出す。model_kwargs で渡す。"""
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        model = build_intent_llm(Settings())
    assert model.model_kwargs["response_format"]["type"] == "json_schema"


@pytest.mark.asyncio
@pytest.mark.parametrize("text", [INCIDENT, "温泉を入れてとは？", "温泉を入れて"])
async def test_question_route(text, monkeypatch):
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.dialogue import intent_router
    from tests.support.edit_engine_inputs import turn_in_text_language as turn

    t = turn(text=text)
    before = t.plan_payload.model_dump()

    async def classify(*args, **kwargs):
        return Intent(intent="question", confidence=0.99)

    monkeypatch.setattr(intent_router, "classify_intent", classify)
    model = ScriptedChatModel(script=[{"content": "資料を確認します。"}])
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}],
            plan_turn=t,
            llm=model,
            settings=Settings(intent_llm_enabled=True, force_first_tool_call=False),
        )
    ]
    assert not any(e["event"] == "plan" for e in events)
    assert t.plan_payload.model_dump() == before
    assert not t.payloads and t.ask_only
    for tools in model.seen_tools:
        assert not any(tool["function"]["name"] in ("plan_day", "edit_plan") for tool in tools or [])
    if text == "温泉を入れて":
        assert any(e["event"] == "intent_disagreement" for e in events)


def test_eval_cases():
    path = Path(__file__).resolve().parents[3] / "eval/live_qa/questions.jsonl"
    cases = [r for line in path.read_text().splitlines() if (r := json.loads(line))["id"].startswith("intent-")]
    assert len(cases) == 8
    assert all(len(r["turns"]) == 2 for r in cases)
    assert any(INCIDENT in r["turns"] for r in cases)


@pytest.mark.asyncio
async def test_disagreement_persisted(monkeypatch):
    from datetime import datetime, timezone

    from app.crud.repos_memory import MemoryRepos
    from app.routers import chat
    from app.usecases.accounts import accounts
    from app.usecases.records import conversations, turn_prep

    detail = dict(rule="edit", llm="question", confidence=0.9, selected="question", adopted="llm")

    async def stream(*args, **kwargs):
        yield {"event": "intent_disagreement", "data": detail}
        yield {"event": "token", "data": {"text": "説明です。"}}
        yield {"event": "done", "data": dict(finish_reason="stop", citations=[], tool_calls=0, context_chars_used=0)}

    monkeypatch.setattr(chat, "stream_chat_turn", stream)
    repos = MemoryRepos()
    now = datetime.now(UTC)
    user, _ = await accounts.register(repos, "Researcher", "ja", now)
    prep = await turn_prep.prepare_turn(repos, user, None, "説明して", now)
    chunks = [c async for c in chat._sse_stream(repos, prep, Settings())]
    assert all("intent_disagreement" not in c for c in chunks)
    logs = await repos.list_events(user.id)
    assert [e.data for e in logs if e.kind == "intent_disagreement"] == [detail]


@pytest.mark.asyncio
async def test_disabled_never_calls_classifier(monkeypatch):
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.dialogue import intent_router
    from tests.support.edit_engine_inputs import turn_in_text_language as turn

    async def forbidden(*args, **kwargs):
        pytest.fail("disabled classifier called")

    monkeypatch.setattr(intent_router, "classify_intent", forbidden)
    model = ScriptedChatModel(script=[{"content": "資料を確認します。"}])
    t = turn(text=INCIDENT)
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": INCIDENT}],
            plan_turn=t,
            llm=model,
            settings=Settings(intent_llm_enabled=False, force_first_tool_call=False),
        )
    ]
    assert t.ask_only and not any(e["event"] == "plan" for e in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["shown_plan", "intake", "empty"])
async def test_new_plan_question_override_in_every_context(state, monkeypatch):
    from app.usecases.chat_turn import stream_chat_turn
    from app.usecases.dialogue import intent_router
    from tests.support.edit_engine_inputs import turn_in_text_language as turn

    t = turn(text="新しいプランを作って")
    if state == "intake":
        t.plan_payload = t.plan_payload.model_copy(update={"status": "need_date"})
    elif state == "empty":
        t.plan_payload = None

    async def classify(text, context, **kwargs):
        assert context["state"] == state
        return Intent(intent="question", confidence=0.8)

    monkeypatch.setattr(intent_router, "classify_intent", classify)
    model = ScriptedChatModel(script=[{"content": "資料を確認します。"}])
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": t.user_text}],
            plan_turn=t,
            llm=model,
            settings=Settings(intent_llm_enabled=True, force_first_tool_call=False),
        )
    ]
    assert t.ask_only and not t.payloads
    assert not any(e["event"] == "plan" for e in events)
    assert any(e["event"] == "intent_disagreement" and e["data"]["rule"] == "new_plan" for e in events)


def test_polite_request_and_mixed_negation():
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.read.edit_parse import EditContext, parse_edit

    data = get_planning_data()
    ctx = EditContext(shown_ids=["ACT-1001"], shown_titles={"ACT-1001": "あぽん西浜"})
    assert is_edit_request("丸池様を入れませんか")
    assert parse_edit("丸池様を入れませんか", ctx, data).target == "ACT-0214"
    assert parse_edit("温泉は入れていません。丸池様を入れて", ctx, data).target == "ACT-0214"
    for text in [
        INCIDENT,
        "温泉は入れていません",
        "温泉は入れていない",
        "温泉は入れない",
        "温泉は入らない",
        "温泉は組み込まれていない",
    ]:
        assert parse_edit(text, ctx, data) is None
