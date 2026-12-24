"""Real planner, fixture weather, no LLM or network."""
import re
from datetime import date, datetime

from planning_fakes import fair, rain, state

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.core.dates import JST
from app.usecases.planning.run.engine import plan

JA = re.compile(r'[ぁ-ゖァ-ヺ一-龯]')
# Metadata/actions are not prose. Origin/destination labels are checked separately.
HIDDEN = {'plan_state', 'weekday_ja', 'action', 'value_tags', 'debug', 'edit_result',
          'url', 'maps_url', 'id', 'activity_id', 'rule_id', 'merged_rule_ids',
          'source', 'alternatives', 'key', 'code', 'codes', 'value', 'rule_ids'}

def display_strings(value, path=''):
    if isinstance(value, dict):
        for key, child in value.items():
            if key not in HIDDEN and not (path == '.weather' and key == 'text'):
                yield from display_strings(child, f'{path}.{key}')
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from display_strings(child, f'{path}[{index}]')
    elif isinstance(value, str):
        yield path, value


def test_three_english_plans_have_no_japanese_on_screen():
    data = get_planning_data()
    day = date(2026, 10, 26)
    now = datetime(2026, 10, 26, 8, tzinfo=JST)
    for weather, areas, pin in [(fair(day), ['kisakata_nakajimadai'], False),
                                (rain(day), ['kisakata_nakajimadai'], True),
                                (fair(day), ['yuza'], False)]:
        st = state(day, start_time=540, end_time=960, has_car=True, areas=areas)
        if pin:
            activity = data.activities['ACT-1002']
            st.pinned = {'morning': activity.id}
        payload = plan(st, now, weather, None, data, 'en')
        assert payload.status == 'ok'
        assert any(s.kind == 'activity' for s in payload.slots)
        if pin:
            assert any(s.activity_id == 'ACT-1002' for s in payload.slots)
        shown = list(display_strings(payload.model_dump(mode='json')))
        for name in ('origin', 'destination'):
            point = getattr(payload.plan_state, name, None)
            if point:
                shown.append((f'plan_state.{name}.label', point.label))
        assert [(path, text) for path, text in shown if JA.search(text)] == []
