"""編集の依頼ではない発話（質問・条件・感想・否定の否定）を、外す・入れる・戻すと読まない。"""
import pytest
from edit5_support import acts, run, shown_plan, turn_for

from app.usecases.edit_request import edit_requested
from app.usecases.planning.read.edit_request import ops_from_text

NOT_AN_EDIT = [
    # 質問
    ('ja', '温泉はいらないかな？'), ('ja', '温泉って要らない人もいますか'), ('en', 'Is there no hot spring nearby?'),
    ('ja', '温泉は不要かどうか教えて'), ('ja', '温泉に行かない人もいる？'), ('ja', '温泉のキャンセル料は？'),
    ('ja', '温泉の予約をキャンセルしたら？'), ('ja', '温泉に行かないとどうなる？'), ('en', 'If I skip the hot spring, what happens?'),
    ('en', 'What if I drop the hot spring?'), ('en', 'Do I need a reservation for the hot spring?'), ('en', 'Do I not need to book the hot spring?'),
    # 条件・ほかの人の話
    ('ja', '子どもは温泉が苦手'), ('ja', '子どもは温泉に行かない'), ('ja', '雨なら温泉には行かない'), ('en', "I won't go to the hot spring if it rains"),
    ('en', "I don't want to drive much"), ('en', "I don't need a guide"), ('en', 'no hot spring crowds please'),
    ('ja', '温泉は行きません、と思ってたけど行きたい'),
    # 否定の否定
    ('ja', '温泉はいらないとは言ってない'), ('ja', '温泉が要らないわけではない'), ('ja', '温泉は行かなくてもいいわけじゃない'),
    ('ja', '温泉を外したくない'), ('ja', '温泉は外したくないです'), ('ja', '温泉をやめたくない'),
    ('en', "I don't need to skip the hot spring"), ('en', "I don't want to drop the hot spring"), ('en', "I wouldn't want to skip the hot spring"),
    # 感想・別の話
    ('ja', '雨はいらないなあ'), ('ja', '予約はいらないですか'), ('ja', '駐車場代はいらない？'), ('en', 'no problem'), ('en', 'no rush'),
    ('en', 'no walking too long'), ('en', 'no stairs'),
    # 残す
    ('ja', '温泉は残して'), ('ja', '温泉は残しておいて'), ('en', 'keep the hot spring'), ('en', 'Please keep the hot spring in'), ('en', 'actually keep the hot spring'),
    # 戻すが別の意味
    ('ja', '時間を元に戻して'), ('ja', '人数は3人に戻して'), ('en', 'get back by 5'), ('en', 'I want to be back by 5'), ('ja', '戻って来るのは何時？'),
    ('en', 'What time do we get back?'), ('ja', '17時までに戻して'), ('ja', '昼食を元の時間に戻して'), ('ja', '夕方に戻りたい'),
]


@pytest.mark.parametrize('lang,text', NOT_AN_EDIT)
def test_not_an_edit_does_not_remove_or_add(lang, text):
    shown, weather = shown_plan(lang)
    turn = turn_for(shown, weather, text, lang)
    assert not [o for o in ops_from_text(text, turn) if o.op in ('remove', 'add', 'more', 'replace', 'keep_only')]
    assert not edit_requested(turn) or not any(o.op == 'remove' for o in ops_from_text(text, turn))


def test_remove_that_was_never_asked_leaves_the_plan():
    shown, weather = shown_plan('ja')
    for text in ('温泉はいらないかな？', '子どもは温泉に行かない'):
        _, result, _ = run(text, 'ja', shown, weather)
        assert 'ACT-1001' in acts(result)
