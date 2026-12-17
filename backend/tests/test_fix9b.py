"""本物の LLM での通し 3 回目（fix9b）が見つけた、返答・答え・カードの食い違い。"""
import pytest
from edit8_support import base_plan, turn_of

from app.usecases.planning.read.edit_request import ops_from_text


@pytest.mark.parametrize('text,lang', [
    ('やっぱりお昼を戻して', 'ja'),
    ('Actually put lunch back', 'en'), ('Put the lunch back please', 'en'), ('Bring lunch back', 'en'), ('add lunch back in', 'en'),
])
def test_putting_lunch_back_reads_as_a_lunch_request_in_both_languages(text, lang):
    shown, weather = base_plan(lang)
    ops = ops_from_text(text, turn_of(shown, weather, text, lang))
    assert [o.op for o in ops] == ['set_lunch'], text
