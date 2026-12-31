"""Offline regressions."""

from datetime import datetime
from types import SimpleNamespace

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanState
from app.usecases.answers.catalog_answers import access_answer, seasonal_food_answer
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.chat_turn.graph_state import budget_instruction
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write import experience
from tests.planning.edit.test_planning_edit_engine import DAY as EDIT_DAY
from tests.planning.edit.test_planning_edit_engine import NOW as EDIT_NOW
from tests.planning.edit.test_planning_edit_engine import run, setup
from tests.support.planning_fakes import fair

D = get_planning_data()
NOW = datetime(2026, 11, 9, 10, tzinfo=JST)


def turn(text, shown=None):
    return PlanTurn(user_text=text, now=NOW, plan_payload=shown, weather=fair(NOW.date(), now=NOW))


def test_multiple_municipalities_reach_cards_and_assembly():
    st = apply_args(
        PlanDayArgs(),
        PlanState(intake=True),
        "にかほと遊佐で、明日、車で日帰りのプランを組んで",
        NOW.date(),
        D,
        date_from_text=True,
    ).state
    selected = {"nikaho_north", "kisakata_nakajimadai", "yuza"}
    assert set(st.conditions.areas.value) == selected
    st.asked.append("values")
    cards = experience.payload(st, st.model_copy(deep=True), NOW, fair(st.conditions.visit_date.value, now=NOW), D)
    assert cards and cards.status == "need_experience"
    ids = [o.activity_id for o in cards.question.options if o.activity_id]
    assert ids and all(D.site_of(D.activities[aid]).area in selected for aid in ids)
    st.intake = False
    st.conditions.start_time.value = 540
    st.conditions.start_time.status = "confirmed"
    st.prompted_time = True
    result = plan(st, NOW, fair(st.conditions.visit_date.value, now=NOW), data=D)
    assert result.status == "ok"
    assert all(D.site_of(D.activities[s.activity_id]).area in selected for s in result.slots if s.activity_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("text,areas", [("エリアは外して、どこでもいい", []), ("遊佐エリアだけにして", ["yuza"])])
async def test_shown_area_edits(text, areas):
    shown = run(setup(540))
    shown.plan_state.conditions.areas.value = ["yuza"]
    t = turn(text, shown)
    t.now, t.weather = (
        EDIT_NOW,
        fair(EDIT_DAY, now=EDIT_NOW),
    )  # 表示中のプランの日（10/29）が過ぎていない今（組み直しができる日）で試す。以前は今が 11/9 で、日が過ぎて組めない結果が通っていた
    result = await run_plan_day(PlanDayArgs(), t, Settings())
    assert result is not shown and result.plan_state.conditions.areas.value == areas
    assert result.edit_result["reply"] == result.change_note
    assert ("エリアの指定を外して組み直しました" if not areas else "遊佐") in result.change_note
    assert "この先の案" not in result.change_note
    if areas:
        assert all(D.site_of(D.activities[s.activity_id]).area in areas for s in result.slots if s.activity_id)


@pytest.mark.asyncio
async def test_area_help_bypasses_llm():
    t = turn("エリアってどう選ぶの？")
    events = [
        e
        async for e in stream_chat_turn(
            messages=[{"role": "user", "content": t.user_text}], plan_turn=t, settings=Settings()
        )
    ]
    assert [e["event"] for e in events] == ["token", "done"]
    assert (
        events[0]["data"]["text"]
        == "プランの条件の「エリア」から地図で選べます。「にかほと遊佐で」のように話しかけても絞れます。"
    )


@pytest.mark.parametrize("suffix", ["服装は？", "持ち物は？", "注意することは？", "靴は？", "格好は？", "危険は？"])
def test_preparation_is_not_access(suffix):
    assert access_answer(turn("今の時期に獅子ヶ鼻湿原に行くときの" + suffix), D) is None


@pytest.mark.parametrize("verb", ["行ける？", "見られる？", "やってる？"])
def test_current_visit(verb):
    reply = access_answer(turn("丸池様って今" + verb), D)
    assert reply and "今の時期も行けます" in reply
    assert "資料の季節・道路の判定" not in reply and "出発前" in reply


@pytest.mark.parametrize("city", ["大阪", "名古屋", "福岡"])
def test_unlisted_departures(city):
    reply = access_answer(turn(city + "から行く方法は？"), D)
    assert reply and "羽越本線" in reply and "確認できませんでした" not in reply


def test_food_prefecture_filter():
    akita = seasonal_food_answer(turn("秋田の名物って何？"), D)
    assert "庄内柿" not in akita and "遊佐カレー" not in akita and "確認できませんでした" in akita
    yamagata = seasonal_food_answer(turn("山形の名物って何？"), D)
    assert "庄内柿" in yamagata and "平田赤ねぎ" in yamagata


def test_time_edit_uses_actual_return():
    from app.usecases.planning.core.plan_view import describe_change

    before = run(setup(540))
    after = before.model_copy(deep=True)
    after.plan_state.conditions.end_time.value = 991
    after.return_leg = SimpleNamespace(time="14:50")
    assert describe_change(before, after, D, op="time") == "帰着を 14:50 にしました。"


def test_budget_instruction_hides_internal_limits():
    assert "内部事情は利用者に説明せず" in budget_instruction("ja")
    assert "Do not mention internal search limits or budgets" in budget_instruction("en")


@pytest.mark.asyncio
async def test_same_yuza_itinerary_and_chat_persistence():
    from tests.planning.edit.test_edit_ops import turn as edit_turn

    st = setup(540)
    st.conditions.areas.value = ["yuza"]
    shown = run(st)
    t = edit_turn(shown, "遊佐エリアだけにして")
    events = [
        e
        async for e in stream_chat_turn(
            messages=[{"role": "user", "content": t.user_text}], plan_turn=t, settings=Settings()
        )
    ]
    assert [e["event"] for e in events] == ["plan", "token", "done"]
    assert events[0]["data"]["plan_state"]["conditions"]["areas"]["value"] == ["yuza"]
    assert events[1]["data"]["text"] == "今の行程はもともと遊佐の中です。"


@pytest.mark.asyncio
async def test_initial_chat_keeps_all_municipalities_before_llm(monkeypatch):
    import app.usecases.answers.catalog_answers as catalog

    def answer(t, data):
        assert set(t.current_state().conditions.areas.value) == {"kisakata_nakajimadai", "nikaho_north", "yuza"}
        return "条件を受け取りました。"

    monkeypatch.setattr(catalog, "catalog_answer", answer)
    t = turn("にかほと遊佐で、明日、車で日帰りのプランを組んで")
    events = [
        e
        async for e in stream_chat_turn(
            messages=[{"role": "user", "content": t.user_text}], plan_turn=t, settings=Settings()
        )
    ]
    assert [e["event"] for e in events] == ["token", "done"]


def test_winter_road_closure_still_blocks_access():
    reply = access_answer(turn("鉾立って今行ける？"), D)
    assert reply and "冬期閉鎖" in reply and "今の時期も行けます" not in reply
