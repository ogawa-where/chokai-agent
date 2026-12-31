"""日付・時刻・出発地の修正と、返事の文の修正が重なる箇所。LLM はフェイク"""

from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.read.day_shape import day_shape_actions
from tests.support.reply_wording_and_companions_support import _chat, _edit, _settled
from tests.support.shown_plan_support import turn_of


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["やっぱり26日のまま", "やっぱり12月26日のままで"])
async def test_staying_with_the_same_date_says_it_is_already_so(text):
    shown, weather = await _settled()
    assert shown.date == date(2026, 12, 26)
    reply, _ = await _chat(text, shown=shown, weather=weather)
    assert "もう今のプランに入っています" in reply and "反映します" not in reply and "読み取れませんでした" not in reply


@pytest.mark.asyncio
async def test_staying_with_a_different_date_is_still_not_called_already_so():
    shown, weather = await _settled()
    reply, _ = await _chat("やっぱり20日のまま", shown=shown, weather=weather)
    assert "反映します" not in reply


@pytest.mark.asyncio
async def test_staying_at_the_start_time_still_says_the_start_is_already_so():
    reply, _ = await _chat("やっぱり出発は9時のままで")
    assert "出発はすでに9:00" in reply


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["出発は遊佐駅にして", "出発は象潟駅にして昼食を外して"])
async def test_a_departure_station_after_the_departure_word_is_applied_and_said(text):
    reply, _ = await _chat(text)
    assert "出発地" in reply and "反映します" not in reply


@pytest.mark.parametrize("text", ["午前中だけにして、温泉は入りたくない", "午前中だけにして。温泉は好きじゃない"])
def test_a_negated_clause_is_not_read_as_a_wish_for_the_day_shape(text):
    assert day_shape_actions(text, get_planning_data()) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    ["午前中だけにして、温泉は入りたくない", "午前中だけにして温泉を外して", "午前中だけにして、神社は好きじゃない"],
)
async def test_morning_only_is_not_dropped_by_a_second_request_or_a_negation(text):
    _, out = await _edit(text)
    assert (
        out.plan_state.conditions.end_time.value == 780
        and "13:00" in out.change_note
        and "ゆとり" not in out.change_note
    )


@pytest.mark.asyncio
async def test_morning_only_in_english_with_a_negation_ends_at_one():
    _, out = await _edit("Morning only, no hot springs", "en")
    assert out.plan_state.conditions.end_time.value == 780


@pytest.mark.asyncio
async def test_a_named_revert_works_after_a_no_plan_result_too():
    from app.core.settings import Settings
    from app.usecases.chat_turn.context import TurnContext
    from app.usecases.chat_turn.edit_confirm_stages import undo_last

    shown, weather = await _settled()
    empty = shown.model_copy(update={"status": "no_plan", "slots": [], "can_undo": True})
    text = "日付を元に戻して"
    ctx = TurnContext(
        messages=[{"role": "user", "content": text}],
        settings=Settings(intent_llm_enabled=False),
        turn=turn_of(empty, weather, text),
    )
    events = [e async for e in undo_last(ctx)]
    assert [e["event"] for e in events] == ["undo_request", "done"] and events[0]["data"] == {"fields": ["visit_date"]}


@pytest.mark.asyncio
async def test_a_named_revert_of_a_value_the_no_plan_change_did_not_touch_says_so(monkeypatch):
    from app.schemas.plan import PlanAction
    from app.usecases.records import plan_action, turn_prep
    from tests.support.reply_wording_and_companions_support import _no_plan_for_pets
    from tests.support.sheet_actions_and_english_seams_support import _world

    repos, user, conv, settings, _ = await _world(
        monkeypatch, [PlanAction(kind="set_condition", key="has_75plus", value=True)]
    )
    monkeypatch.setattr(plan_action, "build_plan", _no_plan_for_pets)
    from tests.support.shown_plan_support import NOW

    await plan_action.apply_plan_action(
        repos,
        user,
        conv.id,
        PlanAction(kind="set_condition", key="pets", value=True),
        now=NOW,
        settings=settings,
        lang="ja",
    )
    before = len(await repos.list_snapshots(conv.id))
    prep = await turn_prep.prepare_turn(repos, user, conv.id, "日付を元に戻して", NOW)
    with pytest.raises(plan_action.UndoFieldUnchanged):
        await plan_action.undo_in_chat(repos, prep, NOW, settings, ("visit_date",))
    assert len(await repos.list_snapshots(conv.id)) == before
