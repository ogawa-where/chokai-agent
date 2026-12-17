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
