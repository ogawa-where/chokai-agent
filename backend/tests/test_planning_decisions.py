"""Decision trace is additive and describes the assembled result."""
from datetime import date, timedelta

import pytest

from app.schemas.plan import Interest, PlanState
from app.usecases.planning.engine import plan
from planning_fakes import NOW, fair, rain, state

DAY = date(2026, 10, 18)


def rows(payload):
    return {d.key: d.text for d in payload.decisions}


@pytest.mark.parametrize('weather,mode,expected', [
    (rain, 'auto', '雨の日版で組みます'),
    (fair, 'auto', '晴れの日版で組みます'),
    (fair, 'rain', '指示どおり雨の日版で組みます'),
])
def test_weather(weather, mode, expected):
    st = state(DAY)
    st.weather_mode = mode
    p = plan(st, NOW, weather(DAY))
    assert expected in rows(p)['weather']
    assert list(rows(p)) == ['weather', 'safety', 'conditions', 'area', 'excluded', 'placed']
    assert len(p.decisions) <= 6


def test_unavailable_weather():
    assert '取得できなかった' in rows(plan(state(DAY), NOW, None))['weather']
    far = NOW.date() + timedelta(days=9)
    assert '予報がまだ無いので' in rows(plan(state(far), NOW, fair(DAY)))['weather']


def test_constraints_and_placed_and_excluded():
    st = state(DAY, has_car=False)
    st.interests['mountain'] = Interest(mean=1, n=1)
    st.difficulty_cap = 'L1'
    p = plan(st, NOW, rain(DAY))
    r = rows(p)
    assert '登山は入れません' in r['conditions']
    assert '急な道は避けます' in r['conditions']
    assert '公共交通' in r['conditions']
    assert str(sum(s.kind == 'activity' for s in p.slots)) in r['placed']
    if p.excluded:
        reasons = list(dict.fromkeys(e.reason.text for e in p.excluded))
        assert all(x in r['excluded'] for x in reasons[:2])
        assert all(x not in r['excluded'] for x in reasons[2:] if x not in reasons[:2])
    lunch = next((s for s in p.slots if s.slot == 'lunch'), None)
    if lunch:
        assert lunch.start in r['placed']
    if p.slots:
        assert min(s.start for s in p.slots) in r['placed']
        assert max(s.end for s in p.slots) in r['placed']


def test_fixed_and_excluded_areas():
    p = plan(state(DAY), NOW, fair(DAY))
    st = p.plan_state.model_copy(deep=True)
    s = next(s for s in p.slots if s.activity_id)
    st.pinned[s.slot] = s.activity_id
    assert '固定した体験のある' in rows(plan(st, NOW, fair(DAY)))['area']
    st.pinned = {}
    st.excluded_areas = [p.area.id]
    assert p.area.name + 'を除いて' in rows(plan(st, NOW, fair(DAY)))['area']


def test_english_and_followups():
    p = plan(state(DAY), NOW, rain(DAY), lang='en')
    assert 'rain' in rows(p)['weather']
    assert 'Conditions:' in rows(p)['conditions']
    assert plan(PlanState(), NOW, None).decisions == []
    assert plan(state(NOW.date() + timedelta(days=1)), NOW, None).decisions == []
    assert plan(state(DAY, start_time=23 * 60), NOW, None).decisions == []


def test_no_plan_and_no_exclusions(monkeypatch):
    from app.crud.activity_store import get_planning_data
    from app.usecases.planning import engine
    from app.usecases.planning.assemble import AssembleResult

    empty = AssembleResult(None, {}, False, [], {}, False)
    monkeypatch.setattr(engine, 'assemble', lambda *args: empty)
    p = plan(state(DAY), NOW, fair(DAY), data=get_planning_data())
    assert '見つかりませんでした' in rows(p)['placed']
    assert 'excluded' not in rows(p)
    assert len(p.decisions) == 5


def test_safety_unknown_and_future_and_warning():
    from planning_fakes import unknown, warning_all

    r = rows(plan(state(DAY), NOW, unknown()))
    assert '警報は取得できませんでした' in r['safety']
    assert '火山情報は取得できませんでした' in r['safety']
    r = rows(plan(state(DAY), NOW, warning_all(DAY)))
    assert '警報は当日に確認' in r['safety']
    r = rows(plan(state(NOW.date(), start_time=600), NOW, warning_all(NOW.date())))
    assert any(m in r['safety'] for m in ('にかほ市', '由利本荘市', '遊佐町', '酒田市'))
    assert '警報なし' not in r['safety']


def test_bear_period_and_unknown_volcano_level():
    from copy import deepcopy
    from app.crud.activity_store import get_planning_data
    from app.schemas.weather import VolcanoStatus

    data = deepcopy(get_planning_data())
    notice = {'type': 'bear_warning', 'status': 'active', 'title': 'test',
              'period': {'start': '2026-10-18', 'end': '2026-10-18'}}
    data.notices.append(notice)
    w = fair(DAY)
    w.volcano = VolcanoStatus(level=None, has_warning=True)
    p = plan(state(DAY), NOW, w, data=data)
    assert 'クマの出没警報の期間中' in rows(p)['safety']
    assert '不明のためレベル2として判定' in rows(p)['safety']
    notice['period']['end'] = '2026-10-17'
    p = plan(state(DAY), NOW, fair(DAY), data=data)
    assert 'クマの出没警報の期間中' not in rows(p)['safety']


def test_excluded_reasons_keep_order_and_deduplicate():
    from app.crud.activity_store import get_planning_data
    from app.schemas.plan import Excluded, ExcludedReason
    from app.usecases.planning import render
    from app.usecases.planning.assemble import assemble
    from app.usecases.planning.context import PlanContext
    from app.usecases.planning.verify import verify_plan

    st = state(DAY)
    ctx = PlanContext.build(get_planning_data(), st, NOW, fair(DAY))
    res = assemble(ctx, {}, [], verify_plan)
    excluded = [Excluded(activity_id=str(i), title=str(i),
                         reason=ExcludedReason(rule_id=str(i), level='stop', text=reason))
                for i, reason in enumerate(['first', 'first', 'second', 'third'])]
    result = render.decisions(res, ctx, st, render.weather_summary(res, ctx), excluded,
                              render.build_slots(res, ctx))
    text = next(d.text for d in result if d.key == 'excluded')
    assert text == '入れなかった体験 4 件。主な理由：first／second'
