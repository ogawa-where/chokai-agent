"""既存の意味を操作の推測で置き換えない。"""

import json
from datetime import date

import pytest

from app.schemas.plan import PlanPayload, PlanState
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.edit_request import PlanEditOp
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.plan_readers import normal_plan_readers, recognized_plan_request
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.planning_fakes import NOW, fair, state


@pytest.mark.parametrize(
    "text",
    [
        "もっと温泉に行きたい",
        "もっと歴史のある所がいい",
        "山登りは嫌です",
        "More hot springs please",
        "More history please",
        "I don't like crowds",
        "午後から出たい",
        "3時間くらいなら歩けます",
        "Actually, let's make it next Sunday",
        "もっと少なくして、ゆっくり過ごしたい",
        "午前にもう1つ入れたい",
        "お昼は九十九島の近くで",
        "午後は温泉だけでいい",
        "add one more stop in the morning",
        "お昼はどこで食べればいい？",
        "Where should we eat lunch?",
        "Why did you choose this plan?",
    ],
)
def test_old_reader_recognizes_regressed_shapes(text):
    turn = PlanTurn(
        plan_payload=PlanPayload(status="ok", plan_state=PlanState()),
        user_text=text,
        now=NOW,
        lang="en" if text.isascii() else "ja",
    )
    assert normal_plan_readers(turn)
    assert recognized_plan_request(turn) == (
        text not in ("お昼はどこで食べればいい？", "Where should we eat lunch?", "Why did you choose this plan?")
    )


@pytest.mark.parametrize(
    "text,lang,field,expected",
    [
        ("もっと温泉に行きたい", "ja", "interest", "onsen"),
        ("More hot springs please", "en", "interest", "onsen"),
        ("もっと歴史のある所がいい", "ja", "interest", "faith_history"),
        ("More history please", "en", "interest", "faith_history"),
        ("山登りは嫌です", "ja", "avoid", "avoid:mountain"),
        ("もっと少なくして、ゆっくり過ごしたい", "ja", "pace", "slow"),
        ("お昼は九十九島の近くで", "ja", "lunch_near", "SITE-0008"),
        ("午後は温泉だけでいい", "ja", "period_tags", {"afternoon": "onsen"}),
        ("午後から出たい", "ja", "start", 780),
    ],
)
@pytest.mark.asyncio
async def test_voluntary_edit_delegates_without_losing_state(text, lang, field, expected):
    from app.usecases.plan_edit_tool import execute_edit
    from app.usecases.tools import ToolContext, use_tool_context

    st = state(date(2027, 5, 15), start_time=540, end_time=1020)
    wx = fair(st.conditions.visit_date.value, now=NOW)
    shown = plan(st, NOW, wx, lang=lang)
    turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=wx, lang=lang)
    with use_tool_context(ToolContext(plan_turn=turn)):
        await execute_edit([{"op": "remove", "target": "1"}])
    p = turn.latest
    assert p is not None
    if field == "interest":
        assert (
            p.plan_state.interests[expected].n
            > shown.plan_state.interests.get(expected, type(p.plan_state.interests[expected])()).n
        )
    elif field == "avoid":
        assert expected in [c.id for c in p.chips]
    elif field == "start":
        assert p.plan_state.conditions.start_time.value == expected
    else:
        assert getattr(p.plan_state.day, field) == expected
    assert p.__pydantic_private__["_edit_tool_log"]["request"]["delegated"] == "plan_day"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("Where should we eat lunch?", "en"),
        ("お昼はどこで食べればいい？", "ja"),
        ("Why did you choose this plan?", "en"),
    ],
)
async def test_voluntary_edit_question_does_not_rebuild(text, lang):
    from app.usecases.plan_edit_tool import execute_edit
    from app.usecases.tools import ToolContext, use_tool_context

    st = state(date(2027, 5, 15), start_time=540)
    wx = fair(st.conditions.visit_date.value, now=NOW)
    shown = plan(st, NOW, wx, lang=lang)
    turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=wx, lang=lang)
    with use_tool_context(ToolContext(plan_turn=turn)):
        summary = json.loads(await execute_edit([{"op": "set_lunch"}]))
    # 「なぜこのプラン？」は表示中のプランから決定的に答える。ほかは要約と検索の指示
    assert summary["status"] == "unchanged" and ("current_plan" in summary or "answer" in summary)
    if lang == "en" and "current_plan" in summary:
        assert "Current plan:" in summary["current_plan"]
    assert not turn.payloads and turn.question


def test_text_ops_win_over_conflicting_model_ops():
    st = state(date(2027, 5, 15), start_time=540)
    wx = fair(st.conditions.visit_date.value, now=NOW)
    shown = plan(st, NOW, wx)
    turn = PlanTurn(plan_payload=shown, user_text="やっぱり10時から", now=NOW, weather=wx)
    p = run_plan_edit([PlanEditOp(op="set_start", time="11:00")], turn)
    assert p.plan_state.conditions.start_time.value == 600


@pytest.mark.asyncio
@pytest.mark.parametrize("text,lang", [("午前にもう1つ入れたい", "ja"), ("add one more stop in the morning", "en")])
async def test_morning_count_stays_in_morning(text, lang):
    from app.catalog.activity_store import get_planning_data
    from app.schemas.plan import Origin

    data = get_planning_data()
    st = state(date(2027, 5, 15), start_time=540, end_time=1020)
    origin = next(o for o in data.origins if o.id == "ORG-0001")
    st.origin = Origin(kind="station", ref=origin.id, label=origin.label, lat=origin.lat, lon=origin.lon)
    st.chosen_values = ["view", "rest"]
    wx = fair(st.conditions.visit_date.value, now=NOW)
    shown = plan(st, NOW, wx, lang=lang)
    before = sum(s.slot == "morning" and bool(s.activity_id) for s in shown.slots)
    turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=wx, lang=lang)
    p = await run_plan_day(PlanDayArgs(), turn)
    old_ids = {s.activity_id for s in shown.slots if s.activity_id}
    new_ids = {s.activity_id for s in p.slots if s.activity_id}
    assert old_ids <= new_ids
    if p.edit_result["changed"]:
        assert p.plan_state.day.counts["morning"] == before + 1
        assert sum(s.slot == "morning" and bool(s.activity_id) for s in p.slots) > before
    else:
        assert p.question and "9:00" in p.change_note


@pytest.mark.asyncio
async def test_new_ambiguous_date_is_not_a_start_time():
    from app.usecases.plan_edit_tool import execute_edit
    from app.usecases.tools import ToolContext, use_tool_context

    # 日曜までは5日。next Sunday は今度か翌週かを尋ねる。
    now = NOW.replace(year=2026, month=10, day=27)
    st = state(date(2026, 10, 29), start_time=540)
    wx = fair(st.conditions.visit_date.value, now=now)
    shown = plan(st, now, wx, lang="en")
    turn = PlanTurn(plan_payload=shown, user_text="Actually, let's make it next Sunday", now=now, weather=wx, lang="en")
    with use_tool_context(ToolContext(plan_turn=turn)):
        await execute_edit([{"op": "set_start", "time": "next Sunday"}])
    # 表示中のプランがあるので、プランと日付はそのまま、二つの候補は問いとして出すだけ
    assert turn.latest.status == "ok" and turn.latest.date == date(2026, 10, 29)
    assert len([o for o in turn.latest.question.options if o.action.kind == "set_condition"]) == 2
    assert "Do you mean" in turn.latest.change_note
