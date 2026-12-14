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


@pytest.mark.parametrize('text,party,kids', [
    ('大人2人と小学生1人で行きたい', 3, 1),
    ('小学生3人と大人1人', 4, 3),
    ('中学生2人と大人2人', 4, 2),
    ('夫婦と小学生2人', 4, 2),
    ('小学生2人と夫婦で、車で行きます', 4, 2),
    ('幼児1人と大人2人', 3, 1),
])
def test_adults_and_children_add_up_to_the_party(text, party, kids):
    """子どもの人数（小学生N人）と大人（大人N人・夫婦）が分かるときは、足して総人数にする。「小学生1人で」を一人旅にしない。"""
    out = _apply(text)
    assert out.state.conditions.party_size.value == party and out.state.child_count == kids


def test_children_only_does_not_fix_the_party_size():
    out = _apply('小学生2人を連れて行きたい')
    assert out.state.conditions.party_size.status == 'default' and out.state.child_count == 2


@pytest.mark.parametrize('text,party,kids', [
    ('娘2人と夫婦', 4, 2), ('息子と娘と夫婦', 4, 2), ('夫婦と子ども1人', 3, 1), ('妻と子ども2人', 4, 2), ('夫と息子', 3, 1),
    ('私と妻と子ども2人', 4, 2), ('夫婦と娘2人', 4, 2), ('息子2人と夫婦', 4, 2), ('小学生2人と母と私', 4, 2), ('私と小学生2人', 3, 2),
    ('小学生の子ども2人と夫婦で行きます', 4, 2),
    ('my wife and two kids', 4, 2), ('me and my daughter', 2, 1), ('2 adults and 1 child', 3, 1),
    ('me, my wife and our 2 kids', 4, 2), ('my husband, our son and me', 3, 1), ('me and my two sons', 3, 2),
    ('my wife and our daughter', 3, 1),
])
def test_relatives_add_up(text, party, kids):
    out = _apply(text)
    assert out.state.conditions.party_size.value == party and out.state.child_count == kids


@pytest.mark.parametrize('text', [
    '母と娘', '両親と子ども2人', '祖父母と孫2人', '子どもたちと行きます', '娘2人を連れて', 'with my daughter', 'my parents and I', '3 friends and me',
])
def test_ambiguous_relatives_are_left_undecided(text):
    """決められない言い方（話し手が含まれるか分からない・人数が無い）は総人数を決めつけない。"""
    out = _apply(text)
    assert out.state.conditions.party_size.status == 'default'


def test_child_friendly_is_not_a_child():
    out = _apply('child-friendly places for two adults')
    assert out.state.child_count is None and out.state.conditions.youngest.value == 'none'


@pytest.mark.parametrize('text', [
    '妻は来ない、子ども2人と私', '子ども2人は留守番で夫婦で行く', 'me and 2 kids (my wife stays home)', 'my wife can\'t come, just me and 2 kids',
    '息子夫婦と私', '私の妻の母と子ども2人', '私と子ども2人、計4人', 'me, my wife\'s parents and 2 kids', 'me and my 2 kids, 4 people in total',
    'a couple of hours with 2 kids', 'おばあちゃんと子ども2人と私', '私と姪と子ども2人', '3世代で子ども1人', 'a couple with a toddler',
])
def test_party_roster_does_not_guess(text):
    """来ない人・持ち主の違う続柄・数えられない同行者・総人数の言い直しがあるときは、足し算で決めずに未確定のまま。"""
    from app.usecases.planning.read.party_roster import roster_total
    assert roster_total(text) is None


@pytest.mark.parametrize('text,expected', [
    ('2人の娘と私', (3, 2)), ('2人の娘と妻と私', (4, 2)), ('大人２人と子ども２人', (4, 2)), ('子供二人と私と夫', (4, 2)),
    ('2 adults, 2 kids', (4, 2)), ('my husband and I and two kids', (4, 2)),
])
def test_party_roster_adds_up(text, expected):
    from app.usecases.planning.read.party_roster import roster_total
    assert roster_total(text) == expected


def test_friend_count_does_not_overwrite_the_sum():
    out = _apply('友達3人と私と子ども1人')
    assert out.state.conditions.party_size.value == 5 and out.state.child_count == 1
