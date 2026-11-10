"""全角のピリオド・カンマ（．，）で書かれた発話も、句点・読点と同じに読む。"""
import asyncio
from datetime import datetime, timezone

import pytest

from app.crud.repos_memory import MemoryRepos
from app.usecases import conversations
from app.usecases.plan_day import PlanTurn, PlanDayArgs, run_plan_day, normalize_punctuation, is_question
from app.usecases.planning.edit_ops import ops_from_text
from app.usecases.planning.origin import destination_phrase, stated_destination, stated_origin
from planning_fakes import fair
from test_destination import D, DAY, NOW, ready, plan
from test_planning_edit_engine import setup, run
import test_plan52_edit_ops as edit_tests


@pytest.mark.parametrize('text', ['到着を羽後本荘駅にしてください．', '到着を由利本荘駅にしたいです．'])
def test_destination_with_fullwidth_period(text):
    assert destination_phrase(text) in ('羽後本荘駅', '由利本荘駅')
    assert stated_destination(text, D).ref == 'ORG-0023'
    assert stated_destination(PlanTurn(user_text=text).user_text, D).ref == 'ORG-0023'


def test_arrival_changes_the_same_with_fullwidth_period():
    shown = plan(ready(), NOW, fair(DAY), data=D)
    results = []
    for text in ('到着を羽後本荘駅にしてください。', '到着を羽後本荘駅にしてください．'):
        turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY))
        result = asyncio.run(run_plan_day(PlanDayArgs(), turn))
        assert result.plan_state.destination.ref == 'ORG-0023'
        assert '羽後本荘駅にしました' in result.change_note
        assert 'エリアだけ' not in result.change_note  # 地域だけで組み直す答えにならない
        results.append(result)
    assert results[0].change_note == results[1].change_note
    assert results[0].plan_state.conditions == results[1].plan_state.conditions


def test_edit_matches_ideographic_punctuation():
    base = '減らしてください。'
    alt = '減らしてください．'
    t = edit_tests.turn(text=alt)
    assert [o.op for o in ops_from_text(t.user_text, t)] == [o.op for o in ops_from_text(base, edit_tests.turn(text=base))]
    pair_a = 'あぽん西浜を外して，丸池様も入れて．'
    pair_b = 'あぽん西浜を外して、丸池様も入れて。'
    ops_a = [(o.op, o.target) for o in ops_from_text(PlanTurn(user_text=pair_a).user_text, edit_tests.turn(text=pair_a))]
    ops_b = [(o.op, o.target) for o in ops_from_text(pair_b, edit_tests.turn(text=pair_b))]
    assert ops_a == ops_b and ops_a


def test_origin_statement_same():
    a = PlanTurn(user_text='明日，道の駅象潟から出発して滝へ行く．').user_text
    b = '明日、道の駅象潟から出発して滝へ行く。'
    assert stated_origin(a, D).ref == stated_origin(b, D).ref == 'ORG-0001'


def test_question_same():
    a = PlanTurn(user_text='丸池様はどんなところですか．').user_text
    b = '丸池様はどんなところですか。'
    assert a == b and is_question(a) == is_question(b)


@pytest.mark.parametrize('text', ['9．5km歩きたい', '10．30に出発', '1，000円まで', '９．５ｋｍ'])
def test_digits_untouched(text):
    assert normalize_punctuation(text) == text
    assert PlanTurn(user_text=text).user_text == text


def test_only_the_two_marks():
    assert normalize_punctuation('歩く．食べる，休む．') == '歩く。食べる、休む。'
    assert normalize_punctuation('ＡＢＣ　１２３') == 'ＡＢＣ　１２３'


def test_stored_message_stays_raw():
    async def go():
        repos = MemoryRepos()
        user = await repos.create_user('punct', '試験', 'ja')
        raw = '到着を羽後本荘駅にしてください．'
        prep = await conversations.prepare_turn(repos, user, None, raw, datetime.now(timezone.utc))
        saved = await repos.list_messages(prep.conversation.id)
        assert saved[-1].content == raw
    asyncio.run(go())
