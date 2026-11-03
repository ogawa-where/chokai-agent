"""Selected places share coordinates with the existing origin/travel flow."""
import pytest
from app.crud.activity_store import get_planning_data
from app.usecases.places import search_places
from app.usecases.planning.origin import resolve_place, stated_origin
from app.usecases.planning.travel import origin_minutes


@pytest.mark.parametrize('query,label', [
    ('本荘キャンパス', '秋田県立大学 本荘キャンパス'),
    ('カダーレ', '文化交流館カダーレ'), ('かだーれ', '文化交流館カダーレ'),
    ('にかほ市役所', 'にかほ市役所'), ('由利本荘市役所', '由利本荘市役所'),
])
def test_named_places(query, label):
    found = search_places(query)
    assert found and label in found[0]['label']
    assert found[0]['lat'] and found[0]['lon']


def test_short_and_curated_priority():
    assert search_places('か') == []
    assert search_places('象潟')[0]['id'].startswith('ORG-')


def test_chat_and_selected_osm_id_travel():
    data = get_planning_data()
    origin = stated_origin('秋田県立大学本荘キャンパスから', data)
    assert origin.kind == 'place' and origin.ref.startswith('osm:')
    match = search_places('本荘キャンパス')[0]
    assert (origin.lat, origin.lon) == (match['lat'], match['lon'])
    selected = resolve_place(origin.ref, data)
    assert (selected.lat, selected.lon) == (origin.lat, origin.lon)
    minutes, estimated = origin_minutes(data, selected, next(iter(data.sites)))
    assert minutes > 0


@pytest.mark.parametrize('query', ['はらいがわ', 'ﾊﾗｲｶﾞﾜ', 'ＨＡＲＡＩＧＡＷＡ'])
def test_readings_and_width(query):
    assert search_places(query)[0]['id'] == 'ORG-0014'


def test_alias_label_survives_id_selection():
    data = get_planning_data()
    found = search_places('にかほ市役所')[0]
    assert resolve_place(found['id'], data).label == 'にかほ市役所'


def test_nearby_names_are_deduplicated(monkeypatch):
    from types import SimpleNamespace
    from app.usecases import places
    rows = [dict(name='試験施設', name_kana='', name_en='', kind='amenity=community_centre', lat=39.0, lon=140.0, osm='way/1'),
            dict(name='試験施設', name_kana='', name_en='', kind='amenity=community_centre', lat=39.001, lon=140.0, osm='node/2'),
            dict(name='試験施設', name_kana='', name_en='', kind='amenity=community_centre', lat=39.01, lon=140.0, osm='node/3')]
    monkeypatch.setattr(places, '_osm', lambda _: (rows, []))
    assert len(search_places('試験施設', data=SimpleNamespace(origins=[]))) == 2


@pytest.mark.asyncio
async def test_chat_origin_is_saved_in_plan_state():
    from datetime import datetime
    from app.core.settings import Settings
    from app.schemas.plan import PlanPayload, Question
    from app.usecases import plan_day
    from app.usecases.planning.dates import JST
    from planning_fakes import fair, state
    now = datetime(2026, 11, 3, 8, tzinfo=JST)
    st = state(now.date(), party_size=2, has_car=True, start_time=600, end_time=960, effort='normal')
    st.intake = True
    st.asked = ['values', 'experience', 'stay', 'agentq_stop_requested']
    shown = PlanPayload(status='need_question', plan_state=st, question=Question(key='origin', text='?', options=[]))
    result = await plan_day.run_plan_day(plan_day.PlanDayArgs(), plan_day.PlanTurn(
        plan_payload=shown, user_text='秋田県立大学本荘キャンパスから', now=now,
        weather=fair(now.date()), lang='ja', intake_questions=True),
        Settings(question_writer=False, intake_questions=True))
    assert result.plan_state.origin.ref.startswith('osm:')
    assert result.plan_state.origin.label == '秋田県立大学 本荘キャンパス'
