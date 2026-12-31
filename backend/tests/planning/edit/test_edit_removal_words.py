"""「外して」以外の言い方で外す依頼と、外した体験を「戻して」で戻す依頼"""

import pytest

from app.usecases.dialogue.edit_requested import edit_requested
from app.usecases.planning.read.edit_parse import is_edit_request
from app.usecases.planning.read.edit_request import ops_from_text
from tests.support.plan_edit_support import acts, run, shown_plan, turn_for

REMOVE_JA = [
    "温泉を外したい",
    "温泉はやめたい",
    "温泉はいらない",
    "温泉は要らない",
    "温泉は不要です",
    "温泉は省いて",
    "温泉を抜いて",
    "温泉を削って",
    "温泉を消して",
    "温泉をキャンセルして",
    "温泉は行かなくていい",
    "温泉はパスで",
    "温泉はなしにして",
    "温泉を除いて",
    "温泉をはずして",
    "温泉はやめておきます",
    "あぽん西浜はいらない",
    "あぽん西浜をやめたい",
]
REMOVE_EN = [
    "I'd like to drop the hot spring",
    "no hot spring please",
    "I don't want the hot spring",
    "I don't need the hot spring",
    "Let's skip the hot spring",
    "Take the hot spring out",
    "Cut the hot spring",
    "Get rid of the hot spring",
    "Delete the hot spring",
    "Please leave out the hot spring",
    "I'd rather skip the hot spring",
    "No onsen",
    "No hot spring for me",
    "Scratch the hot spring",
    "Without the hot spring please",
    "Let's not do the hot spring",
    "We don't want to go to the hot spring",
]


@pytest.mark.parametrize("text,lang", [(t, "ja") for t in REMOVE_JA] + [(t, "en") for t in REMOVE_EN])
def test_other_ways_of_asking_to_remove_are_read(text, lang):
    shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    assert edit_requested(turn)
    ops, result, _ = run(text, lang, shown, weather)
    assert [(o.op, o.target) for o in ops] == [("remove", "ACT-1001")]
    assert "ACT-1001" not in acts(result)


@pytest.mark.parametrize(
    "text,lang",
    [
        ("温泉は外さないで", "ja"),
        ("温泉をやめないで", "ja"),
        ("あぽん西浜は外さないでね", "ja"),
        ("Don't remove the hot spring", "en"),
        ("Don't drop the hot spring", "en"),
        ("Do not skip the hot spring", "en"),
        ("please don't take out the hot spring", "en"),
        ("Never remove the hot spring", "en"),
    ],
)
def test_refusing_to_remove_is_not_read_as_removing(text, lang):
    shown, weather = shown_plan(lang)
    assert not any(o.op == "remove" for o in ops_from_text(text, turn_for(shown, weather, text, lang)))
    assert not is_edit_request(text, lang)
    assert not edit_requested(turn_for(shown, weather, text, lang))
    _, result, _ = run(text, lang, shown, weather)
    assert "ACT-1001" in acts(result)


@pytest.mark.parametrize(
    "text",
    ["お昼はいらない", "ランチは不要です", "No lunch", "I do not need lunch", "雨はいらない", "no stairs please"],
)
def test_weak_removal_words_need_a_kind_or_a_name(text):
    assert not any(o.op == "remove" for o in ops_from_text(text, turn_for(*shown_plan("ja"), text, "ja")))


@pytest.mark.parametrize(
    "first,second,lang",
    [
        ("温泉を外して", "やっぱり温泉を戻して", "ja"),
        ("あぽん西浜を外して", "あぽん西浜を戻して", "ja"),
        ("温泉を外して", "それを戻して", "ja"),
        ("温泉を外して", "やっぱり入れて", "ja"),
        ("remove the hot spring", "put the hot spring back", "en"),
        ("remove the hot spring", "Actually, add the hot spring back", "en"),
        ("Remove Apon Nishihama", "bring it back", "en"),
    ],
)
def test_a_removed_experience_can_be_put_back(first, second, lang):
    shown, weather = shown_plan(lang)
    _, removed, _ = run(first, lang, shown, weather)
    assert "ACT-1001" not in acts(removed) and [d.id for d in removed.plan_state.dismissed] == ["ACT-1001"]
    turn = turn_for(removed, weather, second, lang)
    assert edit_requested(turn)
    ops, back, _ = run(second, lang, removed, weather)
    assert [(o.op, o.target) for o in ops] == [("add", "ACT-1001")]
    assert "ACT-1001" in acts(back) and back.plan_state.dismissed == []


def test_putting_back_something_never_removed_or_the_whole_plan_is_not_a_restore():
    shown, weather = shown_plan("ja")
    for text in ("温泉を戻して", "元に戻して"):
        assert not any(o.op == "add" for o in ops_from_text(text, turn_for(shown, weather, text, "ja")))
    _, removed, _ = run("温泉を外して", "ja", shown, weather)
    assert not any(o.op == "add" for o in ops_from_text("元に戻して", turn_for(removed, weather, "元に戻して", "ja")))
