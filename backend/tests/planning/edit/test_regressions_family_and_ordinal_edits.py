"""実発話の回帰（LLM・ネットワークなし）。"""

from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanState
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.dates import JST, parse_time_text, sun_times
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.edit_parse import EditContext, explicit_operation, parse_edit
from app.usecases.planning.run.run_plan_day import answer_pending_intake
from app.usecases.planning.write.answer_text import kept_reason
from app.usecases.planning.write.condition_text import condition_reply_text, natural_condition_note
from tests.support.regressions_real_utterances_support import answer, shown_plan

NOW = datetime(2026, 11, 8, 12, tzinfo=JST)


@pytest.mark.asyncio
async def test_family_preserves_other_conditions_and_asks_children():
    text = "明後日、家族4人で、車で、のんびり過ごしたい"
    payload = await answer_pending_intake(PlanTurn(user_text=text, now=NOW), Settings())
    c = payload.plan_state.conditions
    assert c.party_size.value == 4 and c.youngest.status != "confirmed"
    assert c.visit_date.value == date(2026, 11, 10) and c.has_car.value
    assert payload.question.key == "party"
    assert "大人4人" not in payload.question.text
    args = PlanDayArgs(youngest={"value": "none", "evidence": "家族4人"})
    result = apply_args(args, PlanState(intake=True), text, NOW.date(), get_planning_data())
    assert result.state.conditions.youngest.status != "confirmed"


def test_senior_and_effort_unchanged_reply():
    previous = shown_plan()
    payload = previous.model_copy(deep=True)
    payload.plan_state.conditions.has_75plus.value = True
    payload.plan_state.conditions.effort.value = "easy"
    payload.change_note = "体力の目安を「らく」にしました（プランは変わりませんでした）"
    expected = "ご高齢の方とご一緒ですね。今の体験はどれも無理のない範囲なので、プランはそのままです。"
    assert condition_reply_text(payload, previous, keys=["has_75plus", "effort"]) == expected
    assert kept_reason("体力の目安を「らく」にしました", payload) == expected
    note = natural_condition_note(payload, previous, {"has_75plus": True, "effort": "easy"}, get_planning_data())
    assert note == expected


@pytest.mark.parametrize("text", ["2番目を別のにして", "2番目を替えて", "2番目を別のに"])
def test_ordinal_replace(text):
    ctx = EditContext(shown_ids=["ACT-0214", "ACT-0903"], shown_titles={})
    assert explicit_operation(text)
    edit = parse_edit(text, ctx, get_planning_data())
    assert edit.op == "replace" and edit.target == "ACT-0903"


def test_afternoon_two_hours():
    text = "明日の午後だけ空いてる。2時間くらい"
    assert parse_time_text(text, sun_times(NOW.date())) == (780, 900)
    result = apply_args(
        PlanDayArgs(), PlanState(intake=True), text, NOW.date(), get_planning_data(), time_from_text=True
    )
    assert result.state.conditions.start_time.value == 780
    assert result.state.conditions.end_time.value == 900


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,words",
    [
        ("元滝って今行ける？", ["資料", "当日"]),
        ("車椅子でも行ける場所は？", ["一部対応", "確認"]),
        ("犬連れでも行けるとこある？", ["リード必須", "同伴不可"]),
        (
            "東京から行くにはどうしたらいい？",
            ["新幹線", "空港", "羽越本線", "日帰りプランの出発地は鳥海山周辺から選べます"],
        ),
        ("What is there to do on a rainy day?", ["Indoor options", "Please check"]),
    ],
)
async def test_catalog_without_intake(text, words):
    result, events = await answer(text, PlanTurn(now=NOW, lang="en" if text.startswith("What") else "ja"))
    assert all(w in result for w in words)
    assert [e["event"] for e in events] == ["token", "done"]
    if "車椅子" in text:
        assert 3 <= sum(line.startswith("・") for line in result.splitlines()) <= 4


def test_single_proposal_comparison():
    from app.usecases.proposals import comparison_answer

    result = comparison_answer("前の案と比べて", [{"proposal_no": 1}], 1)
    assert result == "比べられる案はまだ 1 つです。「別の案」と言うと、もう 1 つ作れます。"


@pytest.mark.asyncio
async def test_family_stream_does_not_assume_adults():
    text, events = await answer("明後日、家族4人で、車で、のんびり過ごしたい", PlanTurn(now=NOW))
    assert "大人4人" not in text
    assert "お子さん" in text or "子ども" in text
    payload = next(e["data"] for e in events if e["event"] == "plan")
    assert payload["plan_state"]["conditions"]["party_size"]["value"] == 4


def test_named_season_answer_is_data_driven():
    from app.usecases.answers.catalog_answers import access_answer

    data = get_planning_data()
    from app.usecases.planning.core.gates import season_check

    for month in (1, 11):
        now = NOW.replace(month=month)
        result = access_answer(PlanTurn(user_text="元滝って今行ける？", now=now), data)
        status, _ = season_check(data.activities["ACT-0106"], now.date())
        assert ("候補にできます" in result) == (status == "ok")


def test_unchanged_conditions_say_kept_once():
    previous = shown_plan()
    payload = previous.model_copy(deep=True)
    payload.change_note = "車なしにしました（プランは変わりませんでした）"
    result = condition_reply_text(payload, previous, keys=["has_car", "start_time", "end_time"])
    assert result.count("プランはそのまま") == 1
    assert result.count("新しい時間に収まります") == 1
    assert "組み直しました" not in result
