"""計画87：同じ表で条件の表明を読む。"""
import asyncio
import pytest
from app.usecases.planning.condition_phrases import read_conditions, condition_only, PHRASES
from app.usecases.plan_day import PlanTurn, PlanDayArgs, run_plan_day
from app.usecases.planning.engine import plan
from tests.planning_fakes import NOW, fair, state

@pytest.mark.parametrize('text,key,value', [
    ('体力に自信がないです。', 'effort', 'easy'),
    ('体力はある', 'effort', 'hard'), ('疲れない', 'effort', 'easy'),
    ('自信はない', 'effort', 'easy'), ('ふつうで', 'effort', 'normal'),
    ('車がなくて子どもと一緒', 'has_car', False),
    ('車がなくて子どもと一緒', 'youngest', 'elementary_low'),
    ('家族4人', 'party_size', 4), ('夫婦', 'party_size', 2),
    ('幼児と一緒', 'youngest', 'preschool'), ('小学生', 'youngest', 'elementary_low'),
    ('祖父母', 'has_75plus', True), ('車いす', 'wheelchair', True),
    ('犬と一緒', 'pets', True), ('屋内で', 'weather_mode', 'rain'),
    ("not confident", 'effort', 'easy'), ("I can walk a lot", 'effort', 'hard'),
    ('without a car', 'has_car', False), ('レンタカー', 'has_car', True),
])
def test_phrases(text, key, value):
    assert read_conditions(text)[key] == value

@pytest.mark.parametrize('text', ['体力はあるじゃなくて自信はない', '体力に自信があるではなく体力がない'])
def test_correction(text):
    assert read_conditions(text)['effort'] == 'easy'

@pytest.mark.parametrize('text', ['疲れやすいではない', 'activeじゃない', '車いすは不要'])
def test_negation(text):
    assert not any(v is True or k == 'effort' for k, v in read_conditions(text).items())


def test_multiple():
    assert read_conditions('車がなくて子どもと一緒') == {'has_car': False, 'youngest': 'elementary_low'}


def test_route():
    assert condition_only('体力に自信がないです。')
    assert not condition_only('体力に自信がないので土田牧場は外して')
    assert not condition_only('土田牧場を外して')
