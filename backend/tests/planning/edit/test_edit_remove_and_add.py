"""外して入れる依頼（読点なし）と、入れたいものが入らないときに頼んでいないものを足さない。"""

import pytest

from tests.support.plan_edit_support import acts, run, shown_plan


@pytest.mark.parametrize(
    "text", ["温泉を外して滝を入れて", "温泉を外して、滝を入れて", "温泉をはずして滝を入れて", "温泉を外して滝も入れて"]
)
def test_remove_then_add_without_a_comma_reads_both(text):
    ops, result, _ = run(text, "ja")
    assert [o.op for o in ops] == ["remove", "add"]
    assert "ACT-1001" not in acts(result)


@pytest.mark.parametrize(
    "text,lang",
    [
        ("温泉を外してカヤックを入れて", "ja"),
        ("温泉を外してそばを入れて", "ja"),
        ("remove the hot spring and add kayaking", "en"),
        ("remove the hot spring and add soba", "en"),
    ],
)
def test_a_wish_that_cannot_be_added_does_not_bring_in_something_unasked(text, lang):
    shown, weather = shown_plan(lang)
    before = set(acts(shown))
    _, result, _ = run(text, lang, shown, weather)
    after = set(acts(result))
    assert "ACT-1001" not in after
    assert after - before == set(), f"頼んでいない体験が入った: {after - before}"
    assert result.change_note


@pytest.mark.parametrize(
    "text,lang",
    [
        ("温泉は残して", "ja"),
        ("温泉は残して滝を入れて", "ja"),
        ("keep the hot spring", "en"),
        ("keep the hot spring and add a waterfall", "en"),
    ],
)
def test_keeping_is_not_read_as_removing(text, lang):
    _, result, _ = run(text, lang)
    assert "ACT-1001" in acts(result)


@pytest.mark.parametrize(
    "lang,remove,back",
    [
        ("ja", "温泉を外して", "温泉を戻して"),
        ("ja", "温泉を外したい", "やっぱり温泉を入れて"),
        ("en", "remove the hot spring", "put the hot spring back"),
    ],
)
def test_removing_again_after_putting_back_says_what_was_done(lang, remove, back):
    """外す→戻す→また外す：前と同じ返答になっても、実際に変えたなら「今のプランを残します」に言い換えない。"""
    shown, weather = shown_plan(lang)
    _, first, _ = run(remove, lang, shown, weather)
    _, restored, _ = run(back, lang, first, weather)
    _, again, _ = run(remove, lang, restored, weather)
    assert "ACT-1001" in acts(restored) and "ACT-1001" not in acts(again)
    assert again.change_note == first.change_note
    assert "ACT-1001" in acts(run(back, lang, again, weather)[1])
    assert "選び直す間" not in restored.change_note and "stays while you choose" not in restored.change_note


@pytest.mark.parametrize(
    "lang,remove,back",
    [("ja", "温泉を外して", "温泉を戻して"), ("en", "remove the hot spring", "put the hot spring back")],
)
def test_the_chat_text_of_a_repeated_removal_is_the_real_reply(lang, remove, back):
    """会話に出す文も、前と同じ文だからと「プランを更新しました」に変えない（行程が変わったので）。"""
    from app.usecases.chat_turn.plan_narration import raw_chat_plan_text
    from tests.support.plan_edit_support import turn_for

    shown, weather = shown_plan(lang)
    _, first, _ = run(remove, lang, shown, weather)
    _, restored, _ = run(back, lang, first, weather)
    turn = turn_for(restored, weather, remove, lang)
    turn.prev_assistant = first.change_note
    turn.recent_assistant = [first.change_note]
    _, again, _ = run(remove, lang, restored, weather)
    text = raw_chat_plan_text(again, turn, None)
    assert text == again.edit_result["reply"] and "ACT-1001" not in acts(again)
    from app.usecases.chat_turn.plan_narration import base_chat_plan_text

    assert base_chat_plan_text(again, turn, None) == again.edit_result["reply"]
    assert text not in ("プランを更新しました。", "I updated the plan.")


@pytest.mark.parametrize(
    "text,lang",
    [("温泉をカヤックに替えて", "ja"), ("温泉をそばに替えて", "ja"), ("replace the hot spring with kayaking", "en")],
)
def test_a_replacement_that_cannot_be_added_does_not_bring_in_something_unasked(text, lang):
    """替える先が入らないとき（季節外など）、外した空きに頼んでいない体験を足さない。理由を言う。"""
    shown, weather = shown_plan(lang)
    before = set(acts(shown))
    ops, result, _ = run(text, lang, shown, weather)
    assert any(o.op == "replace" for o in ops)
    after = set(acts(result))
    assert after - before == set(), f"頼んでいない体験が入った: {after - before}"
    assert result.change_note


@pytest.mark.parametrize(
    "text,lang", [("温泉をカヤックに替えて", "ja"), ("replace the hot spring with kayaking", "en")]
)
def test_a_replacement_that_cannot_be_added_says_why(text, lang):
    _, result, _ = run(text, lang)
    assert ("入れられませんでした" in result.change_note) or ("could not be added" in result.change_note)
