"""全角のピリオド・カンマ（．，）で書かれた発話も、句点・読点と同じに読む。"""

import asyncio
from datetime import UTC, datetime, timezone

import pytest

import tests.support.edit_ops_support as edit_tests
from app.crud.repos_memory import MemoryRepos
from app.usecases.planning.core.origin import destination_phrase, stated_destination, stated_origin
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn, normalize_punctuation
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.read.request_kind import is_question
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.records import conversations, turn_prep
from tests.support.destination_support import DAY, NOW, ready
from tests.support.planning_edit_engine_support import run, setup
from tests.support.planning_fakes import D, fair


@pytest.mark.parametrize("text", ["到着を羽後本荘駅にしてください．", "到着を由利本荘駅にしたいです．"])
def test_destination_with_fullwidth_period(text):
    assert destination_phrase(text) in ("羽後本荘駅", "由利本荘駅")
    assert stated_destination(text, D).ref == "ORG-0023"
    assert stated_destination(PlanTurn(user_text=text).user_text, D).ref == "ORG-0023"


def _stops(payload):
    return [(x.slot, x.activity_id, x.title, x.lunch.spot_id if x.lunch else None) for x in payload.slots]


def _turn(shown, text):
    turn = PlanTurn(plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY))
    return asyncio.run(run_plan_day(PlanDayArgs(), turn))


@pytest.mark.parametrize("mark", ["。", "．"])
def test_arrival_changes_only_the_arrival(mark):
    shown = plan(ready(), NOW, fair(DAY), data=D)
    result = _turn(shown, f"到着を羽後本荘駅にしてください{mark}")
    assert result.plan_state.destination.ref == "ORG-0023"
    assert result.plan_state.conditions.areas.value == []
    assert _stops(result) == _stops(shown)  # 立ち寄り・順番・お昼はそのまま
    assert "地域内で" not in result.change_note and "エリアだけ" not in result.change_note
    assert result.change_note == "到着地を羽後本荘駅にしました。行程も時刻もそのままです。帰着は16:35です。"
    assert shown.return_leg.time == "16:15" and result.return_leg.time == "16:35"  # 変わるのは帰りの時刻だけ


@pytest.mark.parametrize("mark", ["。", "．"])
@pytest.mark.parametrize("text", ["出発を羽後本荘駅にしてください", "象潟駅から出発します"])
def test_departure_statement_sets_no_area(text, mark):
    shown = plan(ready(), NOW, fair(DAY), data=D)
    result = _turn(shown, text + mark)
    assert result.plan_state.conditions.areas.value == []
    if text.startswith("象潟駅"):
        assert _stops(result) == _stops(shown)
    else:  # 出発地が遠い羽後本荘駅になれば、時間が合う立ち寄りは変わる
        assert result.plan_state.origin is not None and result.plan_state.origin.ref == "ORG-0023"


@pytest.mark.parametrize("mark", ["。", "．"])
@pytest.mark.parametrize("text", ["本荘のあたりで回りたい", "由利本荘で組んでください"])
def test_area_sentences_still_set_area(text, mark):
    from app.usecases.planning.read.area_mentions import area_mentions

    assert area_mentions(PlanTurn(user_text=text + mark).user_text, D)
    fresh = asyncio.run(run_plan_day(PlanDayArgs(), PlanTurn(user_text=text + mark, now=NOW, weather=fair(DAY))))
    assert "honjo_yurihara" in fresh.plan_state.conditions.areas.value
    shown = plan(ready(), NOW, fair(DAY), data=D)
    result = _turn(shown, text + mark)
    assert result.plan_state.conditions.areas.value == _turn(shown, text + "。").plan_state.conditions.areas.value


def test_edit_matches_ideographic_punctuation():
    base = "減らしてください。"
    alt = "減らしてください．"
    t = edit_tests.turn(text=alt)
    assert [o.op for o in ops_from_text(t.user_text, t)] == [
        o.op for o in ops_from_text(base, edit_tests.turn(text=base))
    ]
    pair_a = "あぽん西浜を外して，丸池様も入れて．"
    pair_b = "あぽん西浜を外して、丸池様も入れて。"
    ops_a = [
        (o.op, o.target) for o in ops_from_text(PlanTurn(user_text=pair_a).user_text, edit_tests.turn(text=pair_a))
    ]
    ops_b = [(o.op, o.target) for o in ops_from_text(pair_b, edit_tests.turn(text=pair_b))]
    assert ops_a == ops_b and ops_a


def test_origin_statement_same():
    a = PlanTurn(user_text="明日，道の駅象潟から出発して滝へ行く．").user_text
    b = "明日、道の駅象潟から出発して滝へ行く。"
    assert stated_origin(a, D).ref == stated_origin(b, D).ref == "ORG-0001"


def test_question_same():
    a = PlanTurn(user_text="丸池様はどんなところですか．").user_text
    b = "丸池様はどんなところですか。"
    assert a == b and is_question(a) == is_question(b)


@pytest.mark.parametrize("text", ["9．5km歩きたい", "10．30に出発", "1，000円まで", "９．５ｋｍ"])
def test_digits_untouched(text):
    assert normalize_punctuation(text) == text
    assert PlanTurn(user_text=text).user_text == text


def test_only_the_two_marks():
    assert normalize_punctuation("歩く．食べる，休む．") == "歩く。食べる、休む。"
    assert normalize_punctuation("ＡＢＣ　１２３") == "ＡＢＣ　１２３"


def test_stored_message_stays_raw():
    async def go():
        repos = MemoryRepos()
        user = await repos.create_user("punct", "試験", "ja")
        raw = "到着を羽後本荘駅にしてください．"
        prep = await turn_prep.prepare_turn(repos, user, None, raw, datetime.now(UTC))
        saved = await repos.list_messages(prep.conversation.id)
        assert saved[-1].content == raw

    asyncio.run(go())
