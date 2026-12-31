"""境界値と純粋関数の回帰。外部サービスは使わない。"""

import asyncio
import dataclasses
import logging
from datetime import date

import pytest
from pydantic import ValidationError

from app.catalog.activity_store import get_planning_data
from app.catalog.contact_book import normalize_number, phone_digits, phone_mentions
from app.crud.repos_memory import MemoryRepos
from app.schemas.accounts import LoginRequest, RegisterRequest
from app.schemas.chat import ChatMessage, ChatRequest
from app.schemas.plan import Dismissed, Interest, PlanAction, PlanRequest
from app.schemas.route import RouteRequest
from app.schemas.saved_plans import SaveRequest
from app.usecases.answer_check import TurnSources, check_turn_answer
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.gates import time_check
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.core.verify import hours_fit
from app.usecases.planning.run.engine import plan
from app.usecases.records import conversations, turn_prep
from tests.support.clock import DAY
from tests.support.planning_fakes import NOW, fair, state


@pytest.mark.parametrize(
    "cls,kw",
    [
        (ChatRequest, {"message": "a\x00b"}),
        (RegisterRequest, {"display_name": "   "}),
        (RegisterRequest, {"display_name": "a\x00"}),
        (LoginRequest, {"login_id": "a\x00"}),
        *[
            (cls, {**kw, field: value})
            for cls, kw, field in [
                (ChatRequest, {"message": "a"}, "conversation_id"),
                (PlanRequest, {}, "conversation_id"),
                (RouteRequest, {"snapshot_id": 1}, "conversation_id"),
                (RouteRequest, {"conversation_id": 1}, "snapshot_id"),
                (SaveRequest, {"snapshot_id": 1}, "conversation_id"),
                (SaveRequest, {"conversation_id": 1}, "snapshot_id"),
            ]
            for value in [0, -1, 2**63]
        ],
        *[
            (PlanAction, {"kind": "recompute", field: "a" * 201})
            for field in ["chip_id", "activity_id", "key", "value"]
        ],
        *[(PlanAction, {"kind": "set_condition", "value": v}) for v in [float("inf"), float("-inf"), float("nan")]],
    ],
)
def test_invalid_request(cls, kw):
    with pytest.raises(ValidationError):
        cls(**kw)


def test_account_normalization():
    assert RegisterRequest(display_name="  花子  ").display_name == "花子"
    # ログインは呼び名。旧 ID の正規化は usecases.accounts.accounts.login が行う（schema は値を保つ）。
    assert LoginRequest(login_id=" abcd1234 ").name == " abcd1234 "
    assert LoginRequest(name="花子").name == "花子"
    assert len(ChatRequest(message="a" * 2000).message) == 2000
    # Length rejection belongs to the router (413), not schema validation (422).
    assert len(ChatRequest(message="a" * 2001).message) == 2001


def test_final_history_is_shortened():
    assert (
        turn_prep.trim_history([ChatMessage(role="user", content="古" * 20 + "新")], max_chars=10)[0].content
        == "古" * 9 + "新"
    )


@pytest.mark.asyncio
async def test_unanswered_history_keeps_latest():
    repos = MemoryRepos()
    user = await repos.create_user("ABCDEFGH", "花子", "ja")
    prep = await turn_prep.prepare_turn(repos, user, None, "古" * 2000, NOW)
    prep = await turn_prep.prepare_turn(repos, user, prep.conversation.id, "新" * 1500, NOW)
    assert len(prep.messages[-1].content) == 2000
    assert prep.messages[-1].content.endswith("新" * 1500)


def test_ungrounded_time_dropped():
    data = get_planning_data()
    out = apply_args(
        PlanDayArgs(start_text="14時", end_text="15時まで"), state(DAY), "明日は温泉に行きたい", NOW.date(), data
    )
    assert out.state.conditions.start_time.status != "confirmed"
    assert out.state.conditions.end_time.status != "confirmed"
    assert "start_text:14時" in out.dropped
    assert "end_text:15時まで" in out.dropped


def test_condition_logs_are_debug(caplog):
    with caplog.at_level(logging.INFO):
        apply_args(PlanDayArgs(), state(DAY), "車椅子の母と行きます", NOW.date(), get_planning_data())
    assert "wheelchair" not in caplog.text


@pytest.mark.parametrize("dismissed", [False, True])
def test_unusable_pin_is_dropped(dismissed):
    data = get_planning_data()
    st = state(DAY)
    st.pinned = {"morning": "ACT-0905"}
    if dismissed:
        st.dismissed = [Dismissed(id="ACT-0905", reason="visited")]
    else:
        st.interests[data.activities["ACT-0905"].primary_tag] = Interest(avoid=True)
    payload = plan(st, NOW, fair(DAY), data=data)
    assert not payload.plan_state.pinned
    assert any(s.activity_id for s in payload.slots)


def test_short_opening_window_rejected():
    data = get_planning_data()
    act = data.activities["ACT-0411"]
    act = dataclasses.replace(act, raw={**act.raw, "operating_hours": [{"open": "10:00", "close": "10:30"}]})
    day = date(2026, 10, 19)
    ctx = PlanContext.build(data, state(day, party_size=4), NOW, fair(day))
    assert time_check(act, ctx, 540, 720).block
    assert not hours_fit(act, day, 540, 720, 60)


@pytest.mark.parametrize("label", ["電話は", "TEL: ", "tel ", "☎ ", "TEL"])
@pytest.mark.parametrize("number", ["0184999999", "09012345678"])
def test_labelled_phone_checked(label, number):
    text = label + number + "です。"
    result = check_turn_answer(text, TurnSources(tool_texts=[], user_text=""), name_groups=())
    assert any(v.kind == "phone" for v in result.violations)
    assert phone_mentions(text)[0].number == normalize_number(number)


def test_phone_digits_canonical_and_ids_ignored():
    result = check_turn_answer(
        "電話は0184999999です。", TurnSources(tool_texts=["電話0184-99-9999"], user_text=""), name_groups=()
    )
    assert not any(v.kind == "phone" for v in result.violations)
    assert phone_digits("0184-99-9999") == phone_digits("0184999999")
    for text in ["ID 0184999999", "2026-10-18", "〒018-0121"]:
        assert not phone_mentions(text)


@pytest.mark.asyncio
async def test_limiter_rejects_and_releases_on_cancel():
    from app.usecases.backends.chat_limit import ChatBusy, ChatCapacity, ChatLimiter

    limiter = ChatLimiter(1, timeout=0.01)
    lease = await limiter.acquire(1)
    with pytest.raises(ChatBusy):
        await limiter.acquire(1)
    with pytest.raises(ChatCapacity):
        await limiter.acquire(2)
    lease.release()
    lease.release()
    entered = asyncio.Event()

    async def generation():
        lease = await limiter.acquire(2)
        try:
            entered.set()
            await asyncio.Event().wait()
        finally:
            lease.release()

    task = asyncio.create_task(generation())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    (await limiter.acquire(1)).release()


def test_action_storage_is_canonical():
    for kind, relevant in {
        "recompute": set(),
        "undo": set(),
        "chip": {"chip_id"},
        "pin": {"activity_id", "slot"},
        "unpin": {"slot"},
        "remove": {"activity_id", "reason"},
        "restore": {"activity_id"},
        "set_condition": {"key", "value"},
    }.items():
        action = PlanAction(
            kind=kind, chip_id="x", activity_id="ACT-0905", slot="morning", reason="visited", key="effort", value="easy"
        )
        assert set(action.storage_fields()) == {"kind"} | relevant


@pytest.mark.asyncio
async def test_english_fact_fallback(monkeypatch):
    from app.core.settings import Settings
    from app.usecases import chat_turn
    from app.usecases.chat_turn import agent_graph, answer_repair
    from app.usecases.i18n import t

    async def repair(*args, **kwargs):
        return kwargs["empty_text"], ["phone"]

    monkeypatch.setattr(answer_repair, "repair_turn_answer", repair)
    text = await answer_repair.fact_paragraph("Phone: 0184-99-9999.", [], "Phone?", [], None, Settings(), lang="en")
    assert text == "About Phone: " + t("answer.fact_not_grounded", "en")


@pytest.mark.asyncio
@pytest.mark.parametrize("number", [float("inf"), float("-inf"), float("nan")])
async def test_nonfinite_validation_response_is_json(number):
    from fastapi.exceptions import RequestValidationError

    from app.main import app

    try:
        PlanAction(kind="set_condition", value=number)
    except ValidationError as error:
        exc = RequestValidationError(error.errors())
    handler = app.exception_handlers[RequestValidationError]
    response = await handler(None, exc)
    assert response.status_code == 422
    import json

    assert json.loads(response.body)["detail"]


@pytest.mark.asyncio
async def test_snapshot_stores_only_relevant_action_fields():
    repos = MemoryRepos()
    user = await repos.create_user("ABCDEFGH", "花子", "ja")
    prep = await turn_prep.prepare_turn(repos, user, None, "予定", NOW)
    payload = plan(state(DAY), NOW, fair(DAY))
    snap = await turn_prep.record_plan(
        repos, prep, payload, trigger="plan", action=PlanAction(kind="recompute", value="unused", chip_id="unused")
    )
    assert snap.action == {"kind": "recompute"}


def test_labelled_phone_owner_uses_canonical_digits():
    from app.catalog.contact_book import get_contact_book
    from app.usecases.answer_check.contact_check import contact_violations

    book = get_contact_book()
    assert book.owners_of("0234725886") is book.owners_of("0234-72-5886")
    bad = contact_violations("遊佐鳥海観光協会 TEL 0234725886", book)
    assert any(v.kind == "phone_owner" for v in bad)
    good = contact_violations("遊佐町役場企画課観光物産係 TEL 0234725886", book)
    assert not any(v.kind == "phone_owner" for v in good)


@pytest.mark.parametrize(
    "cls,kw",
    [
        (ChatRequest, {"message": "a"}),
        (PlanRequest, {}),
        (RouteRequest, {"snapshot_id": 1}),
        (SaveRequest, {"snapshot_id": 1}),
    ],
)
def test_int64_id_boundaries_are_accepted(cls, kw):
    for value in (1, 2**63 - 1):
        assert cls(conversation_id=value, **kw).conversation_id == value


def test_path_ids_have_int64_bounds():
    import typing
    from typing import Annotated

    from pydantic import TypeAdapter

    from app.routers import conversations as cr
    from app.routers import saved_plans as sr

    for fn, name in [(cr.get_one, "conversation_id"), (sr.get_one, "saved_id"), (sr.delete, "saved_id")]:
        # 引数は `Annotated[int, Path(ge=1, le=…)]` の別名。Annotated のメタデータから Path を取り出す。
        hint = typing.get_type_hints(fn, include_extras=True)[name]
        assert typing.get_origin(hint) is Annotated
        bound = hint.__metadata__[0]
        adapter = TypeAdapter(Annotated[int, bound])
        assert adapter.validate_python(2**63 - 1) == 2**63 - 1
        for value in (0, -1, 2**63):
            with pytest.raises(ValidationError):
                adapter.validate_python(value)


@pytest.mark.asyncio
async def test_chat_router_admission_before_saving_and_release(monkeypatch):
    from app.core.settings import Settings
    from app.routers import chat as router
    from app.routers._errors import problem_of
    from app.usecases.backends.chat_limit import ChatBusy, ChatLimiter
    from app.usecases.records.conversations import ConversationNotFound

    repos = MemoryRepos()
    user = await repos.create_user("ABCDEFGH", "花子", "ja")
    limiter = ChatLimiter(1, timeout=0.01)
    monkeypatch.setattr(router, "get_chat_limiter", lambda _: limiter)
    monkeypatch.setattr(router, "get_repos", lambda: repos)
    monkeypatch.setattr(router, "get_settings", lambda: Settings(chat_max_concurrent=1))
    lease = await limiter.acquire(user.id)
    with pytest.raises(ChatBusy) as error:  # 409・chat_busy への対応は routers/_errors.py の表
        await router.chat(ChatRequest(message="予定"), user)
    assert (problem_of(error.value).status, problem_of(error.value).code) == (409, "chat_busy")
    assert not await repos.list_conversations(user.id)
    lease.release()
    lease = await limiter.acquire(user.id + 1)
    response = await router.chat(ChatRequest(message="予定"), user)
    events = [event async for event in response.body_iterator]
    assert "event: queue" in events[0]
    assert "chat_capacity" in events[-1]
    lease.release()
    with pytest.raises(ConversationNotFound) as error:
        await router.chat(ChatRequest(message="予定", conversation_id=100), user)
    assert problem_of(error.value).status == 404
    (await limiter.acquire(user.id)).release()


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [None, "before", "during"])
async def test_chat_response_releases_even_before_stream_starts(fail):
    from app.routers.chat import _ChatResponse
    from app.usecases.backends.chat_limit import ChatLimiter

    limiter = ChatLimiter(1, timeout=0.01)
    lease = await limiter.acquire(1)
    closed = []

    async def stream():
        try:
            yield "ok"
        finally:
            closed.append(True)

    response = _ChatResponse(stream(), lease=lease)
    sent = []

    async def send(event):
        if fail == "before" or (fail == "during" and event["type"] == "http.response.body"):
            raise asyncio.CancelledError()
        sent.append(event)

    async def receive():
        await asyncio.Event().wait()

    scope = {"type": "http", "asgi": {"spec_version": "2.4"}}
    if fail:
        with pytest.raises(asyncio.CancelledError):
            await response(scope, receive, send)
    else:
        await response(scope, receive, send)
        assert closed and sent
    if fail == "during":
        assert closed
    (await limiter.acquire(1)).release()


def test_grounded_time_paraphrase_is_accepted():
    out = apply_args(PlanDayArgs(start_text="14時"), state(DAY), "14:00から出発したい", NOW.date(), get_planning_data())
    assert out.state.conditions.start_time.value == 840
    assert out.state.conditions.start_time.status == "confirmed"


def test_chat_capacity_setting_from_environment(monkeypatch):
    from app.core.settings import Settings

    monkeypatch.setenv("CHAT_MAX_CONCURRENT", "2")
    assert Settings().chat_max_concurrent == 2
    monkeypatch.setenv("CHAT_MAX_CONCURRENT", "0")
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.asyncio
async def test_capacity_allows_exactly_configured_users():
    from app.usecases.backends.chat_limit import ChatBusy, ChatCapacity, ChatLimiter

    limiter = ChatLimiter(2, timeout=0.01)
    first, second = await asyncio.gather(limiter.acquire(1), limiter.acquire(2))
    with pytest.raises(ChatBusy):
        await limiter.acquire(1)
    with pytest.raises(ChatCapacity):
        await limiter.acquire(3)
    first.release()
    third = await limiter.acquire(3)
    second.release()
    third.release()


@pytest.mark.parametrize(
    "text",
    ["電話 ID 0184999999", "電話 日付 0184999999", "電話 2026-10-18", "TEL 018499999999", "電話 xxxxxxxxx0184999999"],
)
def test_phone_label_does_not_include_ids_dates_or_distant_numbers(text):
    assert not phone_mentions(text)


@pytest.mark.parametrize("lengths", [(2000, 2, 2000, 2, 2000, 2, 2000), (7000,)])
def test_default_history_limit_is_6000(lengths):
    from app.schemas.chat import ChatMessage
    from app.usecases.records.turn_prep import HISTORY_MAX_CHARS, trim_history

    messages = [
        ChatMessage(role="user" if i % 2 == 0 else "assistant", content="観" * n) for i, n in enumerate(lengths)
    ]
    trimmed = trim_history(messages)
    assert HISTORY_MAX_CHARS == 6000
    assert sum(len(message.content) for message in trimmed) <= 6000
    assert trimmed[-1].content == messages[-1].content[-6000:]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message_shape", ["dict", "chat_message", "langchain", "dict_non_string", "langchain_non_string"]
)
@pytest.mark.parametrize(
    "base, history_chars, expected",
    [
        (9500, 0, 9500),
        (9500, 2000, 7500),
        (9500, 6000, 3500),
        (9500, 7500, 2000),
        (9500, 9000, 2000),
        (200, 0, 200),
        (200, 2000, 200),
    ],
)
async def test_starting_tool_budget_accounts_for_history(monkeypatch, base, history_chars, expected, message_shape):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.schemas.chat import ChatMessage
    from app.usecases import chat_turn
    from app.usecases.chat_turn import agent_graph, answer_repair

    class BudgetCaptured(Exception):
        pass

    original = Settings(context_char_budget=base)

    def capture_graph(*args, settings, **kwargs):
        assert settings.turn_budget_chars == expected
        raise BudgetCaptured

    monkeypatch.setattr(agent_graph, "build_graph", capture_graph)
    # 複数の履歴メッセージをすべて数え、共有設定自体は変更しない。
    messages = [
        ChatMessage(role="user", content="観" * (history_chars // 2)),
        ChatMessage(role="assistant", content="答" * (history_chars - history_chars // 2)),
    ]
    if message_shape == "dict":
        messages = [message.model_dump() for message in messages]
    elif message_shape == "langchain":
        messages = [HumanMessage(content=message.content) for message in messages]
    elif message_shape.endswith("non_string"):
        content = ["観" * history_chars]
        messages = (
            [{"role": "user", "content": content}]
            if message_shape == "dict_non_string"
            else [HumanMessage(content=content)]
        )
        expected = min(base, max(2000, base - len(str(content))))
    with pytest.raises(BudgetCaptured):
        async for _ in chat_turn.stream_chat_turn(messages, settings=original):
            pass
    assert original.turn_budget_chars == base
