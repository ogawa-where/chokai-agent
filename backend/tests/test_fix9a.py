"""日付・確認・案のボタンまわりの不具合（clean/fix9a）。"""
import pytest
from edit8_support import base_plan, chat_plan, turn_of
from test_edit7 import plan_of, reply_of

from app.core.settings import Settings
from app.schemas.plan import PlanPayload
from app.usecases.chat_turn.context import TurnContext
from app.usecases.chat_turn.entry import route_turn
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.run.run_plan_day import run_plan_day


def acts_of(p):
    return [(s.activity_id, s.start) for s in p.slots]


async def route_after(shown, weather, text, prev):
    turn = turn_of(shown, weather, text)
    turn.prev_assistant = prev
    ctx = TurnContext(messages=[{'role': 'assistant', 'content': prev}, {'role': 'user', 'content': text}],
                      settings=Settings(intent_llm_enabled=False), turn=turn)
    events = [e async for e in route_turn(ctx)]
    return (events if ctx.answered else None), turn


# ---- H-1: 過ぎた日付の聞き返しは、表示中のプランと日付を変えない ----

@pytest.mark.asyncio
async def test_past_date_question_keeps_the_shown_plan_and_its_date():
    shown, weather = base_plan()
    asked = await chat_plan('12月5日にして', shown, weather)
    assert asked.status == 'ok' and asked.date == shown.date
    assert acts_of(asked) == acts_of(shown)
    assert asked.plan_state.conditions.visit_date.value == shown.plan_state.conditions.visit_date.value
    assert not asked.plan_state.pending_date_choices
    assert '来年の12月5日' in asked.change_note
    labels = [o.label for o in asked.question.options]
    assert any('12月5日' in x for x in labels) and 'このままで' in labels


@pytest.mark.asyncio
async def test_yes_after_the_past_date_question_rebuilds_for_that_date():
    shown, weather = base_plan()
    asked = await chat_plan('12月5日にして', shown, weather)
    events, _ = await route_after(asked, weather, 'はい', asked.change_note)
    assert events is not None
    assert plan_of(events)['date'] == '2027-12-05'


@pytest.mark.asyncio
@pytest.mark.parametrize('text', ['いいえ', 'やっぱりいい'])
async def test_no_after_the_past_date_question_keeps_the_plan_and_date(text):
    shown, weather = base_plan()
    asked = await chat_plan('12月5日にして', shown, weather)
    events, _ = await route_after(asked, weather, text, asked.change_note)
    assert reply_of(events) == 'わかりました。今のプランのままにします。'
    kept = PlanPayload.model_validate(plan_of(events))
    assert kept.status == 'ok' and kept.date == shown.date and acts_of(kept) == acts_of(shown) and kept.question is None


@pytest.mark.asyncio
async def test_another_edit_while_the_date_question_is_pending_works_on_the_shown_plan():
    shown, weather = base_plan()
    asked = await chat_plan('12月5日にして', shown, weather)
    after = await chat_plan('温泉を外して', asked, weather)
    assert after.status == 'ok' and after.date == shown.date
    assert len(after.slots) >= 1


@pytest.mark.asyncio
async def test_yes_after_an_unrelated_turn_does_not_apply_the_pending_date():
    shown, weather = base_plan()
    asked = await chat_plan('12月5日にして', shown, weather)
    events, _ = await route_after(asked, weather, 'はい', '丸池様の駐車場は無料です。')
    assert events is None or plan_of(events) is None or plan_of(events)['date'] != '2027-12-05'


# ---- M-2: 日付を変えて体験が入れ替わったら、何が何に替わったかと理由を言う ----

@pytest.mark.asyncio
@pytest.mark.parametrize('lang', ['ja', 'en'])
async def test_date_change_that_swaps_an_experience_says_what_and_why(lang):
    shown, weather = base_plan()
    text = '12月27日にして' if lang == 'ja' else 'Change the date to Dec 27'
    out = await run_plan_day(PlanDayArgs(date_text='12月27日' if lang == 'ja' else 'Dec 27'), turn_of(shown, weather, text, lang))
    old = {s.activity_id for s in shown.slots if s.activity_id}
    new = {s.activity_id for s in out.slots if s.activity_id}
    assert out.date.isoformat() == '2026-12-27' and old != new
    from app.catalog.activity_store import get_planning_data
    data = get_planning_data()
    for aid in old - new:
        assert data.activities[aid].name(lang) in out.change_note
    for aid in new - old:
        assert data.activities[aid].name(lang) in out.change_note
    assert ('選び直' in out.change_note) if lang == 'ja' else ('chosen again' in out.change_note)


@pytest.mark.asyncio
async def test_date_change_without_a_swap_adds_no_swap_sentence():
    shown, weather = base_plan()
    out = await chat_plan('12月28日にして', shown, weather)
    old = {s.activity_id for s in shown.slots if s.activity_id}
    new = {s.activity_id for s in out.slots if s.activity_id}
    if old == new:
        assert '替え' not in out.change_note


# ---- M-4: 案そのものを戻す頼みに、できないことを正直に言う。天気の更新は頼みへの返事のあとに添える ----

@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang', [
    ('最初の案に戻して', 'ja'), ('最初のプランに戻して', 'ja'), ('案1に戻して', 'ja'), ('前の案に戻したい', 'ja'), ('さっきの案に戻して', 'ja'),
    ('Go back to the first plan', 'en'), ('Revert to proposal 1', 'en'), ('Take me back to the previous proposal', 'en'),
])
async def test_going_back_to_an_earlier_proposal_is_answered_honestly(text, lang):
    from test_edit7 import route
    shown, weather = base_plan()
    events, _ = await route(text, lang, shown, weather)
    assert events is not None, text
    reply = reply_of(events)
    assert 'そのままにしました' not in reply and '天気' not in reply and 'weather' not in reply.lower()
    assert plan_of(events) is None  # プランは変えない・新しい案のカードを出さない
    assert ('できません' in reply and '教えて' in reply) if lang == 'ja' else ("can't" in reply and 'tell me' in reply.lower())


@pytest.mark.asyncio
async def test_restoring_a_removed_experience_still_goes_the_normal_way():
    from test_edit7 import route
    shown, weather = base_plan()
    events, _ = await route('丸池様を外して', 'ja', shown, weather)
    assert events is None or '戻' not in reply_of(events)


@pytest.mark.asyncio
async def test_a_hint_for_the_request_comes_before_the_weather_update_sentence():
    from app.usecases.chat_turn.plan_narration import chat_plan_text
    shown, weather = base_plan()
    turn = turn_of(shown, weather, '泊まりで行きたい')
    out = await run_plan_day(PlanDayArgs(), turn)
    text = chat_plan_text(out, turn, None)
    assert text.startswith('このシステムは日帰りのプランだけを組みます')
    assert '天気の情報が更新されました' in text and text.index('日帰り') < text.index('天気の情報')
