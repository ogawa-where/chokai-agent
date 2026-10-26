"""Small real-engine regression for the seeded offline intake evaluator."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'eval' / 'stage2'))
import sim_intake as si


def test_seeded_intake_deterministic():
    people = si.personas(6)
    assert people == si.personas(6)
    rows, metrics = si.run(people)
    parallel_rows, parallel_metrics = si.run(people, workers=2)
    assert metrics == parallel_metrics
    assert rows == parallel_rows
    assert len(rows) == 6 * len(si.FLOWS)
    assert all(r['first_status'] in ('ok', 'no_plan') for r in rows)
    for r in rows:
        assert r['questions'][0]['key'] == ('values' if r['flow'].startswith('B-') else 'visit_date')
        mismatch = r['premise_mismatch']
        assert set(mismatch['wrong']) == set(mismatch['shown']) | set(mismatch['silent'])
        assert not set(mismatch['shown']) & set(mismatch['silent'])
        assert r['realistic_turns'] == (r['question_count'] + bool(mismatch['wrong'])
                                        + len(r['realistic_corrections']))
        assert (r['assumption_fix'] is not None) == bool(mismatch['wrong'])
    for p in people:

        by_flow = {r['flow']: r for r in rows if r['persona'] == p['id']}
        assert not any(q['key'] == 'start_time' for q in by_flow['C']['questions'])
        assert by_flow['C']['question_count'] <= by_flow['A']['question_count']


def test_mismatch_counts_usable_defaults_and_batch_fix():
    from types import SimpleNamespace

    person = si.personas(1)[0]
    person.update(start_time=480, end_time=None, party_size=3, youngest='none',
                  has_car=False, has_75plus=True, wheelchair=True, effort='hard')
    state = si.PlanState(asked=['voi', 'premise:party_count',
                                'premise:has_car', 'premise:effort'])
    state.conditions.visit_date.value = si.date.fromisoformat(person['visit_date'])
    p = SimpleNamespace(plan_state=state)
    mismatch = si.premise_mismatch(p, person, [], si.now_for(state.conditions.visit_date.value))
    assert set(mismatch['shown']) == {'party_size', 'has_car', 'effort'}
    assert set(mismatch['silent']) == {'has_75plus', 'wheelchair'}
    # 08:00 truth and the default 09:00 produce the same allowed window.
    assert 'start_time' not in mismatch['wrong']
    row = si.job((person, 'C'))
    fixed_keys = {i['key'] for i in row['assumption_fix']['action']['items']}
    assert fixed_keys == set(row['premise_mismatch']['wrong'])
    assert row['assumption_fix']['fit']['violations'] == 0
