"""計画52：純粋な編集、返答、文脈の回帰試験。"""
import re
from time import perf_counter

import pytest

from app.usecases.plan_day import PlanTurn, PlanDayArgs, run_plan_day, plan_answer_text, strip_change_log
from app.usecases.planning.edit_ops import PlanEditOp, ops_from_text, run_plan_edit, plan_context_block
from app.usecases.planning.edits import activities
from planning_fakes import fair
from test_planning_edit_engine import D, DAY, NOW, setup, run


def turn(shown=None, text='', lang='ja', previous=''):
    return PlanTurn(plan_payload=shown or run(setup(540)), user_text=text, lang=lang, now=NOW, weather=fair(DAY, now=NOW), prev_assistant=previous)


@pytest.mark.parametrize('text,op', [
    ('減らしてください', 'fewer'), ('少なくして', 'fewer'), ('fewer', 'fewer'), ('cut a bit', 'fewer'),
    ('もっといっぱい行きたいです', 'more'), ('もっとたくさん回りたい', 'more'), ('more places', 'more'),
    ('帰りが遅くなってもいい', 'extend_evening'), ('late is fine', 'extend_evening'),
    ('昼食の場所も考えて', 'set_lunch'), ('お昼はどこで食べる？', 'set_lunch'), ('lunch spot please', 'set_lunch'),
    ('もっと遅くに出発したい。11時とか', 'set_start'), ('leave around 11', 'set_start'),
    ('19時まで延ばして', 'set_end'), ('back by 7 pm', 'set_end'),
    ('あぽん西浜を外して', 'remove'), ('remove Apon Nishihama', 'remove'),
    ('丸池様も入れて', 'add'), ('add Maruike Pond', 'add'),
    ('あぽん西浜を午前に移して', 'move'), ('move Apon Nishihama to morning', 'move'),
    ('あぽん西浜を丸池様に替えて', 'replace'), ('replace Apon Nishihama with Maruike Pond', 'replace'),
    ('あぽん西浜は残してほかを変えて', 'keep_only'), ('keep Apon Nishihama and change the rest', 'keep_only'),
])
def test_fallback(text, op):
    assert op in [x.op for x in ops_from_text(text, turn(text=text))]


@pytest.mark.parametrize('lang', ['ja', 'en'])
@pytest.mark.parametrize('op,kwargs', [
    ('add', {'target': 'ACT-0214'}), ('remove', {'target': '1'}),
    ('replace', {'target': '1', 'with': 'ACT-0214'}), ('move', {'target': '1', 'when': 'afternoon'}),
    ('set_start', {'time': '11時' }), ('set_end', {'time': '19:00'}), ('extend_evening', {}),
    ('more', {'count': 2}), ('fewer', {}), ('set_lunch', {}), ('keep_only', {'target': '1'}),
])
def test_explicit_ops_are_recorded_and_short(lang, op, kwargs):
    t = turn(lang=lang)
    saved = t.plan_payload.model_dump()
    p = run_plan_edit([PlanEditOp(op=op, **kwargs)], t)
    assert t.plan_payload.model_dump() == saved
    assert p.edit_result and p.plan_state.edits
    assert p.addon_offer is None
    assert len([x for x in re.split(r'。|\.\s|\.$', p.change_note) if x.strip()]) <= 3
    assert plan_answer_text(p, lang=lang) == p.change_note
    assert '\n1 ' not in p.change_note
    if lang == 'en':
        assert not re.search(r'[ぁ-んァ-ヶ一-龥]', p.change_note)


def test_fewer_preserves_remaining_area_and_lunch():
    t = turn()
    before = t.plan_payload
    old = activities(before)
    assert len(old) > 1
    p = run_plan_edit([PlanEditOp(op='fewer')], t)
    assert len(activities(p)) == len(old) - 1
    assert set(activities(p)) < set(old)
    assert p.area == before.area
    before_lunch = next((s.lunch for s in before.slots if s.lunch and s.lunch.spot_id), None)
    if before_lunch:
        assert any(s.lunch and s.lunch.spot_id == before_lunch.spot_id for s in p.slots)
        assert before_lunch.name in p.change_note and 'まま' in p.change_note
    removed = set(old) - set(activities(p))
    assert any(D.activities[a].name('ja') in p.change_note or '外し' in p.change_note for a in removed)


def test_more_consent_and_offer():
    shown = run(setup())
    no = run_plan_edit([PlanEditOp(op='more')], turn(shown))
    assert no.question and any(o.label == '延ばす' for o in no.question.options)
    yes = run_plan_edit([PlanEditOp(op='more'), PlanEditOp(op='extend_evening')], turn(shown))
    assert len(activities(yes)) > len(activities(shown))
    evening = [s for s in yes.slots if s.activity_id and s.after_sunset]
    assert evening and all(D.activities[s.activity_id].indoor_outdoor == 'indoor' for s in evening)
    assert '日の入り後' in yes.change_note and '屋内' in yes.change_note


def test_repeat_has_different_reply_and_options():
    shown = run(setup())
    first = run_plan_edit([PlanEditOp(op='more')], turn(shown))
    second = run_plan_edit([PlanEditOp(op='more')], turn(first, previous=first.change_note))
    assert second.change_note != first.change_note
    assert second.question and second.question.options


@pytest.mark.asyncio
async def test_entrypoints_match():
    t = turn(text='減らしてください')
    a = run_plan_edit(ops_from_text(t.user_text, t), t)
    b = await run_plan_day(PlanDayArgs(), turn(t.plan_payload, text=t.user_text))
    assert a.slots == b.slots and a.change_note == b.change_note


def test_punctuation_regression():
    text = '出発を11:00にしました（プランは変わりませんでした）。10月31日（土）に組みました。'
    cleaned = strip_change_log(text)
    assert 'しました。' in cleaned
    assert 'しました10月31日' not in cleaned


@pytest.mark.parametrize('lang,cap', [('ja', 700), ('en', 1400)])
def test_context_cap_and_timing(lang, cap):
    t = turn(lang=lang)
    start = perf_counter()
    block = plan_context_block(t.plan_payload, t.current_state(), D, now=NOW, weather=t.weather, lang=lang)
    elapsed = (perf_counter() - start) * 1000
    print(f'context {lang}: {elapsed:.2f} ms, {len(block)} chars')
    assert elapsed < 150
    assert len(block) <= cap
    assert '1 ' in block
    if lang == 'en':
        assert not re.search(r'[ぁ-んァ-ヶ一-龥]', block)


def test_combined_fallback_and_pinned_reduction():
    t = turn(text='あぽん西浜を外して、滝を2つ追加して')
    ops = ops_from_text(t.user_text, t)
    assert ops[0].op == 'remove'
    assert any(o.op in ('add', 'more') and o.kind for o in ops)
    shown = t.plan_payload
    first = next(iter(activities(shown)))
    shown.plan_state.pinned['morning'] = first
    p = run_plan_edit([PlanEditOp(op='fewer')], t)
    assert first in activities(p)
    assert len(activities(p)) == len(activities(shown)) - 1


def test_lunch_search_and_alternative_replay():
    from app.usecases.planning.edits import run_edit
    from app.usecases.planning.edit_parse import EditSpec
    t = turn()
    for s in t.plan_payload.slots:
        if s.lunch:
            s.lunch.spot_id = None
            s.lunch.name = None
    p = run_plan_edit([PlanEditOp(op='set_lunch')], t)
    assert any(s.lunch and s.lunch.spot_id for s in p.slots)
    assert 'お昼を' in p.change_note
    assert p.question
    choice = EditSpec.loads(p.question.options[0].action.value)
    assert len(choice.dumps()) <= 200
    replay = run_edit(choice, p.plan_state, p, NOW, t.weather, D)
    assert replay.payload.question


def test_no_lunch_and_repeat(monkeypatch):
    from dataclasses import replace
    import app.crud.activity_store as store
    data = replace(D, lunch_spots={})
    monkeypatch.setattr(store, 'get_planning_data', lambda *args: data)
    t = turn()
    for s in t.plan_payload.slots:
        if s.lunch:
            s.lunch.spot_id = None
            s.lunch.name = None
    p = run_plan_edit([PlanEditOp(op='set_lunch')], t)
    assert p.change_note.count('お昼の場所がない') == 1
    assert any('お弁当' in o.label for o in p.question.options)
    second = run_plan_edit([PlanEditOp(op='set_lunch')], turn(p, previous=p.change_note))
    assert p.change_note != second.change_note
    assert second.question


def test_lunch_sentence_deduplication():
    from app.usecases.i18n import t as tr
    t = turn()
    p = t.plan_payload
    p.notes.extend(['この近くに体験と結びついたお昼の場所は見つかりませんでした。'] * 2)
    answer = plan_answer_text(p, data=D)
    assert answer.count('この近くに体験と結びついたお昼の場所は見つかりませんでした') == 1


def test_researcher_rainy_saturday_keeps_shrine_horse_and_farm_lunch():
    from datetime import date
    from app.schemas.plan import Origin
    from app.usecases.planning.engine import plan
    from planning_fakes import state, rain
    day = date(2026, 10, 31)
    st = state(day, start_time=540)
    st.weather_mode = 'fair'
    st.pinned = {'morning': 'ACT-0802'}
    st.day.include = {a: 'any' for a in ('ACT-0802', 'ACT-0703', 'ACT-1002')}
    st.day.edit_area = D.site_of(D.activities['ACT-0802']).area
    st.day.lunch_spot = 'LUNCH-0002'
    st.day.pace = 'full'
    site = D.sites[D.activities['ACT-0802'].first_site]
    st.origin = Origin(kind='here', label='現在地', lat=site.lat, lon=site.lon)
    weather = rain(day, now=NOW)
    shown = plan(st, NOW, weather, data=D)
    assert shown.status == 'ok' and len(activities(shown)) == 3
    # 最初に本人が選んだのは森子。ほかの二件はエンジンの提案。
    shown.plan_state.day.include = {'ACT-0802': 'any'}
    t = PlanTurn(plan_payload=shown, user_text='行く場所をちょっと減らしてください', now=NOW, weather=weather)
    p = run_plan_edit(ops_from_text(t.user_text, t), t)
    assert set(activities(p)) == {'ACT-0802', 'ACT-0703'}
    assert p.area == shown.area
    assert any(s.lunch and s.lunch.spot_id == 'LUNCH-0002' for s in p.slots)
    assert '土田牧場のまま' in p.change_note and '眺海の湯' in p.change_note
    assert p.addon_offer is None


def test_no_usable_ops_do_not_rebuild_or_change_the_plan():
    t = turn(text='こんにちは')
    before = t.plan_payload
    p = run_plan_edit([], t)
    assert p.slots == before.slots
    assert p.plan_state.conditions == before.plan_state.conditions
    assert not p.edit_result['changed'] and p.question


def test_repeated_reduction_does_not_pin_automatically_retained_stops():
    t = turn()
    first = run_plan_edit([PlanEditOp(op='fewer')], t)
    second = run_plan_edit([PlanEditOp(op='fewer')], turn(first))
    assert len(activities(second)) == len(activities(first)) - 1


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_real_placeholder_and_lunch_note_are_emitted_once(lang):
    from app.usecases.i18n import t as tr
    p = turn(lang=lang).plan_payload
    row = next(s for s in p.slots if s.lunch)
    row.lunch.spot_id = None
    row.lunch.name = None
    row.kind = 'lunch_placeholder'
    p.notes = [tr('lunch.none_near', lang)]
    answer = plan_answer_text(p, data=D, lang=lang)
    assert tr('lunch.none_near', lang) not in answer
    assert answer.count('見つかりませんでした' if lang == 'ja' else 'was found') == 1


def test_combined_remove_and_add_validate_against_retained_stops():
    t = turn()
    p = run_plan_edit([PlanEditOp(op='remove', target='ACT-0905'), PlanEditOp(op='add', target='ACT-0809')], t)
    assert 'ACT-0905' not in activities(p)
    assert 'ACT-0809' in activities(p)
    assert 'add' in p.edit_result['applied']
    assert p.edit_result['status'] == 'applied'
