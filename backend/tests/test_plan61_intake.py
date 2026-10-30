"""計画61：自由文・聞き返し・おまかせの回帰試験。"""
import asyncio
from datetime import date, datetime

import pytest
from app.core.settings import Settings
from app.crud.activity_store import get_planning_data
from app.schemas.plan import PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.usecases import plan_day as p
from app.usecases.pending_reply import (clarification_payload, omakase_reply, omakase_action,
                                       pending_plan_allowed, plan_intent)
from app.usecases.planning.dates import JST, parse_time_text, sun_times
from app.usecases.planning.origin import resolve_place, stated_origin
from planning_fakes import fair

DATA = get_planning_data()
DAY = date(2026, 10, 31)
NOW = datetime(2026, 10, 30, 8, tzinfo=JST)


def card(key):
    return PlanPayload(status={'visit_date':'need_date', 'start_time':'need_time'}.get(key, 'need_question'),
        plan_state=PlanState(intake=True), question=Question(key=key, text='元の問い？', options=[
            QuestionOption(label='選択', action=PlanAction(kind='set_condition', key='values', value='view')),
            QuestionOption(label='おまかせ', skip=True, action=PlanAction(kind='skip_question', key='values'))]))


@pytest.mark.parametrize('text', ['象潟駅から', '酒田駅から', '酒田駅発', '酒田駅より', 'From Sakata Station'])
def test_origin_suffix(text):
    assert resolve_place(text, DATA) is not None


@pytest.mark.parametrize('text', ['象潟駅から', '酒田駅から', '明日、大人2人、車で、象潟駅から。', 'From Sakata Station'])
def test_stated_origin(text):
    assert stated_origin(text, DATA) is not None


def test_approximate_end_time():
    assert parse_time_text('10時から3時くらいまで', sun_times(DAY)) == (600, 900)


@pytest.mark.parametrize('text,value', [('小学校1年生です','elementary_low'), ('小1','elementary_low'),
    ('1年生','elementary_low'), ('小学四年生','elementary_high'), ('年長','preschool'),
    ('3歳','preschool'), ('中学生','junior_high_plus')])
def test_child_grade(text, value):
    result = p.apply_args(p.PlanDayArgs(), PlanState(intake=True), text, DAY, DATA)
    assert result.state.conditions.youngest.value == value
    assert result.state.conditions.youngest.status == 'confirmed'


@pytest.mark.parametrize('key', ['values','experience','party','youngest','has_car','origin','stay',
    'start_time','visit_date','start_past','effort','peak','rain','weather_mode','booking','bear',
    'avoid_previous','repeat','walk','lunch','interest','focus','peak_first','end_time'])
@pytest.mark.parametrize('lang,text', [('ja','どういう意味？'), ('en','What do you mean?')])
def test_explanation_keeps_card(key, lang, text):
    shown = card(key)
    result = clarification_payload(shown, text, lang)
    assert result is not None
    assert result.question.options == shown.question.options
    assert result.question.key == key
    assert result.question.text.endswith('元の問い？')
    assert shown.question.lead == ''


@pytest.mark.parametrize('text', ['はい','うん','OK','yes','sure','Preferences??','希望？','？？','why','what does that change'])
def test_nonanswer_keeps_card(text):
    assert clarification_payload(card('values'), text, 'en' if text.isascii() else 'ja')


def test_yes_no_stays_answer():
    assert clarification_payload(card('has_car'), 'はい', 'ja') is None
    assert clarification_payload(card('rain'), 'yes', 'en') is None


@pytest.mark.parametrize('text', ['わからない','分からない','どれでも','なんでも','任せる','お任せ',
    'おすすめで','おすすめでお願いしたい．','決めて','特にない', "I don't know", 'not sure','no idea',
    'anything','whatever','you decide','up to you','surprise me','Just recommend something.'])
def test_omakase(text):
    assert omakase_reply(text)
    assert omakase_action(card('values')).kind == 'skip_question'


def test_skip_is_separate():
    assert not omakase_reply('決めずに進める')
    assert not omakase_reply('skip for now')


@pytest.mark.parametrize('text', ['なんかいい感じのとこない？','おすすめある？','どこがいい？','何がおすすめ？',
    'any good spots?', 'what do you recommend?'])
def test_recommendation_is_plan(text):
    assert plan_intent(text, DAY)


@pytest.mark.parametrize('text', ['雨が心配','大人3人です','やっぱり車なしで','酒田駅から'])
def test_other_condition_is_plan(text):
    assert pending_plan_allowed(card('start_time'), text, 'ja', DAY, DATA)


@pytest.mark.parametrize('text', ['紅葉を見たい','元滝伏流水に行きたい','温泉だけ入りたい'])
def test_topic_does_not_become_value(text):
    args = p.PlanDayArgs(values=[dict(value='view', evidence=text, direction='like')])
    result = p.apply_args(args, PlanState(intake=True), text, DAY, DATA)
    assert 'view' not in result.state.chosen_values


def test_first_ack_preserves_conditions():
    async def run():
        turn = p.PlanTurn(plan_state=PlanState(intake=True), user_text='明日、元滝伏流水を中心に日帰りプランを作って。大人2人、車で、象潟駅から。', now=NOW, weather=fair(DAY))
        result = await p.run_plan_day(p.PlanDayArgs(), turn, Settings(question_writer=False))
        text = result.question.text
        assert '大人2人' in text and '車' in text and '元滝伏流水' in text
        assert result.plan_state.origin is not None
        assert result.question.key not in ('party','has_car','origin','visit_date')
    asyncio.run(run())


@pytest.mark.parametrize('lang,text', [('ja','はい'), ('en','Preferences??')])
def test_clarification_does_not_call_model(lang, text):
    from app.usecases.chat_turn import stream_chat_turn
    async def run():
        turn = p.PlanTurn(plan_payload=card('values'), user_text=text, now=NOW, weather=fair(DAY), lang=lang)
        events = [e async for e in stream_chat_turn([], plan_turn=turn, llm=object(), settings=Settings(question_writer=False))]
        assert [e['event'] for e in events] == ['token','done']
        assert turn.latest.question.key == 'values'
        assert events[-1]['data']['tool_calls'] == 0
    asyncio.run(run())


def test_date_omakase_uses_first_available_date():
    from app.schemas.plan import DateChip
    async def run():
        shown = card('visit_date')
        shown.question.options = []
        shown.date_chips = [DateChip(id='date:2026-10-31', label='明日（10/31）', date=DAY)]
        turn = p.PlanTurn(plan_payload=shown, user_text='任せる', now=NOW, weather=fair(DAY))
        result = await p.answer_pending_intake(turn, Settings(question_writer=False))
        assert result.plan_state.conditions.visit_date.value == DAY
        text = result.question.text if result.question else ''.join(result.notes)
        assert '明日（10/31）' in text
        assert result.status != 'need_date'
    asyncio.run(run())


@pytest.mark.parametrize('text', ['やっぱり一人で','やっぱり車なしで'])
def test_retraction_still_works(text):
    st = PlanState(intake=True)
    st.conditions.party_size.value = 4
    st.conditions.has_car.value = True
    result = p.apply_args(p.PlanDayArgs(), st, text, DAY, DATA).state
    if '一人' in text:
        assert result.conditions.party_size.value == 1
    else:
        assert result.conditions.has_car.value is False


@pytest.mark.parametrize('lang,text', [('ja','景色を満喫するためにも、歩く量によって入る体験が変わるため、今日はどのくらいの距離を歩くのが心地よいですか？'),
    ('en','How much walking would feel comfortable for everyone joining your day trip with us around the park today?')])
def test_long_question_rejected(lang, text):
    from app.schemas.plan import QuestionCandidate
    from app.usecases.question_writer import verify
    candidate = QuestionCandidate(id='effort', key='effort', text='どのくらい歩きますか？')
    assert verify(candidate, text, lang, DATA, []) == 'length'


def test_runner_never_defaults_to_missing_current_location():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parents[2]))
    from eval.dialogue_runner import intake_option, tap_option
    q = {'key':'origin','options':[
        {'label':'現在地', 'action':{'kind':'chip','chip_id':'origin:here'}},
        {'label':'おおうち', 'action':{'kind':'chip','chip_id':'origin:ORG-0006'}}]}
    plan = {'status':'need_question', 'question':q}
    assert intake_option(q, {'origin':0}, plan)['action']['chip_id'] == 'origin:ORG-0006'
    assert tap_option({'option':0}, plan)['action']['chip_id'] == 'origin:ORG-0006'


@pytest.mark.parametrize('text,word', [('雨が心配','雨が心配'), ('やっぱり車なしで','車なし'), ('酒田駅から','酒田駅')])
def test_other_condition_preserves_unanswered_time(text, word):
    async def run():
        shown = card('start_time')
        shown.plan_state.asked = ['voi','values','start_time']
        turn = p.PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY))
        result = await p.run_plan_day(p.PlanDayArgs(), turn, Settings(question_writer=False))
        assert result.question.key == 'start_time'
        assert word in result.question.text
    asyncio.run(run())


@pytest.mark.parametrize('text', ['元滝伏流水', '元滝伏流水に行きたい'])
def test_named_answer_during_time_card_is_plan(text):
    assert pending_plan_allowed(card('start_time'), text, 'ja', DAY, DATA)


def test_strong_value_is_retained():
    args = p.PlanDayArgs(values=[dict(value='rest', evidence='のんびり', direction='like')])
    result = p.apply_args(args, PlanState(intake=True), 'のんびりしたい', DAY, DATA)
    assert 'rest' in result.state.chosen_values


@pytest.mark.parametrize('text', ['紅葉を見たい','温泉だけ入りたい','子どもと行きたい'])
def test_first_topic_ack(text):
    async def run():
        result = await p.run_plan_day(p.PlanDayArgs(), p.PlanTurn(plan_state=PlanState(intake=True), user_text=text,
            now=NOW, weather=fair(DAY)), Settings(question_writer=False))
        answer = result.question.text if result.question else ''.join(result.notes)
        assert text.split('を')[0].split('だけ')[0].split('と')[0] in answer
        assert '景色を大事に' not in answer
    asyncio.run(run())


def test_old_time_chips_can_be_explained():
    from app.schemas.plan import TimeChip
    shown = PlanPayload(status='need_time', plan_state=PlanState(intake=True), notes=['何時に出ますか？'],
        time_chips=[TimeChip(id='time:600', label='10時', minutes=600)])
    result = clarification_payload(shown, 'どういう意味？', 'ja')
    assert result.question.key == 'start_time'
    assert result.time_chips == shown.time_chips
    assert result.question.options[0].action.chip_id == 'time:600'


def test_rain_concern_is_saved_without_deciding_indoors():
    async def run():
        shown = card('start_time')
        shown.plan_state.asked = ['voi','values','start_time']
        args = p.PlanDayArgs(weather_mode=dict(value='rain', evidence='雨が心配'))
        result = await p.run_plan_day(args, p.PlanTurn(plan_payload=shown, user_text='雨が心配', now=NOW, weather=fair(DAY)), Settings(question_writer=False))
        assert 'rain_concern' in result.plan_state.asked
        assert result.plan_state.weather_mode == 'auto'
        assert result.question.key == 'start_time'
    asyncio.run(run())


def test_rain_concern_can_offer_existing_rain_question_in_fair_weather():
    from app.usecases.planning import engine, situational
    from tests.test_peak_reporting import ready
    st = ready(None)
    st.intake = True
    st.asked = ['voi','agentq','values','experience','origin','party','rain_concern']
    ctx, _ = engine._assemble(st, NOW, fair(st.conditions.visit_date.value), DATA)
    candidates = situational.build_candidates(st, ctx)
    rain = next(c for c in candidates if c.key == 'rain')
    assert '雨が心配' in rain.text
    assert '雨の予報' not in rain.text
    assert {o.action.value for o in rain.options if not o.skip} == {'rain','fair'}


def test_topic_answer_uses_users_word_in_ack():
    async def run():
        shown = await p.run_plan_day(p.PlanDayArgs(), p.PlanTurn(user_text='日帰りプランを作って', now=NOW, weather=fair(DAY), intake_questions=True, offer_options=True), Settings(question_writer=False))
        result = await p.answer_pending_values(p.PlanTurn(plan_payload=shown, user_text='紅葉', now=NOW, weather=fair(DAY)), Settings(question_writer=False))
        assert result.question.text.startswith('紅葉ですね。')
        assert '景色を大事に' not in result.question.text
    asyncio.run(run())
