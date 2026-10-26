"""直しは試し組みで確かめ、案を選ぶまで行程を変えない。"""
import pytest
from test_planning_edit_engine import setup, run, D, DAY, NOW, NATURE
from planning_fakes import fair
from app.usecases.planning.edit_parse import EditSpec
from app.usecases.planning.edits import run_edit


def edit(spec, shown=None):
    shown = shown or run(setup())
    return run_edit(spec, shown.plan_state, shown, NOW, fair(DAY, now=NOW), D)


@pytest.mark.parametrize('spec', [EditSpec(op='add_one'), EditSpec(op='add_one', tags=NATURE), EditSpec(op='add', target='ACT-1001'), EditSpec(op='move', target='ACT-1001', when='evening')])
def test_offers_preserve_rows_and_can_be_applied(spec):
    before = run(setup())
    result = edit(spec, before)
    assert result.status == 'offered'
    assert result.payload.slots == before.slots
    for _, option in result.options:
        if option:
            accepted = edit(option, result.payload)
            assert accepted.status == 'applied'
    assert all(word not in result.text for word in ('プランは変わりませんでした', '多めに', '最も近い数'))


def test_extend():
    result = edit(EditSpec(op='extend', until=1140))
    assert result.status == 'applied'
    assert result.payload.return_leg.time <= '19:00'
    assert all(s.end <= '16:44' for s in result.payload.slots if s.activity_id and D.activities[s.activity_id].indoor_outdoor != 'indoor')


@pytest.mark.parametrize('spec', [
    EditSpec(op='remove', target='ACT-1001'),
    EditSpec(op='replace', target='ACT-1001', with_id='ACT-1006'),
    EditSpec(op='replace', target='ACT-1001', tags=NATURE),
    EditSpec(op='move', target='ACT-1001', when='morning'),
    EditSpec(op='shorten', until=960),
    EditSpec(op='keep', keep=['ACT-1001']),
    EditSpec(op='add', target='ACT-1006'),
])
def test_intents_do_not_mutate_input(spec):
    before = run(setup(540))
    saved = before.model_dump()
    result = edit(spec, before)
    assert result.status in ('applied', 'offered', 'refused')
    assert before.model_dump() == saved
    if result.status == 'applied':
        ids = {s.activity_id for s in result.payload.slots}
        if spec.op in ('remove', 'replace'):
            assert spec.target not in ids
        if spec.op == 'add':
            assert spec.target in ids
    for _, option in result.options:
        if option:
            assert edit(option, result.payload).status == 'applied'


@pytest.mark.parametrize('spec', [
    EditSpec(op='replace', target='ACT-1001', with_id='ACT-0214'),
    EditSpec(op='replace', target='ACT-1001', tags=NATURE),
])
def test_replacements_apply(spec):
    result = edit(spec)
    assert result.status == 'applied'
    assert 'ACT-1001' not in {s.activity_id for s in result.payload.slots}
    assert 'に替えました' in result.text


def test_move_morning_with_earlier_start():
    before = run(setup())
    result = run_edit(EditSpec(op='move', target='ACT-1001', when='morning'), setup(540), before, NOW, fair(DAY, now=NOW), D)
    assert result.status == 'applied'
    bath = next(s for s in result.payload.slots if s.activity_id == 'ACT-1001')
    assert bath.start < '12:00'


def test_offer_keeps_updated_conditions_and_unmodified_input():
    before = run(setup())
    changed = before.plan_state.model_copy(deep=True)
    changed.conditions.party_size.value = 2
    result = run_edit(EditSpec(op='add_one', tags=NATURE), changed, before, NOW, fair(DAY, now=NOW), D)
    assert result.status == 'offered'
    assert result.payload.plan_state.conditions.party_size.value == 2
    assert result.payload.slots == before.slots
    assert before.plan_state.conditions.party_size.value == 3


def test_plan_day_tool_accepts_every_schema_property():
    """計画39 の実機：schema に edit を足したのにツールの関数が受けず、plan_day が毎回失敗した。"""
    import inspect
    from app.usecases.plan_day import PLAN_DAY_SCHEMA
    from app.usecases.tools import plan_day
    params = set(inspect.signature(plan_day.coroutine).parameters)
    assert set(PLAN_DAY_SCHEMA["properties"]) <= params
