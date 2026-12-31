from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_readers import recognized_plan_request
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.directions import question, requested
from tests.support.planning_fakes import NOW, fair, state

DAY = date(2026, 10, 15)
DATA = get_planning_data()


def shown():
    return plan(state(DAY, has_car=True, start_time=540, effort="normal"), NOW, fair(DAY))


@pytest.mark.parametrize(
    "text",
    [
        "別の案",
        "違う案をお願いします",
        "他の案は？",
        "ほかのプラン",
        "別のプラン",
        "もう１案",
        "another plan please",
        "different plan",
        "other options?",
    ],
)
@pytest.mark.asyncio
async def test_request_asks_one_direction(text):
    old = shown()
    assert old.status == "ok"
    turn = PlanTurn(plan_payload=old, user_text=text, now=NOW, weather=fair(DAY))
    assert recognized_plan_request(turn)
    new = await run_plan_day(PlanDayArgs(), turn)
    assert new.status == "need_question"
    assert new.question.key == "proposal_direction"
    assert new.question.text == "どんな案にしましょう？"
    assert new.question.max_choices == 1 and new.question.free_text
    assert new.slots == old.slots
    assert new.plan_state == old.plan_state


@pytest.mark.parametrize("text", ["他にないですか", "もう1つ", "別の日のプラン", "another day"])
def test_existing_requests_are_not_direction_requests(text):
    assert not requested(text)


@pytest.mark.parametrize("effort", ["easy", "normal", "hard"])
def test_choices_respect_bounds_and_weak_interests(effort):
    old = shown()
    old.plan_state.conditions.effort.value = effort
    q = question(old, DATA, "ja")
    keys = [o.action.chip_id for o in q.options]
    assert len(keys) <= 5
    assert keys[-1] == "direction:surprise"
    if effort == "easy":
        assert "direction:relaxed" not in keys
    if effort == "hard":
        assert "direction:active" not in keys
    counts = {
        tag: sum(DATA.activities[s.activity_id].primary_tag == tag for s in old.slots if s.activity_id)
        for tag in DATA.tag_labels
    }
    for key in keys:
        if key.startswith("direction:interest:"):
            assert counts[key.split(":")[-1]] == min(counts.values())


@pytest.mark.parametrize("key", ["relaxed", "active", "rain", "interest:food", "surprise"])
def test_chip_rebuilds_with_direction_note(key):
    old = shown()
    new = plan(old.plan_state, NOW, fair(DAY), PlanAction(kind="chip", chip_id="direction:" + key))
    assert new.status == "ok"
    assert new.change_note and new.proposal_note
    assert new.plan_state.dismissed == old.plan_state.dismissed
    if key == "relaxed":
        assert new.plan_state.conditions.effort.value == "easy"
        assert len([s for s in new.slots if s.activity_id]) == len([s for s in old.slots if s.activity_id]) - 1
    elif key == "active":
        assert new.plan_state.conditions.effort.value == "hard"
    elif key == "rain":
        assert new.plan_state.weather_mode == "rain"
    elif key == "interest:food":
        assert new.plan_state.interests["food"].mean > 0
    else:
        assert not (
            {s.activity_id for s in new.slots if s.activity_id} & {s.activity_id for s in old.slots if s.activity_id}
        )


@pytest.mark.parametrize("text", ["雨でも楽しめる別の案", "another plan for rain"])
@pytest.mark.asyncio
async def test_directed_request_does_not_ask(text):
    turn = PlanTurn(plan_payload=shown(), user_text=text, now=NOW, weather=fair(DAY))
    new = await run_plan_day(PlanDayArgs(), turn)
    assert new.plan_state.weather_mode == "rain"
    assert not new.question or new.question.key != "proposal_direction"


@pytest.mark.asyncio
async def test_free_text_answer_and_english_question():
    old = shown()
    turn = PlanTurn(plan_payload=old, user_text="other options?", lang="en", now=NOW, weather=fair(DAY))
    pending = await run_plan_day(PlanDayArgs(), turn)
    assert pending.question.text == "What kind of plan would you like?"
    turn = PlanTurn(plan_payload=pending, user_text="More active please", lang="en", now=NOW, weather=fair(DAY))
    new = await run_plan_day(PlanDayArgs(), turn)
    assert new.plan_state.conditions.effort.value == "hard"
    assert new.change_note == "I made a more active plan"


@pytest.mark.asyncio
async def test_direction_creates_numbered_proposal_with_short_note():
    from app.crud.repos_memory import MemoryRepos
    from app.usecases.records.snapshot_store import save_snapshot
    from tests.support.conversations_support import _user

    repos = MemoryRepos()
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "案")
    old = shown()
    await save_snapshot(repos, user.id, conv.id, old, "plan", None, None)
    turn = PlanTurn(plan_payload=old, user_text="別の案", now=NOW, weather=fair(DAY))
    pending = await run_plan_day(PlanDayArgs(), turn)
    await save_snapshot(repos, user.id, conv.id, pending, "chat", None, None)
    new = plan(pending.plan_state, NOW, fair(DAY), PlanAction(kind="chip", chip_id="direction:surprise"))
    await save_snapshot(repos, user.id, conv.id, new, "plan", None, None)
    assert old.proposal_no == 1
    assert new.proposal_no == 2
    assert new.proposal_note == "別の組み合わせの案を組みました"


def test_rain_and_protected_stops_hide_unavailable_choices():
    old = shown()
    old.plan_state.weather_mode = "rain"
    # All current activities are protected (use distinct keys for this availability check).
    old.plan_state.pinned = {str(i): s.activity_id for i, s in enumerate(old.slots) if s.activity_id}
    keys = [o.action.chip_id for o in question(old, DATA, "en").options]
    assert "direction:rain" not in keys
    assert "direction:relaxed" not in keys
