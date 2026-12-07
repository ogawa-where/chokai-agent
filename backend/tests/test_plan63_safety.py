"""計画63：価値の問いを飛ばしても初回の注意を残す。"""
from datetime import datetime

import pytest
from planning_fakes import fair

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanPayload, PlanState, Question
from app.usecases import plan_day as p
from app.usecases.planning.dates import JST
from app.usecases.planning.intake import safety_prefix, utterance
from app.usecases.planning.preferences import choose_values
from app.usecases.planning.turn_args import ValueArg
from app.usecases.planning.value_answers import _apply_values

NOW = datetime(2026, 10, 30, 8, tzinfo=JST)

DATA = get_planning_data()
JA = 'にかほ市観光協会は、獅子ヶ鼻湿原への早朝深夜・単独入山の自粛を求めています。'


@pytest.mark.asyncio
@pytest.mark.parametrize('lang,text', [
    ('ja', '獅子ヶ鼻湿原を一人で早朝に散策したいのですが'),
    ('en', "I'd like to walk Shishigahana marsh alone early in the morning"),
    ('ja', '中島台を1人で朝早く歩きたい'),
    ('en', 'Walk Shishigahana marsh by myself at dusk'),
])
@pytest.mark.parametrize('with_values', [False, True])
async def test_first_turn_safety(lang, text, with_values):
    turn = p.PlanTurn(user_text=text, now=NOW, weather=fair(NOW.date()), intake_questions=True, offer_options=True, lang=lang)
    args = p.PlanDayArgs(values=[ValueArg(value='view', direction='like', evidence=text)] if with_values else [])
    result = await p.run_plan_day(args, turn, Settings(question_writer=False))
    expected = safety_prefix(text, NOW, DATA, lang, solo_time=True)
    assert expected
    answer = p.plan_answer_text(result, lang=lang)
    assert answer.startswith(expected)
    assert answer.count(expected) == 1
    if lang == 'ja':
        assert JA in answer
    else:
        assert 'refrain' in answer and 'alone' in answer


@pytest.mark.parametrize('text', ['獅子ヶ鼻湿原を一人で散策したい', '獅子ヶ鼻湿原を早朝に散策したい'])
def test_single_cue_keeps_intake_prefix_only(text):
    assert safety_prefix(text, NOW, DATA, solo_time=True) == ''
    payload = PlanPayload(status='need_date', plan_state=PlanState(intake=True))
    utterance(payload, PlanState(), NOW, None, DATA, user_text=text)
    assert p.plan_answer_text(payload).startswith(JA)


@pytest.mark.asyncio
async def test_pending_turn_is_unchanged():
    shown = PlanPayload(status='need_date', plan_state=PlanState())
    text = '獅子ヶ鼻湿原を一人で早朝に散策したい'
    turn = p.PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(NOW.date()))
    result = await p.run_plan_day(p.PlanDayArgs(), turn, Settings(question_writer=False))
    assert not result.safety_lead


@pytest.mark.asyncio
@pytest.mark.parametrize('status', ['need_date', 'ok'])
@pytest.mark.parametrize('lang', ['ja', 'en'])
async def test_non_question_result_starts_with_safety(monkeypatch, status, lang):
    from app.usecases.chat_turn.plan_narration import chat_plan_text
    text = '獅子ヶ鼻湿原を一人で早朝に散策したい'
    payload = PlanPayload(status=status, plan_state=PlanState(intake=True),
                          question=Question(key='party', text='何人ですか？', options=[]) if status == 'ok' else None)

    async def result(args, turn, settings):
        turn.payloads.append(payload)
        return payload

    monkeypatch.setattr('app.usecases.planning.run_plan_day._run_plan_day', result)
    turn = p.PlanTurn(user_text=text, now=NOW, lang=lang)
    settings = Settings(question_writer=False)
    result = await p.run_plan_day(p.PlanDayArgs(), turn, settings)
    expected = safety_prefix(text, NOW, DATA, lang, solo_time=True)
    assert result.notes[0] == expected
    answer = chat_plan_text(result, turn, settings)
    assert answer.startswith(expected)
    assert answer.count(expected) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('lang,text,value', [
    ('ja', '獅子ヶ鼻湿原を一人で早朝に散策したいのですが', 'view'),
    ('en', "I'd like to walk Shishigahana marsh alone early in the morning", 'rest'),
])
async def test_accepted_model_values_skip_values_question(monkeypatch, lang, text, value):
    original = _apply_values

    def accept(args, out, state, text, lang, data, *, explicit):
        original(args, out, state, text, lang, data, explicit=explicit)
        # 現在の根拠照合では落ちる値も、受理済みとして不具合の分岐を通す。
        choose_values(out.state, [args.values[0].value], source='text')
        out.state.asked.append('values')

    monkeypatch.setattr('app.usecases.planning.apply_args._apply_values', accept)
    turn = p.PlanTurn(user_text=text, now=NOW, weather=fair(NOW.date()),
                      intake_questions=True, offer_options=False, lang=lang)
    args = p.PlanDayArgs(values=[ValueArg(value=value, direction='like', evidence=text)])
    result = await p.run_plan_day(args, turn, Settings(question_writer=False))
    assert result.plan_state.chosen_values == [value]
    assert result.status == 'need_date'
    assert result.question.key == 'visit_date'
    expected = safety_prefix(text, NOW, DATA, lang, solo_time=True)
    answer = p.plan_answer_text(result, lang=lang)
    assert answer.startswith(expected)
    assert answer.count(expected) == 1
