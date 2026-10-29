"""Plan 59 regression predicates and POST /plan answer normalization."""
from pathlib import Path
import sys
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from eval.dialogue.predicates import check
from eval.dialogue_runner import load_cases, normalize


def plan(*activities):
    return {'slots': [{'activity_id': key, 'start': start} for key, start in activities]}


@pytest.mark.parametrize('before,after,same,changed', [
    (plan(('a', '09:40'), ('b', '12:45')), plan(('b', '11:45'), ('a', '08:40')), True, True),
    (plan(('a', '09:40')), plan(('a', '09:40')), True, False),
    (plan(('a', '09:40')), plan(('a', '09:40'), ('b', '12:45')), False, False),
    (plan(('a', '09:40'), ('b', '12:45')), plan(('a', '09:40')), False, False),
    (plan(('a', '09:40')), plan(('b', '09:40')), False, False),
    (plan(('a', '09:40')), plan(('a', '09:40'), ('a', '09:40'), (None, '10:00')), True, False),
    (plan(('a', None)), plan(('a', '09:40')), True, False),
])
def test_previous_activity_comparisons(before, after, same, changed):
    record = {'prev_plan': before, 'plan': after}
    for name, result in [('plan.activities_same_prev', same), ('plan.start_changed_prev', changed)]:
        assert check(name, True, record) == result
        assert check(name, False, record) != result


@pytest.mark.parametrize('name', ['plan.activities_same_prev', 'plan.start_changed_prev'])
@pytest.mark.parametrize('expected', [True, False])
def test_previous_plan_required(name, expected):
    assert not check(name, expected, {'plan': plan(('a', '09:40'))})


def test_action_reply_is_answer_and_request_is_separate():
    previous = plan(('a', '09:40'))
    record = normalize(200, [], previous, {
        'plan': plan(('a', '08:40')), 'snapshot_id': 12,
        'request_message': '午前を替えました',
        'reply_message': '出発地を変更し、開始を8:40に調整しました。',
    })
    assert record['request_message'] == '午前を替えました'
    assert check('answer.regex', '出発地', record)
    assert check('answer.not_regex', '替えました', record)
    assert check('plan.activities_same_prev', True, record)
    assert check('plan.start_changed_prev', True, record)
    assert record['prev_plan'] is previous
    assert record['action_plan'] and record['snapshot_id'] == 12
    record['answer'] = '午前を替えました'
    assert not check('answer.not_regex', '替えました', record)


@pytest.mark.parametrize('reply', [None, ''])
def test_action_without_reply_stays_empty(reply):
    assert normalize(200, [], payload={'plan': {}, 'reply_message': reply})['answer'] == ''


def test_plan59_cases():
    cases = load_cases()
    selected = [c for c in cases if 'plan59' in c.get('tags', [])]
    assert {c['id'] for c in selected} == {
        'L2-JA-ROUTE-059', 'L2-EN-ROUTE-059',
        'L2-JA-TIME-059', 'L2-EN-TIME-059', 'L2-JA-MORE-059',
    }
    assert len({c['id'] for c in cases}) == len(cases)
    for case in selected:
        assert case['safety'] is False and case['llm_dependent'] is True
        assert case['turns'][0]['answers']['origin'] == 'ORG-0002'
