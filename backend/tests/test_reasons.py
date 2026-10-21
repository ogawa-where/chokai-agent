"""Plan 15: deterministic preference reasons and grounded evidence, both languages."""
from dataclasses import replace
from datetime import date

import pytest

from app.crud.activity_store import get_planning_data
from app.schemas.plan import Interest, PlanAction
from app.usecases.plan_day import PlanDayArgs, InterestChange, apply_args
from app.usecases.planning.assemble import Item
from app.usecases.planning.context import PlanContext
from app.usecases.planning.engine import plan
from app.usecases.planning.render import reason_for
from planning_fakes import NOW, fair, rain, state

D = get_planning_data()
DAY = date(2026, 10, 18)


def render(lang='ja', *, cond=None, interests=None, start=2, pinned=False, mode='fair', **changes):
    st = state(DAY, **(cond or {}))
    st.interests = interests or {}
    ctx = PlanContext.build(D, st, NOW, fair(DAY))
    base = replace(D.activities['ACT-0214'], primary_tag='water', secondary_tag=None,
                season_tags=(), indoor_outdoor='indoor', difficulty=2, weather=3, band=1,
                access_modes=(), raw={})
    a = replace(base, **changes)
    return reason_for(Item(act=a, start=start, span=1, pinned=pinned), ctx, mode, lang=lang)


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_main_priority_and_evidence(lang):
    likes = {'water': Interest(mean=2, status='confirmed', evidence='もっと滝を')}
    r = render(lang, interests=likes, mode='rain', weather=1, season_tags=('autumn_leaves',))
    assert r.codes == ['interest', 'rain'] and 'もっと滝を' in r.clauses[0]
    assert len(r.clauses) == 2 and r.fits[0].key == "water"  # 主句＋副句1つ（別々の文）
    assert render(lang, interests=likes, pinned=True).codes == ['pinned']
    likes['water'].evidence = 'あ' * 40
    assert lang == 'en' or len(render(lang, interests=likes).clauses[0]) <= 40
    likes['water'].status = 'inferred'
    r = render(lang, interests=likes)
    assert r.code == 'interest_inferred' and 'あ' * 10 not in r.text
    assert ('ありそう' if lang == 'ja' else 'may') in r.text
    likes['water'].evidence = None
    likes['water'].status = 'confirmed'
    assert render(lang, interests=likes).code == 'interest'
    assert render(lang, interests={'food': Interest(mean=1)}, season_tags=('autumn_leaves',)).code == 'season'
    r = render(lang, interests={'food': Interest(mean=1)})
    assert r.code == 'variety' and ('食' if lang == 'ja' else 'food') in r.text
    assert render(lang).code == 'none'


@pytest.mark.parametrize('lang', ['ja', 'en'])
@pytest.mark.parametrize('conditions,changes,start,mode,code', [
    ({}, {'weather': 0}, 2, 'rain', 'rain'),
    ({}, {'weather': 2, 'difficulty': 1, 'indoor_outdoor': 'outdoor'}, 2, 'rain', 'rain'),
    ({'youngest': 'preschool'}, {'difficulty': 1}, 2, 'fair', 'child'),
    ({'effort': 'easy'}, {'difficulty': 1}, 2, 'fair', 'effort'),
    ({'effort': 'hard'}, {'difficulty': 3}, 2, 'fair', 'effort'),
    ({'has_car': False}, {'access_modes': ('route_bus',)}, 2, 'fair', 'transit'),
    ({}, {}, 1, 'fair', 'lunch'),
    ({}, {'primary_tag': 'onsen'}, 2, 'fair', 'afternoon'),
    ({}, {'indoor_outdoor': 'outdoor'}, 0, 'fair', 'morning'),
    ({'has_75plus': True}, {'raw': {'accessibility': {'wheelchair': 'accessible'}}}, 2, 'fair', 'accessibility'),
    ({'wheelchair': True}, {'raw': {'accessibility': {'wheelchair': 'accessible'}}}, 2, 'fair', 'accessibility'),
    ({}, {}, 2, 'fair', 'duration'),
])
def test_secondary_table(lang, conditions, changes, start, mode, code):
    r = render(lang, cond=conditions, start=start, mode=mode, **changes)
    assert r.codes == [code]
    expected = {
        'rain': ('雨の予報でも楽しめます', 'Enjoyable even with rain forecast'),
        'child': ('お子さん連れでも30分〜45分で回れます', 'Manageable with children in 30 min–45 min'),
        'effort': ('体力『らく』に合わせて平らな道です', 'A flat route for your easy effort setting') if conditions.get('effort') == 'easy' else
                  ('体力『しっかり』に合わせて歩きごたえのある道です', 'A substantial walk for your hard effort setting'),
        'transit': ('車なしでも公共交通で行けます', 'Reachable by public transport without a car'),
        'lunch': ('昼の休憩をかねて', 'Doubles as a lunch break'),
        'afternoon': ('歩いたあとの午後の締めに', 'An afternoon finish after walking'),
        'morning': ('午前の明るいうちに', 'In the morning daylight'),
        'accessibility': ('段差が少ない道です', 'A route with few steps'),
        'duration': ('所要30分〜45分で、行程に収まるので', 'Fits the itinerary in 30 min–45 min'),
    }
    if code == 'rain' and changes.get('weather') == 2:
        expected['rain'] = ('雨でも短い散策で済みます', 'Only a short walk in the rain')
    assert r.clauses == [expected[code][lang == 'en']]
    assert r.code == 'none'


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_secondary_priority_and_negative_guards(lang):
    r = render(lang, interests={'water': Interest(mean=1, status='confirmed')},
               mode='rain', weather=1, difficulty=1,
               cond={'youngest': 'preschool', 'effort': 'easy', 'has_car': False}, access_modes=('train',))
    assert r.codes == ['interest', 'rain', 'child'] and len(r.clauses) == 3
    assert render(lang, cond={'wheelchair': True}).codes == ['duration']
    assert 'rain' not in render(lang, mode='rain', indoor_outdoor='outdoor').codes
    assert 'effort' not in render(lang, cond={'effort': 'hard'}, difficulty=1).codes
    assert 'transit' not in render(lang, cond={'has_car': False}, access_modes=('taxi',)).codes
    assert render(lang, secondary_tag='food', interests={'food': Interest(mean=1)}).code == 'interest_inferred'


def test_evidence_saved_only_from_speech_latest_and_chip_has_no_new_quote():
    st = state(DAY)
    args = PlanDayArgs(interest_changes=[InterestChange(tag='water', direction='like', strength='strong', evidence='滝が好き')])
    out = apply_args(args, st, '滝が好き。', DAY, D)
    assert out.state.interests['water'].evidence == '滝が好き'
    out = apply_args(args, st, '温泉へ行きたい', DAY, D)
    assert 'water' not in out.state.interests
    out = apply_args(PlanDayArgs(), st, 'もっと滝を', DAY, D)
    assert out.state.interests['water'].evidence == 'もっと滝を'
    p = plan(st, NOW, fair(DAY), PlanAction(kind='chip', chip_id='more:water'))
    assert p.plan_state.interests['water'].evidence is None
    out = apply_args(PlanDayArgs(), out.state, '滝が好き', DAY, D)
    assert out.state.interests['water'].evidence == '滝が好き'


def test_rain_plan_keeps_preference_main_clause():
    st = state(DAY)
    st.interests['food'] = Interest(mean=2, status='confirmed')
    p = plan(st, NOW, rain(DAY))
    reasons = [s.reason for s in p.slots if s.reason]
    assert any(r.code == 'interest' for r in reasons)
    assert all('rain' in r.codes for r in reasons)


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_inferred_party_uses_qualified_words(lang):
    st = state(DAY, youngest='preschool')
    st.conditions.youngest.status = 'inferred'
    ctx = PlanContext.build(D, st, NOW, fair(DAY))
    a = replace(D.activities['ACT-0214'], season_tags=(), difficulty=1, indoor_outdoor='indoor')
    r = reason_for(Item(act=a, start=2, span=1), ctx, 'fair', lang=lang)
    assert ('ようなので' if lang == 'ja' else 'seem') in r.text
    assert ('推定' if lang == 'ja' else 'inferred') in r.fits[0].label
    assert 'rain' not in render(lang, mode='rain', weather=2, difficulty=1,
                                band=3, indoor_outdoor='outdoor').codes
    assert 'rain' not in render(lang, mode='rain', weather=2, difficulty=1,
                                raw={'subcategory': 'レンタサイクル'}, indoor_outdoor='outdoor').codes


def test_evidence_keeps_original_english_and_removes_punctuation():
    args = PlanDayArgs(interest_changes=[InterestChange(tag='water', direction='like', strength='strong',
                                                     evidence='i LOVE waterfalls!')])
    out = apply_args(args, state(DAY), 'I love waterfalls!', DAY, D, lang='en')
    assert out.state.interests['water'].evidence == 'I love waterfalls'
    args.interest_changes[0].evidence = '滝' * 50
    out = apply_args(args, state(DAY), '滝' * 50, DAY, D)
    assert out.state.interests['water'].evidence == '滝' * 40


@pytest.mark.parametrize('lang,expected', [
    ('ja', '雨の予報でも楽しめます'), ('en', 'Enjoyable even with rain forecast')])
def test_exact_rain_clause_and_text_join(lang, expected):
    r = render(lang, mode='rain', weather=1, cond={'youngest': 'preschool'}, difficulty=1,
               interests={'water': Interest(mean=2, status='confirmed')})
    assert r.clauses[1].startswith(expected)
    assert r.text == ('. ' if lang == 'en' else '。').join(r.clauses)
    assert len(r.codes) == 3
