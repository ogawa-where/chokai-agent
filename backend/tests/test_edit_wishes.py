"""「◯◯を外して△△を入れて」の後半を、黙って捨てない（実 LLM 確認 2026-12-14）。"""
from datetime import date, datetime

import pytest
from planning_fakes import fair, state

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_plan_edit

D = get_planning_data()
NOW = datetime(2026, 10, 26, 10, tzinfo=JST)


def edit(text, lang, day=date(2026, 10, 29)):
    weather = fair(day, now=NOW)
    st = state(day, party_size=2, start_time=540, has_car=True)
    st.day.include = {'ACT-1001': 'afternoon'}
    shown = plan(st, NOW, weather, lang=lang)
    turn = PlanTurn(plan_payload=shown.model_copy(deep=True), user_text=text, lang=lang, now=NOW, weather=weather)
    ops = ops_from_text(text, turn)
    p = run_plan_edit(ops, turn)
    return ops, p, [s.activity_id for s in p.slots if s.activity_id]


@pytest.mark.parametrize('text,lang', [
    ('温泉を外して鮭に関するものを入れて', 'ja'), ('温泉を外して、サケを入れて', 'ja'),
    ('remove the hot spring and add something about salmon instead', 'en'),
])
def test_wished_experience_is_added_when_it_is_decided(text, lang):
    ops, p, acts = edit(text, lang)
    assert [(o.op, o.target) for o in ops] == [('remove', 'ACT-1001'), ('add', 'ACT-0905')]
    assert 'ACT-0905' in acts and 'ACT-1001' not in acts


@pytest.mark.parametrize('text,lang,said', [
    ('温泉を外してクレープ屋を入れて', 'ja', '「クレープ屋」にぴったり当たる体験は見つかりませんでした'),
    ('remove the hot spring and add a wine bar', 'en', 'I couldn\'t find an experience that matches "wine bar"'),
])
def test_wish_that_matches_nothing_is_said(text, lang, said):
    ops, p, acts = edit(text, lang)
    assert 'ACT-1001' not in acts and said in p.change_note


@pytest.mark.parametrize('text,lang,said', [
    ('温泉を外して鮭に関するものを入れて', 'ja', '期間外'),
    ('remove the hot spring and add something about salmon instead', 'en', 'outside its season'),
])
def test_wish_out_of_season_says_so(text, lang, said):
    _, p, acts = edit(text, lang, day=date(2027, 6, 12))
    assert 'ACT-0905' not in acts and said in p.change_note and ('入れられませんでした' if lang == 'ja' else 'could not be added') in p.change_note


def test_romaji_spelling_of_mototaki():
    from app.usecases.planning.read.edit_parse import mentions
    assert mentions('motodaki', D) == mentions('mototaki', D) == ['ACT-0106']


@pytest.mark.parametrize('clause', ['代わりに何か入れて', '別のものを入れて', 'もう1つ入れて', 'add something else', 'add one more'])
def test_vague_requests_are_not_a_wish(clause):
    from app.usecases.planning.read.edit_parse import wish_word
    assert wish_word(clause) == ''
