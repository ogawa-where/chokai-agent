"""外して入れる依頼（読点なし）と、入れたいものが入らないときに頼んでいないものを足さない。"""
import pytest
from edit5_support import acts, run, shown_plan

from app.usecases.edit_request import edit_requested  # noqa: F401


@pytest.mark.parametrize('text', ['温泉を外して滝を入れて', '温泉を外して、滝を入れて', '温泉をはずして滝を入れて', '温泉を外して滝も入れて'])
def test_remove_then_add_without_a_comma_reads_both(text):
    ops, result, _ = run(text, 'ja')
    assert [o.op for o in ops] == ['remove', 'add']
    assert 'ACT-1001' not in acts(result)


@pytest.mark.parametrize('text,lang', [('温泉を外してカヤックを入れて', 'ja'), ('温泉を外してそばを入れて', 'ja'),
                                       ('remove the hot spring and add kayaking', 'en'), ('remove the hot spring and add soba', 'en')])
def test_a_wish_that_cannot_be_added_does_not_bring_in_something_unasked(text, lang):
    shown, weather = shown_plan(lang)
    before = set(acts(shown))
    _, result, _ = run(text, lang, shown, weather)
    after = set(acts(result))
    assert 'ACT-1001' not in after
    assert after - before == set(), f'頼んでいない体験が入った: {after - before}'
    assert result.change_note


@pytest.mark.parametrize('text,lang', [('温泉は残して', 'ja'), ('温泉は残して滝を入れて', 'ja'), ('keep the hot spring', 'en'), ('keep the hot spring and add a waterfall', 'en')])
def test_keeping_is_not_read_as_removing(text, lang):
    _, result, _ = run(text, lang)
    assert 'ACT-1001' in acts(result)
