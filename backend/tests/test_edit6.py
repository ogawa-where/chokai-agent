"""プランの編集に残っていた粗（clean/edit6）: 同じ聞き返しの繰り返し・入らない理由のあとの代わりの案・種類の語で外す。"""
import pytest
from edit5_support import D, acts, run, turn_for


@pytest.mark.parametrize('text,lang', [('馬を入れて', 'ja'), ('温泉を外して馬を入れて', 'ja')])
def test_the_same_question_twice_lists_the_candidates_again(text, lang):
    from app.usecases.chat_turn.plan_narration import base_chat_plan_text
    _, first, turn0 = run(text, lang)
    weather = turn0.weather
    turn = turn_for(first, weather, text, lang)
    turn.prev_assistant = first.change_note
    turn.recent_assistant = [first.change_note]
    _, again, _ = run(text, lang, first, weather)
    assert again.question is not None and again.question.key == 'wish'
    out = base_chat_plan_text(again, turn, None)
    assert D.activities['ACT-0702'].name(lang) in out and 'このまま' not in out and 'さきほど' not in out


@pytest.mark.parametrize('text,lang,blocked', [('温泉をカヤックに替えて', 'ja', 'ACT-0302'), ('replace the hot spring with kayaking', 'en', 'ACT-0302')])
def test_a_wish_that_cannot_be_added_offers_what_can_be_added_today(text, lang, blocked):
    """入らない理由を言ったあと、同じ種類・タグで今日入れられるものを案として出す（プランには足さない）。"""
    from app.usecases.planning.core.gates import evaluate
    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.core.turn_args import EditSpec
    from edit5_support import NOW, shown_plan
    shown, weather = shown_plan(lang)
    _, result, turn = run(text, lang, shown, weather)
    note = result.change_note
    assert D.activities[blocked].name(lang) in note
    assert set(acts(result)) - set(acts(shown)) == set()
    q = result.question
    assert q is not None and q.key == 'wish'
    ctx = PlanContext.build(D, result.plan_state, NOW, weather)
    want = D.activities[blocked]
    for o in q.options:
        a = D.activities[EditSpec.loads(o.action.value).target]
        assert a.id not in acts(result) and a.id != blocked and evaluate(a, ctx, rain_mode=False).block is None
        assert want.raw.get('subcategory') == a.raw.get('subcategory') or want.primary_tag == a.primary_tag
    assert all(D.activities[EditSpec.loads(o.action.value).target].name(lang) in note for o in q.options)
    assert note.index(D.activities[blocked].name(lang)) < note.index(D.activities[EditSpec.loads(q.options[0].action.value).target].name(lang))


@pytest.mark.parametrize('text,lang', [('温泉を外してそばを入れて', 'ja'), ('remove the hot spring and add soba', 'en')])
def test_no_offer_when_nothing_of_the_kind_can_be_added(text, lang):
    _, result, _ = run(text, lang)
    assert result.question is None and D.activities['ACT-0707'].name(lang) in result.change_note
