"""「◯◯を外して△△を入れて」の後半を、黙って捨てない"""

from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_plan_edit
from tests.support.planning_fakes import fair, state

D = get_planning_data()
NOW = datetime(2026, 10, 26, 10, tzinfo=JST)


def edit(text, lang, day=date(2026, 10, 29)):
    weather = fair(day, now=NOW)
    st = state(day, party_size=2, start_time=540, has_car=True)
    st.day.include = {"ACT-1001": "afternoon"}
    shown = plan(st, NOW, weather, lang=lang)
    turn = PlanTurn(plan_payload=shown.model_copy(deep=True), user_text=text, lang=lang, now=NOW, weather=weather)
    ops = ops_from_text(text, turn)
    p = run_plan_edit(ops, turn)
    return ops, p, [s.activity_id for s in p.slots if s.activity_id]


@pytest.mark.parametrize(
    "text,lang",
    [
        ("温泉を外して鮭に関するものを入れて", "ja"),
        ("温泉を外して、サケを入れて", "ja"),
        ("remove the hot spring and add something about salmon instead", "en"),
    ],
)
def test_wished_experience_is_added_when_it_is_decided(text, lang):
    ops, p, acts = edit(text, lang)
    assert [(o.op, o.target) for o in ops] == [("remove", "ACT-1001"), ("add", "ACT-0905")]
    assert "ACT-0905" in acts and "ACT-1001" not in acts


@pytest.mark.parametrize(
    "text,lang,said",
    [
        ("温泉を外してクレープ屋を入れて", "ja", "「クレープ屋」にぴったり当たる体験は見つかりませんでした"),
        ("remove the hot spring and add a wine bar", "en", 'I couldn\'t find an experience that matches "wine bar"'),
    ],
)
def test_wish_that_matches_nothing_is_said(text, lang, said):
    ops, p, acts = edit(text, lang)
    assert "ACT-1001" not in acts and said in p.change_note


@pytest.mark.parametrize(
    "text,lang,said",
    [
        ("温泉を外して鮭に関するものを入れて", "ja", "期間外"),
        ("remove the hot spring and add something about salmon instead", "en", "outside its season"),
    ],
)
def test_wish_out_of_season_says_so(text, lang, said):
    _, p, acts = edit(text, lang, day=date(2027, 6, 12))
    assert (
        "ACT-0905" not in acts
        and said in p.change_note
        and ("入れられませんでした" if lang == "ja" else "could not be added") in p.change_note
    )


def test_romaji_spelling_of_mototaki():
    from app.usecases.planning.read.edit_parse import mentions

    assert mentions("motodaki", D) == mentions("mototaki", D) == ["ACT-0106"]


@pytest.mark.parametrize(
    "clause", ["代わりに何か入れて", "別のものを入れて", "もう1つ入れて", "add something else", "add one more"]
)
def test_vague_requests_are_not_a_wish(clause):
    from app.usecases.planning.read.edit_parse import wish_word

    assert wish_word(clause) == ""


@pytest.mark.parametrize(
    "text,lang",
    [
        ("温泉を外して鮭が見られる場所を入れて", "ja"),
        ("温泉を外して鮭っぽいところを入れて", "ja"),
        ("温泉を外して鮭のイベントを入れて", "ja"),
        ("温泉を外して、鮭に関する体験を1つ入れて", "ja"),
        ("温泉を外して鮭が見たい", "ja"),
        ("鮭を入れて温泉を外して", "ja"),
        ("remove the hot spring and add a salmon experience", "en"),
        ("remove the hot spring and add a place to see salmon", "en"),
        ("remove the hot spring and add something salmon related", "en"),
        ("add salmon and remove the hot spring", "en"),
    ],
)
def test_wish_wording_is_cut_to_the_noun(text, lang):
    ops, p, acts = edit(text, lang)
    assert ("add", "ACT-0905") in [(o.op, o.target) for o in ops] and "ACT-0905" in acts and "ACT-1001" not in acts


@pytest.mark.parametrize(
    "text,lang",
    [
        ("温泉を外して、鮭は入れないで", "ja"),
        ("温泉を外して鮭は要らない", "ja"),
        ("remove the hot spring and don't add salmon", "en"),
        ("remove the hot spring, but don't include salmon", "en"),
    ],
)
def test_unwanted_thing_is_neither_added_nor_called_not_found(text, lang):
    ops, p, acts = edit(text, lang)
    assert (
        "ACT-0905" not in acts
        and "ACT-1001" not in acts
        and "見つかりませんでした" not in p.change_note
        and "couldn't find" not in p.change_note
    )


def test_two_wishes_are_both_read():
    ops, _, _ = edit("温泉を外して鮭と牧場を入れて", "ja")
    assert [(o.op, o.target) for o in ops] == [("remove", "ACT-1001"), ("add", "ACT-0905"), ("add", "ACT-0701")]
    ops, _, _ = edit("remove the hot spring, add salmon and soba", "en")
    assert ("add", "ACT-0707") in [(o.op, o.target) for o in ops]


@pytest.mark.parametrize("word", ["雨", "熊", "湖", "卵", "食堂", "公園", "sea", "hotel"])
def test_a_word_inside_another_name_or_description_is_not_a_match(word):
    from app.usecases.planning.read.edit_parse import EditContext, wish_activities

    ctx = EditContext(shown_ids=[], shown_titles={})
    assert wish_activities(word, ctx, D) == [(word, None)]


def test_named_waterfall_is_not_turned_into_any_waterfall():
    ops, _, _ = edit("丸池様を外して、元滝を入れて", "ja")
    assert ("add", "ACT-0106") in [(o.op, o.target) for o in ops]


def test_replace_with_a_wished_noun_uses_that_experience():
    _, p, acts = edit("温泉を鮭に変えて", "ja")
    assert "ACT-0905" in acts and "ACT-1001" not in acts


@pytest.mark.parametrize(
    "text", ["replace the hot spring with a place to see salmon", "swap the hot spring for something about salmon"]
)
def test_replace_with_wished_english_noun(text):
    _, _, acts = edit(text, "en")
    assert "ACT-0905" in acts and "ACT-1001" not in acts
