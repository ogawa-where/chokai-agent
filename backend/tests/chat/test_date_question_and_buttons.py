"""日付・確認・案のボタンまわりの不具合の回帰"""

import pytest

from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import route_turn
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.planning.edit.test_plan_edit_misreads_and_lunch_place import plan_of, reply_of
from tests.support.shown_plan_support import base_plan, chat_plan, turn_of


def acts_of(p):
    return [(s.activity_id, s.start) for s in p.slots]


async def route_after(shown, weather, text, prev):
    turn = turn_of(shown, weather, text)
    turn.prev_assistant = prev
    ctx = TurnContext(
        messages=[{"role": "assistant", "content": prev}, {"role": "user", "content": text}],
        settings=Settings(intent_llm_enabled=False),
        turn=turn,
    )
    events = [e async for e in route_turn(ctx)]
    return (events if ctx.answered else None), turn


# 過ぎた日付の聞き返しは、表示中のプランと日付を変えない


@pytest.mark.asyncio
async def test_past_date_question_keeps_the_shown_plan_and_its_date():
    shown, weather = base_plan()
    asked = await chat_plan("12月5日にして", shown, weather)
    assert asked.status == "ok" and asked.date == shown.date
    assert acts_of(asked) == acts_of(shown)
    assert asked.plan_state.conditions.visit_date.value == shown.plan_state.conditions.visit_date.value
    assert not asked.plan_state.pending_date_choices
    assert "来年の12月5日" in asked.change_note
    labels = [o.label for o in asked.question.options]
    assert any("12月5日" in x for x in labels) and "このままで" in labels


@pytest.mark.asyncio
async def test_yes_after_the_past_date_question_rebuilds_for_that_date():
    shown, weather = base_plan()
    asked = await chat_plan("12月5日にして", shown, weather)
    events, _ = await route_after(asked, weather, "はい", asked.change_note)
    assert events is not None
    assert plan_of(events)["date"] == "2027-12-05"


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["いいえ", "やっぱりいい"])
async def test_no_after_the_past_date_question_keeps_the_plan_and_date(text):
    shown, weather = base_plan()
    asked = await chat_plan("12月5日にして", shown, weather)
    events, _ = await route_after(asked, weather, text, asked.change_note)
    assert reply_of(events) == "わかりました。今のプランのままにします。"
    kept = PlanPayload.model_validate(plan_of(events))
    assert kept.status == "ok" and kept.date == shown.date and acts_of(kept) == acts_of(shown) and kept.question is None


@pytest.mark.asyncio
async def test_another_edit_while_the_date_question_is_pending_works_on_the_shown_plan():
    shown, weather = base_plan()
    asked = await chat_plan("12月5日にして", shown, weather)
    after = await chat_plan("温泉を外して", asked, weather)
    assert after.status == "ok" and after.date == shown.date
    assert len(after.slots) >= 1


@pytest.mark.asyncio
async def test_yes_after_an_unrelated_turn_does_not_apply_the_pending_date():
    shown, weather = base_plan()
    asked = await chat_plan("12月5日にして", shown, weather)
    events, _ = await route_after(asked, weather, "はい", "丸池様の駐車場は無料です。")
    assert events is None or plan_of(events) is None or plan_of(events)["date"] != "2027-12-05"


# 日付を変えて体験が入れ替わったら、何が何に替わったかと理由を言う


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["ja", "en"])
async def test_date_change_that_swaps_an_experience_says_what_and_why(lang):
    shown, weather = base_plan()
    text = "12月27日にして" if lang == "ja" else "Change the date to Dec 27"
    out = await run_plan_day(
        PlanDayArgs(date_text="12月27日" if lang == "ja" else "Dec 27"), turn_of(shown, weather, text, lang)
    )
    old = {s.activity_id for s in shown.slots if s.activity_id}
    new = {s.activity_id for s in out.slots if s.activity_id}
    assert out.date.isoformat() == "2026-12-27" and old != new
    from app.catalog.activity_store import get_planning_data

    data = get_planning_data()
    for aid in old - new:
        assert data.activities[aid].name(lang) in out.change_note
    for aid in new - old:
        assert data.activities[aid].name(lang) in out.change_note
    assert ("選び直" in out.change_note) if lang == "ja" else ("chosen again" in out.change_note)


@pytest.mark.asyncio
async def test_date_change_without_a_swap_adds_no_swap_sentence():
    shown, weather = base_plan()
    out = await chat_plan("12月28日にして", shown, weather)
    old = {s.activity_id for s in shown.slots if s.activity_id}
    new = {s.activity_id for s in out.slots if s.activity_id}
    if old == new:
        assert "替え" not in out.change_note


# 案そのものを戻す頼みに、できないことを正直に言う。天気の更新は頼みへの返事のあとに添える


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang",
    [
        ("最初の案に戻して", "ja"),
        ("最初のプランに戻して", "ja"),
        ("案1に戻して", "ja"),
        ("Go back to the first plan", "en"),
        ("Revert to proposal 1", "en"),
    ],
)
async def test_going_back_to_an_earlier_proposal_is_answered_honestly(text, lang):
    from tests.planning.edit.test_plan_edit_misreads_and_lunch_place import route

    shown, weather = base_plan()
    events, _ = await route(text, lang, shown, weather)
    assert events is not None, text
    reply = reply_of(events)
    assert "そのままにしました" not in reply and "天気" not in reply and "weather" not in reply.lower()
    assert plan_of(events) is None  # プランは変えない・新しい案のカードを出さない
    assert (
        ("できません" in reply and "教えて" in reply)
        if lang == "ja"
        else ("can't" in reply and "tell me" in reply.lower())
    )


@pytest.mark.asyncio
async def test_restoring_a_removed_experience_still_goes_the_normal_way():
    from tests.planning.edit.test_plan_edit_misreads_and_lunch_place import route

    shown, weather = base_plan()
    events, _ = await route("丸池様を外して", "ja", shown, weather)
    assert events is None or "戻" not in reply_of(events)


@pytest.mark.asyncio
async def test_a_hint_for_the_request_comes_before_the_weather_update_sentence():
    from app.usecases.chat_turn.plan_narration import chat_plan_text

    shown, weather = base_plan()
    turn = turn_of(shown, weather, "泊まりで行きたい")
    out = await run_plan_day(PlanDayArgs(), turn)
    text = chat_plan_text(out, turn, None)
    assert text.startswith("このシステムは日帰りのプランだけを組みます")
    assert "天気の情報が更新されました" in text and text.index("日帰り") < text.index("天気の情報")


# 「延ばす」ボタン: 押したら、その案どおりに延ばして入れる


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["もう少し詰め込みたい", "もう1つ足して"])
async def test_extend_button_applies_the_offered_extension(text):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.core.turn_args import EditSpec
    from app.usecases.planning.run.plan_edit import run_edit
    from tests.support.shown_plan_support import NOW

    shown, weather = base_plan()
    offered = await chat_plan(text, shown, weather)
    option = next(
        (
            o
            for o in (offered.question.options if offered.question else [])
            if o.action.kind == "edit" and EditSpec.loads(o.action.value).op == "extend"
        ),
        None,
    )
    assert option is not None, offered.change_note
    spec = EditSpec.loads(option.action.value)
    outcome = run_edit(spec, shown.plan_state, shown, NOW, weather, get_planning_data(), "ja")
    after = outcome.payload
    assert outcome.status == "applied" and after.status == "ok", after.change_note
    assert set(spec.keep) <= {s.activity_id for s in after.slots if s.activity_id}
    assert after.return_leg is not None and after.return_leg.time
    assert after.question is None


# H-1 の続き: プランが無いとき、外した・入れたと言わない


def _no_plan_turn(text, lang="ja", status="need_date"):
    shown, weather = base_plan()
    asked = shown.model_copy(deep=True)
    asked.status, asked.slots, asked.date = status, [], None
    return asked, weather


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,lang", [("温泉を外して", "ja"), ("丸池様はいらない", "ja"), ("Remove the hot spring", "en")]
)
async def test_removing_something_without_a_plan_does_not_say_it_was_removed(text, lang):
    asked, weather = _no_plan_turn(text, lang)
    turn = turn_of(asked, weather, text, lang)
    ctx = TurnContext(
        messages=[{"role": "user", "content": text}], settings=Settings(intent_llm_enabled=False), turn=turn
    )
    events = [e async for e in route_turn(ctx)]
    assert ctx.answered
    reply = reply_of(events)
    assert "外しました" not in reply and "removed" not in reply.lower()
    assert ("まだプランが組めていない" in reply) if lang == "ja" else ("no plan yet" in reply.lower())
    assert plan_of(events) is None  # 日付の問いはそのまま残る（新しいカードは出さない）


# 先頭の体験を外して朝が空いたら、黙って長い自由時間を置かず、返答で言う


def _edit_reply(shown, weather, text, ops, lang="ja"):
    from app.usecases.planning.run.plan_edit import run_plan_edit

    turn = turn_of(shown, weather, text, lang)
    result = run_plan_edit(ops, turn)
    return result, turn


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_removing_the_first_stop_that_leaves_the_morning_empty_says_so(lang):
    from app.usecases.planning.read.edit_request import PlanEditOp

    shown, weather = base_plan()
    early, _ = _edit_reply(shown, weather, "出発を1時間早めて", [PlanEditOp(op="set_start", time="8:00")], lang)
    result, _ = _edit_reply(early, weather, "丸池様を外して", [PlanEditOp(op="remove", target="ACT-0214")], lang)
    free = next(s for s in result.slots if s.kind == "free")
    assert result.slots[0] is free and (free.start, free.end) == ("8:10", "10:00")
    assert result.departure.time == "8:00"  # 利用者が決めた出発は勝手に変えない
    note = result.change_note
    assert "8:10" in note and "10:00" in note
    assert ("自由" in note or "空き" in note) if lang == "ja" else ("free" in note.lower())
    assert "9:50" in note  # 出発を遅らせる案（8:00 + 1時間50分）


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_an_earlier_departure_that_creates_free_time_says_so(lang):
    from app.usecases.planning.read.edit_request import PlanEditOp

    shown, weather = base_plan()
    result, _ = _edit_reply(shown, weather, "出発を1時間早めて", [PlanEditOp(op="set_start", time="8:00")], lang)
    free = next(s for s in result.slots if s.kind == "free")
    assert "8:50" in result.change_note and "9:50" in result.change_note
    assert result.departure.time == "8:00" and free.start == "8:50"


def test_no_gap_sentence_when_no_long_free_time_appears():
    from app.usecases.planning.read.edit_request import PlanEditOp

    shown, weather = base_plan()
    result, _ = _edit_reply(shown, weather, "丸池様を外して", [PlanEditOp(op="remove", target="ACT-0214")])
    assert not any(s.kind == "free" for s in result.slots)
    assert "空き" not in result.change_note and "自由" not in result.change_note
