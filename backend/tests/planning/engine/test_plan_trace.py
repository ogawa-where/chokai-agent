"""Truthful /plan action traces and durable assistant metadata."""

import asyncio
from datetime import date, datetime

import pytest

from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import Interest, PlanAction, PlanResponse
from app.usecases.planning.core.dates import JST
from app.usecases.planning.run.engine import plan
from app.usecases.records import conversations, plan_action, snapshot_store
from tests.support.planning_fakes import fair, state

NOW = datetime(2026, 10, 25, 8, tzinfo=JST)
DAY = date(2026, 10, 26)


def test_intake_transitions_and_persisted_trace(monkeypatch):
    async def build(st, action=None, **kwargs):
        return plan(st, NOW, fair(DAY), action)

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("trace", "Trace", "en")
        conv = await repos.create_conversation(user.id, "Trace")
        st = state(None)
        st.intake = True
        st.asked = ["values"]  # Condition transitions start after the values question.
        st.interests["water"] = Interest(mean=2, n=1)
        previous = plan(st, NOW, fair(DAY))
        await snapshot_store.save_snapshot(repos, user.id, conv.id, previous, "chat", None, None)
        # Experience selection does not re-score experience candidates.
        from app.catalog.activity_store import get_planning_data

        aid = "ACT-0106"  # A feasible focus keeps this test about the ordinary intake trace.
        actions = [
            PlanAction(kind="set_condition", key="focus", value=aid),
            PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()),
            PlanAction(kind="skip_question", key="start_time"),
        ]
        for index, action in enumerate(actions):
            result = await plan_action.apply_plan_action(repos, user, conv.id, action, NOW, lang="en", answer="Answer")
            keys = [r.key for r in result.trace]
            assert keys == (
                ["read", "next_question", "compose"]
                if index == 0
                else ["read", "weather", "availability", "travel", "lunch", "next_question", "compose"]
                if index == 1
                else ["read", "weather", "next_question", "compose"]
            )
            rows = await repos.list_messages(conv.id)
            assert rows[-1].meta["trace"] == [{"key": k} for k in keys]
            assert rows[-1].meta["kind"] == "plan_question"
        while result.payload.status != "ok":
            option = result.payload.question.options[-1]
            result = await plan_action.apply_plan_action(
                repos, user, conv.id, option.action, NOW, lang="en", answer="Answer"
            )
            if result.payload.status != "ok":
                assert [r.key for r in result.trace] in (
                    ["read", "weather", "next_question", "compose"],
                    ["read", "weather", "availability", "travel", "lunch", "next_question", "compose"],
                )
                assert (await repos.list_messages(conv.id))[-1].meta["trace"] == [r.model_dump() for r in result.trace]
        assert [r.key for r in result.trace] == [
            "read",
            "weather",
            "availability",
            "travel",
            "lunch",
            "plan",
            "compose",
        ]
        detail = await conversations.conversation_detail(repos, user, conv.id)
        rows = detail[1]
        from app.routers.conversations import _detail

        assert _detail(*detail).model_dump()["messages"][-1]["meta"]["trace"] == [r.model_dump() for r in result.trace]
        assert rows[-1].meta["kind"] == "plan_reply"
        assert rows[-1].meta["trace"] == [r.model_dump() for r in result.trace]
        api = PlanResponse(
            plan=result.payload, snapshot_id=result.snapshot.id, conversation_id=conv.id, trace=result.trace
        ).model_dump()
        assert api["trace"] == rows[-1].meta["trace"]
        assert all(set(row) == {"key"} for row in api["trace"])

    asyncio.run(run())


def test_skipping_without_date_and_expired_plan_do_not_claim_availability():
    st = state(None)
    st.intake = True
    payload = plan(st, NOW, fair(DAY), PlanAction(kind="skip_question", key="effort"))
    action = PlanAction(kind="skip_question", key="effort")
    assert [r.key for r in plan_action.plan_action_trace(payload, None, action, True, now=NOW)] == [
        "read",
        "next_question",
        "compose",
    ]
    previous = plan(state(DAY, start_time=600), NOW, fair(DAY))
    late = NOW.replace(day=27)
    assert [r.key for r in plan_action.plan_action_trace(payload, previous, action, True, now=late)] == [
        "read",
        "next_question",
        "compose",
    ]


@pytest.mark.parametrize("kind", ["chip", "pin", "remove", "set_condition", "undo"])
def test_existing_plan_actions_return_trace_and_condition_reply(monkeypatch, kind):
    from app.catalog.activity_store import get_planning_data

    data = get_planning_data()

    async def build(st, action=None, **kwargs):
        return plan(st, NOW, fair(DAY), action, data=data)

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("updates", "Updates", "ja")
        conv = await repos.create_conversation(user.id, "Trip")
        previous = plan(state(DAY, start_time=540), NOW, fair(DAY), data=data)
        await snapshot_store.save_snapshot(repos, user.id, conv.id, previous, "chat", None, None)
        if kind == "undo":
            updated = plan(
                previous.plan_state,
                NOW,
                fair(DAY),
                PlanAction(kind="set_condition", key="effort", value="easy"),
                data=data,
            )
            await snapshot_store.save_snapshot(repos, user.id, conv.id, updated, "plan", None, None)
        slot = next(s for s in previous.slots if s.activity_id)
        action = {
            "chip": PlanAction(kind="chip", chip_id="time:600"),
            "pin": PlanAction(kind="pin", slot=slot.slot, activity_id=slot.activity_id),
            "remove": PlanAction(kind="remove", activity_id=slot.activity_id, reason="not_interested"),
            "set_condition": PlanAction(kind="set_condition", key="effort", value="easy"),
            "undo": PlanAction(kind="undo"),
        }[kind]
        result = await plan_action.apply_plan_action(repos, user, conv.id, action, NOW)
        assert result.payload.status == "ok"
        assistants = [m for m in await repos.list_messages(conv.id) if m.role == "assistant"]
        if kind == "set_condition":
            assert result.request_message == "体力を「らく」にして組み直して"
            assert result.reply_message and len(assistants) == 1
            assert assistants[0].meta["trace"] == [r.model_dump() for r in result.trace]
        else:
            assert result.reply_message is None and not assistants
        assert result.trace and result.trace[-1].key == "compose"

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("step", ["experience", "date", "time", "party"])
def test_natural_tapped_answers_are_saved_verbatim(monkeypatch, lang, step):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.write.experience import decide

    data = get_planning_data()

    async def build(st, action=None, **kwargs):
        return plan(st, NOW, fair(DAY), action, data=data, lang=lang)

    monkeypatch.setattr(plan_action, "build_plan", build)

    async def run():
        repos = MemoryRepos()
        user = await repos.create_user("natural", "Natural", lang)
        conv = await repos.create_conversation(user.id, "Trip")
        st = state(None if step in ("experience", "date") else DAY)
        st.intake = True
        st.asked = ["values"]  # Condition transitions start after the values question.
        if step == "experience":
            st.interests["water"] = Interest(mean=2, n=1)
            q = decide(st, NOW, fair(DAY), data, lang, area=None, place_label=None).question
            from app.schemas.plan import PlanPayload

            previous = PlanPayload(status="need_experience", question=q, plan_state=st)
            option = next(o for o in q.options if o.activity_id)
            action, answer = option.action, option.answer
        elif step == "date":
            previous = plan(st, NOW, fair(DAY), data=data, lang=lang)
            action = PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat())
            answer = "10月26日（月）に行きます" if lang == "ja" else "On Mon, Oct 26"
        elif step == "time":
            previous = plan(st, NOW, fair(DAY), data=data, lang=lang)
            action = PlanAction(kind="set_condition", key="start_time", value=540)
            answer = "9時から15時まで" if lang == "ja" else "From 9:00 to 15:00"
        else:
            st.conditions.start_time.value = 540
            st.conditions.start_time.status = "confirmed"
            st.prompted_time = True
            previous = plan(st, NOW, fair(DAY), data=data, lang=lang)
            option = previous.question.options[1]
            action, answer = option.action, option.answer
        await snapshot_store.save_snapshot(repos, user.id, conv.id, previous, "chat", None, None)
        await plan_action.apply_plan_action(repos, user, conv.id, action, NOW, lang=lang, answer=answer)
        note = next(m for m in await repos.list_messages(conv.id) if m.meta and m.meta.get("kind") == "plan_note")
        assert note.content == (f"（{answer}）" if lang == "ja" else f"({answer})")
        assert note.meta["answer"] == answer

    asyncio.run(run())


@pytest.mark.parametrize(
    "status, kinds, minutes, departure, expected",
    [
        ("ok", ["activity"], [None], False, []),
        ("ok", ["activity", "activity"], [None, 0], False, ["travel"]),
        ("ok", ["activity"], [None], True, ["travel"]),
        ("ok", ["activity", "lunch"], [None, 10], False, ["travel", "lunch"]),
        ("ok", ["activity", "lunch_placeholder"], [None, None], False, []),
        ("ok", ["lunch"], [None], False, ["lunch"]),
        ("need_question", ["activity", "lunch"], [None, 10], True, []),
    ],
)
def test_travel_and_lunch_follow_actual_itinerary(status, kinds, minutes, departure, expected):
    from app.schemas.plan import Departure, PlanPayload, Slot

    payload = PlanPayload(
        status=status,
        plan_state=state(DAY),
        slots=[
            Slot(
                slot="morning",
                span=1,
                no=i + 1,
                start="09:00",
                end="10:00",
                title="試験",
                kind=kind,
                travel_minutes=minute,
            )
            for i, (kind, minute) in enumerate(zip(kinds, minutes))
        ],
        departure=Departure(label="出発地", time="08:00") if departure else None,
    )
    keys = [r.key for r in plan_action.plan_action_trace(payload, None, None, False)]
    assert [key for key in keys if key in ("travel", "lunch")] == expected
    if expected:
        assert keys == ["availability", *expected, "plan", "compose"]
