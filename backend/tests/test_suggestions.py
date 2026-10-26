"""候補は最大二つ。edit は実際に組めたものだけ。"""
import re
from unittest.mock import Mock

import pytest

from app.schemas.plan import Chip, HistoryEntry, Interest, Question, Suggestion, PlanAction
from app.usecases.planning import edits, engine
from app.usecases.planning.edit_parse import EditSpec
from app.usecases.planning.suggestions import suggest_next
from test_planning_edit_engine import D, DAY, NOW, setup, run
from planning_fakes import fair


def suggest(p, previous=None, lang='ja'):
    return suggest_next(p, previous, NOW, fair(DAY, now=NOW), D, lang)


def test_maximum_unique_verified_and_pure():
    p = run(setup(540))
    before = p.model_dump()
    results = suggest(p)
    assert len(results) <= 2 and len({s.kind for s in results}) == len(results)
    assert p.model_dump() == before
    for s in results:
        if s.action.kind == 'edit':
            spec = EditSpec.loads(s.action.value)
            candidate = engine.plan(edits._prepare(spec, p.plan_state, p, D), NOW, fair(DAY, now=NOW), data=D)
            assert edits._satisfied(spec, p, candidate, D)
        else:
            assert s.action.chip_id in {c.id for c in p.chips}


def test_rejects_unverified_edits(monkeypatch):
    p = run(setup(540))
    p.plan_state.interests['snow'] = Interest(mean=2, n=1)
    check = Mock(return_value=False)
    monkeypatch.setattr(edits, '_satisfied', check)
    results = suggest(p)
    assert check.called
    assert all(s.action.kind != 'edit' for s in results)


@pytest.mark.parametrize('status', ['need_question', 'need_date', 'need_time', 'no_plan'])
def test_only_completed(status):
    p = run(setup())
    p.status = status
    assert suggest(p) == []


def test_edit_question():
    p = run(setup())
    p.question = Question(kind='edit', key='edit', text='', options=[])
    assert suggest(p) == []


def test_rain_mode_and_chip_membership():
    p = run(setup())
    p.chips = [Chip(id='rain_mode', label='雨の日版'), Chip(id='other_area', label='別地域')]
    results = suggest(p)
    assert results[0].kind == 'rain_mode'
    assert results[0].action == PlanAction(kind='chip', chip_id='rain_mode')
    p.mode = 'rain'
    assert 'rain_mode' not in [x.kind for x in suggest(p)]
    p.chips = []
    assert all(x.action.kind != 'chip' for x in suggest(p))


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_last_selected_kind_is_suppressed(lang):
    previous = run(setup(), lang)
    previous.chips = [Chip(id='other_area', label='Area')]
    previous.suggestions = [Suggestion(kind='other_area', label='別の地域も見たい', action=PlanAction(kind='chip', chip_id='other_area'))]
    p = previous.model_copy(deep=True)
    p.plan_state.history.append(HistoryEntry(seq=100, kind='chip', target='other_area'))
    assert 'other_area' not in [x.kind for x in suggest(p, previous, lang)]


def test_selected_edit_kind_is_suppressed(monkeypatch):
    previous = run(setup(540))
    spec = EditSpec(op='add_one', tags=['snow'], when='afternoon')
    previous.suggestions = [Suggestion(kind='add_tag', label='雪', action=PlanAction(kind='edit', value=spec.dumps()))]
    p = previous.model_copy(deep=True)
    p.plan_state.interests['snow'] = Interest(mean=2, n=1)
    p.plan_state.history.append(HistoryEntry(seq=100, kind='edit', target='add_one:snow', reason='applied'))
    monkeypatch.setattr(edits, '_satisfied', lambda *args: True)
    assert 'add_tag' not in [x.kind for x in suggest(p, previous)]


def test_english():
    p = run(setup(540), 'en')
    p.plan_state.interests['snow'] = Interest(mean=2, n=1)
    p.chips = [Chip(id='rain_mode', label='雨'), Chip(id='other_area', label='別地域')]
    result = suggest(p, lang='en')
    assert result and all(not re.search(r'[\u3040-\u30ff\u4e00-\u9fff]', x.label) for x in result)


def test_failure_is_empty(monkeypatch):
    p = run(setup())
    monkeypatch.setattr(edits, '_prepare', Mock(side_effect=ValueError('失敗')))
    p.plan_state.interests['snow'] = Interest(mean=2, n=1)
    assert suggest(p) == []


def test_feasible_tag_uses_edit_and_avoids_unliked_tags(monkeypatch):
    p = run(setup(540))
    p.chips = []
    p.plan_state.chosen_values = []
    p.plan_state.interests['snow'] = Interest(mean=2, n=1)
    monkeypatch.setattr(edits, '_satisfied', lambda *args: True)
    results = suggest(p)
    tag = next(x for x in results if x.kind == 'add_tag')
    spec = EditSpec.loads(tag.action.value)
    assert tag.action.kind == 'edit' and spec.tags == ['snow']
    assert spec.op == 'add_one' and spec.when in ('morning', 'afternoon')
    p.plan_state.interests['snow'].avoid = True
    assert 'add_tag' not in [x.kind for x in suggest(p)]
    p.plan_state.interests['snow'].avoid = False
    p.plan_state.interests['snow'].mean = 0
    assert 'add_tag' not in [x.kind for x in suggest(p)]
