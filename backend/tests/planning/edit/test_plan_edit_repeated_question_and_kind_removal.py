"""プランの編集の粗の回帰：同じ聞き返しの繰り返し・入らない理由のあとの代わりの案・種類の語で外す"""

import pytest

from tests.support.plan_edit_support import acts, run, turn_for
from tests.support.planning_fakes import D


@pytest.mark.parametrize("text,lang", [("馬を入れて", "ja"), ("温泉を外して馬を入れて", "ja")])
def test_the_same_question_twice_lists_the_candidates_again(text, lang):
    from app.usecases.chat_turn.plan_narration import base_chat_plan_text

    _, first, turn0 = run(text, lang)
    weather = turn0.weather
    turn = turn_for(first, weather, text, lang)
    turn.prev_assistant = first.change_note
    turn.recent_assistant = [first.change_note]
    _, again, _ = run(text, lang, first, weather)
    assert again.question is not None and again.question.key == "wish"
    out = base_chat_plan_text(again, turn, None)
    assert D.activities["ACT-0702"].name(lang) in out and "このまま" not in out and "さきほど" not in out


@pytest.mark.parametrize(
    "text,lang,blocked",
    [("温泉をカヤックに替えて", "ja", "ACT-0302"), ("replace the hot spring with kayaking", "en", "ACT-0302")],
)
def test_a_wish_that_cannot_be_added_offers_what_can_be_added_today(text, lang, blocked):
    """入らない理由を言ったあと、同じ種類・タグで今日入れられるものを案として出す（プランには足さない）。"""
    from app.usecases.planning.core.gates import evaluate
    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.core.turn_args import EditSpec
    from tests.support.plan_edit_support import NOW, shown_plan

    shown, weather = shown_plan(lang)
    _, result, turn = run(text, lang, shown, weather)
    note = result.change_note
    assert D.activities[blocked].name(lang) in note
    assert set(acts(result)) - set(acts(shown)) == set()
    q = result.question
    assert q is not None and q.key == "wish"
    ctx = PlanContext.build(D, result.plan_state, NOW, weather)
    want = D.activities[blocked]
    for o in q.options:
        a = D.activities[EditSpec.loads(o.action.value).target]
        assert a.id not in acts(result) and a.id != blocked and evaluate(a, ctx, rain_mode=False).block is None
        assert want.raw.get("subcategory") == a.raw.get("subcategory") or want.primary_tag == a.primary_tag
    assert all(D.activities[EditSpec.loads(o.action.value).target].name(lang) in note for o in q.options)
    assert note.index(D.activities[blocked].name(lang)) < note.index(
        D.activities[EditSpec.loads(q.options[0].action.value).target].name(lang)
    )


@pytest.mark.parametrize(
    "text,lang", [("温泉を外してそばを入れて", "ja"), ("remove the hot spring and add soba", "en")]
)
def test_no_offer_when_nothing_of_the_kind_can_be_added(text, lang):
    _, result, _ = run(text, lang)
    assert result.question is None and D.activities["ACT-0707"].name(lang) in result.change_note


@pytest.mark.parametrize(
    "text,lang,word",
    [
        ("海は外して", "ja", "海"),
        ("海をはずしたい", "ja", "海"),
        ("remove the sea", "en", "sea"),
        ("no sea", "en", "sea"),
        ("神社は外して", "ja", "神社"),
    ],
)
def test_removing_by_a_kind_word_needs_an_experience_that_matches_the_word(text, lang, word):
    """種類の語で外すときも、入れる側と同じに語が名前か subcategory に当たる体験だけ。水のタグだけの丸池様（池）は外さない。"""
    from tests.support.plan_edit_support import shown_plan

    shown, weather = shown_plan(lang)
    assert "ACT-0214" in acts(shown)
    _, result, _ = run(text, lang, shown, weather)
    assert acts(result) == acts(shown)
    assert word in result.change_note and (
        "入っていません" in result.change_note or "nothing to remove" in result.change_note
    )


@pytest.mark.parametrize(
    "text,lang,gone",
    [
        ("温泉は外して", "ja", "ACT-1001"),
        ("remove the hot spring", "en", "ACT-1001"),
        ("池は外して", "ja", "ACT-0214"),
        ("海と温泉は外して", "ja", "ACT-1001"),
    ],
)
def test_removing_by_a_kind_word_still_removes_what_matches(text, lang, gone):
    from tests.support.plan_edit_support import shown_plan

    shown, weather = shown_plan(lang)
    _, result, _ = run(text, lang, shown, weather)
    assert gone not in acts(result) and gone in acts(shown)


@pytest.mark.parametrize(
    "text,lang,removal", [("カヤックを入れて", "ja", "温泉を外して"), ("add kayaking", "en", "remove the hot spring")]
)
def test_a_single_wish_that_cannot_be_added_says_why_and_offers_what_can(text, lang, removal):
    """入れたい体験が1つに決まるが季節外のとき、「この直しが入りません」ではなく入らない理由を言い、空きがあれば同じ種類の入れられるものを案に出す。"""
    from tests.support.plan_edit_support import shown_plan

    shown, weather = shown_plan(lang)
    name = D.activities["ACT-0302"].name(lang)
    _, full, _ = run(text, lang, shown, weather)  # 空きが無い：理由だけ（案は出さない）
    assert acts(full) == acts(shown) and name in full.change_note and full.question is None
    _, roomy, _ = run(removal, lang, shown, weather)
    _, result, _ = run(text, lang, roomy, weather)
    assert acts(result) == acts(roomy) and name in result.change_note
    assert result.question is not None and result.question.key == "wish"
