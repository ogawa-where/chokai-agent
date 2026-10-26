"""Returning users confirm persisted values through plain engine calls."""
from datetime import date, datetime

import pytest

from app.crud.activity_store import get_planning_data
from app.schemas.plan import Interest, PlanState, VALUE_IDS
from app.usecases.planning.dates import JST
from app.usecases.planning.engine import plan
from app.usecases.planning.preferences import observe_value

from tests.planning_fakes import fair

D = get_planning_data()
DAY = date(2026, 10, 27)
NOW = datetime(2026, 10, 26, 8, tzinfo=JST)


def returning():
    return PlanState(intake=True, asked=['voi'], values={
        'view': Interest(mean=2, n=3, status='confirmed'),
        'rest': Interest(mean=2, n=2, status='confirmed'),
    })


def ask(st, lang='ja'):
    return plan(st, NOW, fair(DAY), data=D, lang=lang)


@pytest.mark.parametrize('lang,text,label,answer,ack', [
    ('ja', '前回は景色と、のんびりでしたね。今回も同じでよいですか？', '同じで',
     '前回と同じでお願いします', '景色と、のんびりを大事にしますね。'),
    ('en', 'Last time you chose scenery and taking it easy. Same again this time?', 'Same as last time',
     'Same as last time, please', "I'll keep the scenery and taking it easy at the heart of the day."),
])
def test_confirm_and_continue(lang, text, label, answer, ack):
    st = returning()
    before = st.model_dump()
    p = ask(st, lang)
    assert st.model_dump() == before
    q = p.question
    assert q.text == text and q.kind == q.key == 'values' and q.max_choices == 2
    assert p.plan_state.asked.count('values_confirm') == 1
    same = q.options[0]
    assert same.value_id is None and same.label == label and same.answer == answer
    assert same.action.kind == 'set_condition' and same.action.key == 'values'
    assert same.action.value == 'view,rest'
    assert [o.value_id for o in q.options[1:-1]] == list(VALUE_IDS)
    assert q.options[-1].action.value == 'omakase'
    cards = plan(p.plan_state, NOW, fair(DAY), same.action, data=D, lang=lang)
    assert cards.plan_state.chosen_values == ['view', 'rest']
    assert cards.status == 'need_experience' and cards.question.kind == 'experience'
    assert cards.question.text.startswith(ack)
    assert all(h.reason == 'question' for h in cards.plan_state.history if h.kind == 'value')
    assert cards.plan_state.asked.count('values_confirm') == 1


@pytest.mark.parametrize('case', ['inferred', 'flow_a', 'already_chosen', 'already_confirmed', 'no_intake'])
def test_normal_question(case):
    st = returning()
    if case == 'inferred':
        for value in st.values.values():
            value.status = 'inferred'
    elif case == 'flow_a':
        st.asked = []
    elif case == 'already_chosen':
        st.chosen_values = ['local']
    elif case == 'already_confirmed':
        st.asked.append('values_confirm')
    else:
        st.intake = False
    st.conditions.visit_date.value = DAY
    st.conditions.visit_date.status = "confirmed"
    st.conditions.start_time.value = 600
    st.conditions.start_time.status = "confirmed"
    p = ask(st)
    if p.question and p.question.key == 'values':
        assert p.question.options[0].value_id == 'view'
        assert '前回' not in p.question.text
    else:
        assert case == 'no_intake'


def test_later_disliked_value_is_excluded():
    st = returning()
    observe_value(st, 'rest', -1, 10, source='text')
    assert st.values['rest'].mean < 1
    q = ask(st).question
    assert q.text == '前回は景色でしたね。今回も同じでよいですか？'
    assert q.options[0].action.value == 'view'


def test_ranking_threshold_and_stable_ties():
    st = returning()
    st.values = {
        'unique': Interest(mean=2, n=2, status='confirmed'),
        'rest': Interest(mean=2, n=2, status='confirmed'),
        'view': Interest(mean=1, n=4, status='confirmed'),
        'learn': Interest(mean=2, n=0, status='confirmed'),
        'move': Interest(mean=0.99, n=100, status='confirmed'),
        'local': Interest(mean=2, n=100, status='inferred'),
    }
    assert ask(st).question.options[0].action.value == 'view,rest'
    st.values['unique'].n = 3
    assert ask(st).question.options[0].action.value == 'unique,view'


def test_confirmation_after_experience_was_already_handled():
    st = returning()
    st.asked.append('experience')
    st.conditions.visit_date.value = DAY
    st.conditions.start_time.value = 600
    st.conditions.start_time.status = 'confirmed'
    st.conditions.visit_date.status = 'confirmed'
    p = ask(st)
    assert p.question.key == 'values'
    assert p.question.text.endswith('前回は景色と、のんびりでしたね。今回も同じでよいですか？')
    assert p.question.options[0].action.value == 'view,rest'
