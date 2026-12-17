"""通し確認のあとの粗（clean/fix10）。1: 表示中のプランがあるあいだ、聞き返しでプランを消さない。"""
from datetime import date, datetime

import pytest
from edit8_support import JST, NOW, base_plan, chat_plan, turn_of
from planning_fakes import fair
from test_edit7 import plan_of, reply_of

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanPayload
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day


def acts_of(p):
    return [(s.activity_id, s.start) for s in p.slots]


def assert_kept(asked, shown):
    assert asked.status == 'ok' and asked.date == shown.date and acts_of(asked) == acts_of(shown)
    assert asked.plan_state.conditions.visit_date.value == shown.plan_state.conditions.visit_date.value


# ---- 1: 幅のある期間・出発時刻・今日の時間切れ・閉じた出発地の聞き返し ----

@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang', [('1月中旬にしたい', 'ja'), ('来月にして', 'ja'), ('再来月にして', 'ja'), ('Make it mid January', 'en'), ('Next month please', 'en')])
async def test_a_period_for_the_date_asks_which_day_and_keeps_the_shown_plan(text, lang):
    shown, weather = base_plan()
    asked = await chat_plan(text, shown, weather, lang)
    assert_kept(asked, shown)
    q = asked.question
    assert q is not None and q.key == 'visit_date' and q.kind == 'edit'
    dated = [o for o in q.options if o.action.kind == 'set_condition']
    assert 1 <= len(dated) <= 4 and all(o.action.key == 'visit_date' for o in dated)
    assert any(o.action.kind == 'skip_question' for o in q.options)
    assert asked.change_note and ('Which day' in asked.change_note if lang == 'en' else 'どの日' in asked.change_note)


@pytest.mark.asyncio
async def test_choosing_a_day_of_the_period_rebuilds_for_that_day():
    shown, weather = base_plan()
    asked = await chat_plan('1月中旬にしたい', shown, weather)
    pick = next(o for o in asked.question.options if o.action.kind == 'set_condition')
    out = plan(asked.plan_state.model_copy(deep=True), NOW, weather, pick.action, data=get_planning_data(), lang='ja')
    assert out.status == 'ok' and out.date.isoformat() == pick.action.value


@pytest.mark.asyncio
async def test_a_day_typed_after_the_period_question_rebuilds_for_that_day():
    shown, weather = base_plan()
    asked = await chat_plan('1月中旬にしたい', shown, weather)
    out = await run_plan_day(PlanDayArgs(date_text='1月16日'), turn_of(asked, weather, '1月16日で'))
    assert out.status == 'ok' and out.date.isoformat() == '2027-01-16'


@pytest.mark.asyncio
@pytest.mark.parametrize('text', ['いいえ', 'このままで'])
async def test_declining_the_period_question_keeps_the_plan(text):
    from test_fix9a import route_after
    shown, weather = base_plan()
    asked = await chat_plan('1月中旬にしたい', shown, weather)
    events, _ = await route_after(asked, weather, text, asked.change_note)
    assert reply_of(events) == 'わかりました。今のプランのままにします。'
    kept = PlanPayload.model_validate(plan_of(events))
    assert_kept(kept, shown)


@pytest.mark.asyncio
async def test_another_edit_while_the_period_question_is_pending_works_on_the_shown_plan():
    shown, weather = base_plan()
    asked = await chat_plan('1月中旬にしたい', shown, weather)
    after = await chat_plan('温泉を外して', asked, weather)
    assert after.status == 'ok' and after.date == shown.date and after.slots


@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang', [('明日にして', 'ja'), ('Make it tomorrow', 'en')])
async def test_moving_to_tomorrow_does_not_blank_the_plan_to_ask_the_departure_time(text, lang):
    shown, weather = base_plan()
    out = await chat_plan(text, shown, weather, lang)
    assert out.status == 'ok' and out.slots and out.date.isoformat() == '2026-12-19'


@pytest.mark.asyncio
async def test_moving_to_today_after_the_day_is_over_keeps_the_plan_and_says_so():
    shown, _ = base_plan()
    now = datetime(2026, 12, 18, 20, tzinfo=JST)
    turn = PlanTurn(plan_state=shown.plan_state, plan_payload=shown.model_copy(deep=True), user_text='今日にして', now=now, weather=fair(date(2026, 12, 26), now=now), lang='ja')
    out = await run_plan_day(PlanDayArgs(), turn)
    assert_kept(out, shown)
    assert '今日の行程の時間は過ぎています' in out.change_note
    assert out.question is not None


@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang', [('鉾立から行きます', 'ja'), ('Start from Hokodate', 'en')])
async def test_a_closed_origin_keeps_the_shown_plan_and_asks_for_another(text, lang):
    shown, weather = base_plan()
    out = await chat_plan(text, shown, weather, lang)
    assert_kept(out, shown)
    assert out.question is not None and out.question.key == 'origin' and out.question.options
    assert out.plan_state.origin == shown.plan_state.origin
