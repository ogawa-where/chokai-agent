"""同じ表で条件の表明を読む。"""

import asyncio

import pytest

from app.usecases.planning.apply.condition_phrases import PHRASES, condition_only, read_conditions
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.planning_fakes import NOW, fair, state


@pytest.mark.parametrize(
    "text,key,value",
    [
        ("体力に自信がないです。", "effort", "easy"),
        ("体力はある", "effort", "hard"),
        ("疲れない", "effort", "easy"),
        ("自信はない", "effort", "easy"),
        ("ふつうで", "effort", "normal"),
        ("車がなくて子どもと一緒", "has_car", False),
        ("車がなくて子どもと一緒", "youngest", "elementary_low"),
        ("家族4人", "party_size", 4),
        ("夫婦", "party_size", 2),
        ("幼児と一緒", "youngest", "preschool"),
        ("小学生", "youngest", "elementary_low"),
        ("祖父母", "has_75plus", True),
        ("車いす", "wheelchair", True),
        ("犬と一緒", "pets", True),
        ("屋内で", "weather_mode", "rain"),
        ("not confident", "effort", "easy"),
        ("I can walk a lot", "effort", "hard"),
        ("without a car", "has_car", False),
        ("レンタカー", "has_car", True),
    ],
)
def test_phrases(text, key, value):
    assert read_conditions(text)[key] == value


@pytest.mark.parametrize("text", ["体力はあるじゃなくて自信はない", "体力に自信があるではなく体力がない"])
def test_correction(text):
    assert read_conditions(text)["effort"] == "easy"


@pytest.mark.parametrize("text", ["疲れやすいではない", "activeじゃない", "車いすは不要"])
def test_negation(text):
    assert not any(v is True or k == "effort" for k, v in read_conditions(text).items())


def test_multiple():
    assert read_conditions("車がなくて子どもと一緒") == {"has_car": False, "youngest": "elementary_low"}


def test_route():
    assert condition_only("体力に自信がないです。")
    assert not condition_only("体力に自信がないので土田牧場は外して")
    assert not condition_only("土田牧場を外して")


def shown_turn(text):
    day = NOW.date()
    weather = fair(day)
    shown = plan(state(day, effort="normal", has_car=True), NOW, weather)
    assert shown.status == "ok"
    return PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=weather)


def test_real_phrase_rebuilds():
    turn = shown_turn("体力に自信がないです。")
    result = asyncio.run(run_plan_day(PlanDayArgs(), turn))
    assert result.plan_state.conditions.effort.value == "easy"
    assert not result.edit_result


def test_combined_remove():
    from app.usecases.planning.read.edit_request import PlanEditOp
    from app.usecases.planning.run.plan_edit import run_plan_edit

    turn = shown_turn("")
    slot = next(s for s in turn.plan_payload.slots if s.activity_id)
    turn.user_text = f"体力に自信がないので{slot.title}は外して"
    result = run_plan_edit([PlanEditOp(op="remove", target=slot.activity_id)], turn)
    assert result.plan_state.conditions.effort.value == "easy"
    assert slot.activity_id not in [s.activity_id for s in result.slots]


def test_intake_reader():
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.apply.intake_answer import fully_read

    assert fully_read("体力に自信がないです。", NOW.date(), get_planning_data(), "ja")


def test_change_note():
    turn = shown_turn("体力に自信がないです。")
    result = asyncio.run(run_plan_day(PlanDayArgs(), turn))
    assert "体力を「らく」にしました" in result.change_note


@pytest.mark.parametrize(
    "text,key,value",
    [
        *[
            (x, "effort", "easy")
            for x in [
                "体力がない",
                "疲れやすい",
                "あまり歩けない",
                "歩くのは苦手",
                "ゆるめ",
                "無理なく",
                "年配なので",
                "膝が悪い",
                "easy",
                "can't walk much",
            ]
        ],
        *[(x, "effort", "hard") for x in ["体力に自信がある", "もっと歩きたい", "しっかり歩く", "登りたい", "active"]],
        ("普通に", "effort", "normal"),
        *[
            (x, "has_car", False)
            for x in ["車がない", "車なし", "電車で", "バスで", "免許がない", "公共交通", "by train"]
        ],
        *[(x, "has_car", True) for x in ["車で行く", "車あり"]],
        ("赤ちゃん", "youngest", "preschool"),
        ("ひとり", "party_size", 1),
        ("二人", "party_size", 2),
        ("高齢の親", "has_75plus", True),
        ("75歳以上", "has_75plus", True),
        ("ペット", "pets", True),
        ("雨でも", "weather_mode", "rain"),
        ("雨天", "weather_mode", "rain"),
    ],
)
def test_phrase_examples(text, key, value):
    assert read_conditions(text)[key] == value


@pytest.mark.asyncio
async def test_model_remove_is_delegated():
    from app.usecases.plan_edit_tool import execute_edit
    from app.usecases.tools import ToolContext, use_tool_context

    turn = shown_turn("体力に自信がないです。")
    target = next(s.activity_id for s in turn.plan_payload.slots if s.activity_id)
    with use_tool_context(ToolContext(plan_turn=turn)):
        await execute_edit([{"op": "remove", "target": target}])
    assert turn.latest.plan_state.conditions.effort.value == "easy"
    assert turn.latest.__pydantic_private__["_edit_tool_log"]["request"]["delegated"] == "plan_day"


def test_named_activity_keeps_edit():
    from app.usecases.planning.read.edit_request import PlanEditOp
    from app.usecases.planning.run.plan_edit import run_plan_edit

    turn = shown_turn("")
    slot = next(s for s in turn.plan_payload.slots if s.activity_id)
    turn.user_text = slot.title + "は外して"
    result = run_plan_edit([PlanEditOp(op="remove", target=slot.activity_id)], turn)
    assert result.plan_state.conditions.effort.value == "normal"
    assert slot.activity_id not in [s.activity_id for s in result.slots]


def test_existing_date_time_readers():
    from datetime import timedelta

    values = read_conditions("明日10時から15時まで", NOW.date())
    assert values["visit_date"] == (NOW.date() + timedelta(days=1)).isoformat()
    assert values["start_time"] == 600
    assert values["end_time"] == 900


def test_combined_child_and_edit_through_plan_day():
    turn = shown_turn("")
    slot = next(s for s in turn.plan_payload.slots if s.activity_id)
    turn.user_text = f"幼児と一緒なので{slot.title}は外して"
    result = asyncio.run(run_plan_day(PlanDayArgs(), turn))
    assert result.plan_state.conditions.youngest.value == "preschool"
    assert slot.activity_id not in [s.activity_id for s in result.slots]


@pytest.mark.parametrize(
    "text,expected", [("車がないです", "移動の時間に収まります"), ("子ども連れです", "年齢の条件に収まります")]
)
def test_condition_change_note(text, expected):
    turn = shown_turn(text)
    result = asyncio.run(run_plan_day(PlanDayArgs(), turn))
    assert expected in result.change_note


@pytest.mark.parametrize(
    "text",
    [
        "帰りに温泉よりたい",
        "もっと温泉に行きたい",
        "やっぱり10時から",
        "We'll be back by 4 pm",
        "帰りの電車は16時台がいいです",
        "Return train at 4 pm",
        "やっぱり10月25日にする",
        "お昼は地元の料理がいい",
        "I'd like local food for lunch",
        "体力に自信がないので土田牧場に行きたい",
        "体力に自信がない海",
    ],
)
def test_existing_routes_take_priority(text):
    assert not condition_only(text, NOW.date())


@pytest.mark.parametrize(
    "text",
    [
        "車いすは使いません",
        "車いすは使っていない",
        "車いすは使ってはいない",
    ],
)
def test_safety_negation_keeps_existing_value(text):
    assert read_conditions(text)["wheelchair"] is False


@pytest.mark.parametrize("text", ["友達3人", "子ども 2人と", "子ども二人と"])
def test_companions_do_not_override_party_size(text):
    assert "party_size" not in read_conditions(text)
