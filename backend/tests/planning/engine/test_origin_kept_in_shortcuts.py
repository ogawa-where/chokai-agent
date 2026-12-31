"""聞き取りの近道でも出発地を落とさない。"""

from datetime import datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import PlanAction, PlanPayload, Question, QuestionOption
from app.usecases.accounts import accounts
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.origin import resolve_place
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.answer_text import plan_answer_text
from app.usecases.records import conversations, plan_action
from tests.support.planning_fakes import fair, state

NOW = datetime(2026, 10, 30, 8, tzinfo=JST)
DATA = get_planning_data()
SETTINGS = Settings(question_writer=False, intake_questions=True)
CASES = [("ja", "象潟駅から", "象潟駅"), ("en", "from Kisakata Station", "Kisakata Station")]


def initial():
    st = state(NOW.date(), party_size=2, has_car=True, start_time=600, end_time=960, effort="normal")
    st.intake = True
    st.asked = ["values", "experience", "stay", "agentq_stop_requested"]
    return st


def check(payload, label):
    assert payload.plan_state.origin.ref == "ORG-0018"
    assert payload.plan_state.origin.label == label
    assert not payload.question or payload.question.key != "origin"
    if payload.status == "ok":
        assert payload.departure.label == label


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,origin,label", CASES)
@pytest.mark.parametrize("branch", ["stay", "booking", "stop", "normal", "values", "origin"])
async def test_pending_origin(lang, origin, label, branch):
    st = initial()
    key = branch if branch in ("stay", "booking", "values", "origin") else "party"
    shown = PlanPayload(status="need_question", plan_state=st, question=Question(key=key, text="?", options=[]))
    if branch == "booking":
        shown.question.options = [
            QuestionOption(
                label="予約する" if lang == "ja" else "Keep",
                action=PlanAction(kind="set_condition", key="booking", value="keep"),
            ),
            QuestionOption(
                label="替える" if lang == "ja" else "Replace",
                action=PlanAction(kind="set_condition", key="booking", value="drop"),
            ),
        ]
    prefix = {
        "stay": ("一日、", "all day, "),
        "booking": ("予約なし、", "no booking, "),
        "stop": ("もう組んでください。", "Just build the plan. "),
        "normal": ("明日、大人2人、車で、", "Tomorrow, 2 adults, by car, "),
        "values": ("景色を見たい、", "I want views, "),
        "origin": ("車で、", "by car, "),
    }[branch][lang == "en"]
    turn = PlanTurn(
        plan_payload=shown,
        user_text=prefix + origin,
        now=NOW,
        weather=fair(NOW.date()),
        lang=lang,
        intake_questions=True,
    )
    payload = await run_plan_day(PlanDayArgs(), turn, SETTINGS)
    check(payload, label)
    # 次の札への回答でも保持し、別の出発地を選ぶと変更する。
    kept = plan(payload.plan_state, NOW, fair(NOW.date()), data=DATA, lang=lang)
    check(kept, label)
    changed = plan(
        kept.plan_state, NOW, fair(NOW.date()), PlanAction(kind="chip", chip_id="origin:ORG-0002"), data=DATA, lang=lang
    )
    assert changed.plan_state.origin.ref == "ORG-0002"


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,origin,label", CASES)
@pytest.mark.parametrize("via", ["answer", "chip", "history", "condition", "conditions"])
async def test_plan_action_origin(monkeypatch, lang, origin, label, via):
    repos = MemoryRepos()
    user, _ = await accounts.register(repos, "test", lang, NOW)
    conv = await repos.create_conversation(user.id, "test")
    st = initial()
    shown = PlanPayload(status="need_question", plan_state=st, question=Question(key="stay", text="?", options=[]))
    await repos.add_snapshot(conv.id, shown.model_dump(mode="json"), st.model_dump(mode="json"), None, "chat", None)

    async def build(st, action=None, **kwargs):
        return plan(st, NOW, fair(NOW.date()), action, data=DATA, lang=lang)

    monkeypatch.setattr(plan_action, "build_plan", build)
    if via == "history":
        await repos.add_message(conv.id, "user", origin, {})
    action = PlanAction(kind="chip", chip_id="stay:full") if via != "answer" else None
    if via == "condition":
        action = PlanAction(
            kind="set_condition", key="origin", value=("車で、" if lang == "ja" else "by car, ") + origin
        )
    if via == "conditions":
        action = PlanAction(kind="set_conditions", items=[{"key": "origin", "value": origin}])
    result = await plan_action.apply_plan_action(
        repos,
        user,
        conv.id,
        action,
        NOW,
        settings=SETTINGS,
        lang=lang,
        answer=("一日、" if lang == "ja" else "all day, ") + origin if via != "history" else "all day",
    )
    check(result.payload, label)


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,origin,label", CASES)
@pytest.mark.parametrize("entry", ["plan_day", "edit_plan"])
async def test_edit_origin(lang, origin, label, entry):
    st = initial()
    st.origin = resolve_place("ORG-0006", DATA, lang)
    shown = plan(st, NOW, fair(NOW.date()), data=DATA, lang=lang)
    assert shown.status == "ok"
    turn = PlanTurn(
        plan_payload=shown,
        now=NOW,
        weather=fair(NOW.date()),
        lang=lang,
        user_text=("もっとゆったり、" if lang == "ja" else "Make it more relaxed, ") + origin,
    )
    if entry == "edit_plan":
        from app.usecases.planning.read.edit_request import PlanEditOp
        from app.usecases.planning.run.plan_edit import run_plan_edit

        payload = run_plan_edit([PlanEditOp(op="fewer")], turn, SETTINGS)
    else:
        payload = await run_plan_day(PlanDayArgs(), turn, SETTINGS)
    check(payload, label)


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,origin,label", CASES)
@pytest.mark.parametrize("snapshot", [False, True])
async def test_chat_without_previous_tool(lang, origin, label, snapshot):
    from types import SimpleNamespace

    from app.usecases.chat_turn import stream_chat_turn
    from tests.support.tools_support import FakeStore

    turn = PlanTurn(now=NOW, weather=fair(NOW.date()), lang=lang, intake_questions=True)

    class Model:
        async def ainvoke(self, messages):
            return SimpleNamespace(content="承知しました。" if lang == "ja" else "Got it.")

    model = Model()
    if snapshot:
        turn.plan_payload = PlanPayload(
            status="need_question", plan_state=initial(), question=Question(key="stay", text="?", options=[])
        )
    # 先のターンがツール無しの返事だけでも、次の聞き取りで出発地を戻す。
    messages = [
        {"role": "user", "content": origin},
        {"role": "assistant", "content": "承知しました。" if lang == "ja" else "Got it."},
        {"role": "user", "content": "ありがとう" if lang == "ja" else "thanks"},
    ]

    async def collect():
        return [
            e
            async for e in stream_chat_turn(
                messages,
                llm=model,
                store=FakeStore(),
                settings=SETTINGS.model_copy(update={"answer_check_enabled": False}),
                plan_turn=turn,
            )
        ]

    events = await collect()
    assert events
    assert turn.current_state().origin.ref == "ORG-0018"
    result = await run_plan_day(PlanDayArgs(), turn, SETTINGS)
    check(result, label)


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,origin,label", CASES)
async def test_first_chat_text_only_origin(lang, origin, label):
    from langchain_core.messages import AIMessageChunk

    from app.usecases.chat_turn import stream_chat_turn

    text = ("明日、大人2人、車で、" if lang == "ja" else "Tomorrow, 2 adults, by car, ") + origin
    ack = "象潟駅からですね。" if lang == "ja" else "From Kisakata Station — got it."

    class Graph:
        async def astream_events(self, *args, **kwargs):
            yield {"event": "on_chat_model_stream", "run_id": "answer", "data": {"chunk": AIMessageChunk(content=ack)}}
            yield {"event": "on_chat_model_end", "run_id": "answer", "data": {}}

    turn = PlanTurn(user_text=text, now=NOW, weather=fair(NOW.date()), lang=lang, intake_questions=True)
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}],
            graph=Graph(),
            settings=SETTINGS.model_copy(update={"answer_check_enabled": False}),
            plan_turn=turn,
        )
    ]
    assert any(e["event"] == "plan" for e in events)
    assert turn.latest is not None
    check(turn.latest, label)
    assert turn.latest.plan_state.conditions.party_size.value == 2
    assert turn.latest.plan_state.conditions.has_car.value is True
    assert turn.latest.plan_state.origin.label in plan_answer_text(turn.latest, lang=lang)


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,origin,label", CASES)
async def test_old_history_does_not_replace_selected_origin(monkeypatch, lang, origin, label):
    repos = MemoryRepos()
    user, _ = await accounts.register(repos, "test", lang, NOW)
    conv = await repos.create_conversation(user.id, "test")
    await repos.add_message(conv.id, "user", origin, {})
    st = initial()
    st.origin = resolve_place("ORG-0002", DATA, lang)
    shown = plan(st, NOW, fair(NOW.date()), data=DATA, lang=lang)
    await repos.add_snapshot(conv.id, shown.model_dump(mode="json"), st.model_dump(mode="json"), None, "chat", None)

    async def build(st, action=None, **kwargs):
        return plan(st, NOW, fair(NOW.date()), action, data=DATA, lang=lang)

    monkeypatch.setattr(plan_action, "build_plan", build)
    result = await plan_action.apply_plan_action(
        repos,
        user,
        conv.id,
        PlanAction(kind="chip", chip_id="stay:full"),
        NOW,
        settings=SETTINGS,
        lang=lang,
        answer="all day",
    )
    assert result.payload.plan_state.origin.ref == "ORG-0002"


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,origin,label", CASES)
async def test_date_change_keeps_origin(lang, origin, label):
    st = initial()
    st.origin = resolve_place("ORG-0018", DATA, lang)
    shown = plan(st, NOW, fair(NOW.date()), data=DATA, lang=lang)
    text = "やっぱり明日にする" if lang == "ja" else "Change the date to tomorrow"
    turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(NOW.date()), lang=lang)
    payload = await run_plan_day(PlanDayArgs(date_text="明日" if lang == "ja" else "tomorrow"), turn, SETTINGS)
    check(payload, label)


@pytest.mark.parametrize("text", ["午前は元滝伏流水から", "象潟から行く順番にして", "最初は元滝伏流水から"])
def test_explicit_origin_ignores_order_words(text):
    """順番の直し（「午前は元滝伏流水から」）を出発地にしない。"""
    from app.usecases.planning.core.origin import explicit_origin

    assert explicit_origin(text, get_planning_data(), "ja") is None


@pytest.mark.parametrize(
    "text,lang",
    [
        ("もう組んでください。象潟駅から", "ja"),
        ("象潟駅から出発にして", "ja"),
        ("Just build the plan. From Kisakata Station.", "en"),
    ],
)
def test_explicit_origin_reads_station(text, lang):
    from app.usecases.planning.core.origin import explicit_origin

    assert explicit_origin(text, get_planning_data(), lang).ref == "ORG-0018"
