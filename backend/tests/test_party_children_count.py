"""「家族で小学生2人」: 小学生2人は子どもの人数で総人数ではない。学年を言っていないのに学年を決めない（実 LLM 確認 2026-12-14）。"""
import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.read.matching import grade_specific
from tests.test_intake_questions import DAY, intake

TEXT = '子ども（小学生2人）と家族で、半日あそべるところに行きたいです'


def _apply(text=TEXT, **args):
    return apply_args(PlanDayArgs(**args), intake(None), text, DAY, get_planning_data())


def test_elementary_children_count_is_not_party_size():
    out = _apply()
    assert out.state.conditions.party_size.status == 'default'  # 人数は聞き直す（2人と決めつけない）
    assert out.state.child_count == 2


def test_bare_elementary_school_does_not_fix_the_grade():
    out = _apply(youngest={'value': 'elementary_low', 'evidence': '小学生'})
    assert out.state.conditions.youngest.status != 'confirmed'


def test_stated_grade_is_confirmed():
    text = '小学2年生の子どもと家族で行きたい'
    out = _apply(text, youngest={'value': 'elementary_low', 'evidence': '小学2年生'})
    assert out.state.conditions.youngest.value == 'elementary_low'
    assert out.state.conditions.youngest.status == 'confirmed'


@pytest.mark.parametrize('evidence,expected', [
    ('小学生', False), ('小学校', False), ('小学2年生', True), ('小2', True), ('5歳', True),
    ('中学生', True), ('幼児', True), ('低学年', True),
])
def test_grade_specific(evidence, expected):
    assert grade_specific(evidence) is expected
