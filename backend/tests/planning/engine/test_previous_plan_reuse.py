from datetime import date, datetime

import pytest
from langchain_core.messages import HumanMessage

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import PlanState
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.previous_plan import reuse_requested, reuse_state
from app.usecases.records.turn_prep import previous_plan
from tests.support.planning_fakes import fair

NOW = datetime(2026, 10, 17, 8, tzinfo=JST)
DAY = date(2026, 10, 18)
D = get_planning_data()


def original():
    st = PlanState()
    st.conditions.visit_date.value = DAY
    st.conditions.visit_date.status = "confirmed"
    st.conditions.start_time.value = 540
    st.conditions.start_time.status = "confirmed"
    return plan(st, NOW, fair(DAY), data=D)


@pytest.mark.parametrize(
    "text", ["前回と同じプランを立てて", "前回と同じで", "この前と同じプランで", "same plan as last time"]
)
def test_reuse_phrases(text):
    assert reuse_requested(text)
    assert not reuse_requested("前回のプランなんだっけ？")


def test_reuse_preserves_conditions_but_not_old_date_or_time():
    old = original()
    old.plan_state.conditions.party_size.value = 3
    old.plan_state.conditions.has_car.value = False
    current = PlanState()
    st = reuse_state(old.model_dump(mode="json"), current, "前回と同じで", NOW.date())
    assert st.conditions.party_size.value == 3
    assert st.conditions.has_car.value is False
    assert st.conditions.visit_date.value is None
    assert st.conditions.start_time.value is None
    missing = plan(st, NOW, fair(DAY), data=D)
    assert missing.status == "need_date"
    assert "前回と同じ体験" in missing.change_note
    assert missing.plan_state.repeat_plan_ids


def test_reuse_uses_current_date_and_keeps_experiences():
    old = original()
    current = PlanState()
    current.conditions.visit_date.value = DAY
    current.conditions.visit_date.status = "confirmed"
    current.conditions.start_time.value = 540
    current.conditions.start_time.status = "confirmed"
    st = reuse_state(old.model_dump(mode="json"), current, "前回と同じで", NOW.date())
    result = plan(st, NOW, fair(DAY), data=D)
    assert result.status == "ok"
    assert {s.activity_id for s in result.slots if s.activity_id} == {s.activity_id for s in old.slots if s.activity_id}
    assert "同じ体験で組みました" in result.change_note
    assert result.plan_state.repeat_plan_ids == []
    dated = reuse_state(old.model_dump(mode="json"), current, "明日10時から前回と同じで", NOW.date())
    assert dated.conditions.visit_date.value == DAY
    assert dated.conditions.start_time.value == 600


@pytest.mark.asyncio
async def test_lookup_only_immediate_conversation_and_fallback():
    r = MemoryRepos()
    user = await r.create_user("repeat", "Repeat", "ja")
    other = await r.create_user("other", "Other", "ja")
    conv = await r.create_conversation(user.id, "previous")
    good = original().model_dump(mode="json")
    snap = await r.add_snapshot(conv.id, good, {}, None, "plan", None)
    await r.add_snapshot(conv.id, {"status": "need_date"}, {}, None, "plan", None)
    current = await r.create_conversation(user.id, "current")
    assert await previous_plan(r, user.id, current.id) == good
    assert await previous_plan(r, other.id, current.id) is None
    newer = await r.create_conversation(user.id, "no plan")
    assert await previous_plan(r, user.id, current.id) is None
    # 登録済みの取得は repo の実際の保存形式を使う。
    await r.save_plan(user.id, conv.id, snap.id, "saved", "hash")
    assert await previous_plan(r, user.id, current.id) == good


@pytest.mark.asyncio
@pytest.mark.parametrize("shown", [False, True])
async def test_reuse_chat_without_llm(shown):
    old = original()
    turn = PlanTurn(
        previous_plan=old.model_dump(mode="json"), now=NOW, weather=fair(DAY), plan_payload=old if shown else None
    )
    events = [
        e
        async for e in stream_chat_turn(
            [HumanMessage(content="前回と同じプランを立てて")], plan_turn=turn, settings=Settings()
        )
    ]
    assert [e["event"] for e in events] == ["plan", "token", "done"]
    assert turn.latest.status == ("ok" if shown else "need_date")
    assert events[-1]["data"]["tool_calls"] == 0


@pytest.mark.asyncio
async def test_missing_plan_continues_intake():
    turn = PlanTurn(now=NOW, weather=fair(DAY))
    events = [
        e
        async for e in stream_chat_turn(
            [HumanMessage(content="前回と同じで")], plan_turn=turn, settings=Settings(intake_questions=True)
        )
    ]
    assert "前回のプランが見つかりません" in events[1]["data"]["text"]
    assert turn.latest.status != "ok"


def test_reuse_survives_date_and_time_answers_and_explains_season():
    from app.schemas.plan import PlanAction

    old = original().model_dump(mode="json")
    state = reuse_state(old, PlanState(), "前回と同じで", NOW.date())
    first = plan(state, NOW, fair(DAY), data=D)
    second = plan(
        first.plan_state,
        NOW,
        fair(DAY),
        PlanAction(kind="set_condition", key="visit_date", value=DAY.isoformat()),
        data=D,
    )
    assert second.status == "need_time"
    third = plan(
        second.plan_state, NOW, fair(DAY), PlanAction(kind="set_condition", key="start_time", value=540), data=D
    )
    assert third.status == "ok"
    assert {s.activity_id for s in third.slots if s.activity_id} == {
        s["activity_id"] for s in old["slots"] if s.get("activity_id")
    }
    assert "同じ体験で組みました" in third.change_note
    current = third.plan_state.model_copy(deep=True)
    current.conditions.visit_date.value = date(2027, 1, 18)
    state = reuse_state(old, current, "前回と同じで", NOW.date())
    winter = plan(state, NOW, fair(date(2027, 1, 18)), data=D)
    assert winter.status == "ok"
    assert "期間外" in winter.change_note
    assert "一ノ滝" in winter.change_note


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text", ["前回のプランなんだっけ？", "前回のプラン", "この前のプランを教えて", "what was my last plan"]
)
@pytest.mark.parametrize("exists", [False, True])
async def test_recall_is_deterministic_without_plan_events(text, exists):
    old = original().model_dump(mode="json") if exists else None
    turn = PlanTurn(previous_plan=old)
    events = [e async for e in stream_chat_turn([HumanMessage(content=text)], plan_turn=turn, settings=Settings())]
    assert [e["event"] for e in events] == ["token", "done"]
    answer = events[0]["data"]["text"]
    if exists:
        assert "10月18日" in answer
        assert "前回と同じプランを立てて" in answer
        assert all(s["title"] in answer for s in old["slots"] if s["kind"] != "free")
    else:
        assert answer == "前回のプランは見つかりませんでした"
    assert turn.latest is None
    assert events[-1]["data"]["tool_calls"] == 0
