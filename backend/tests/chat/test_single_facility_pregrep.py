"""H型の事前 grep 判定を純粋テストで固定する"""

import pytest

from app.usecases.chat_turn.prompt_blocks import h_shape_head


@pytest.mark.parametrize(
    "text,expected",
    [
        ("祓川ヒュッテって予約が要りますか？あと、どんな雰囲気の小屋なんでしょう。", "祓川ヒュッテ"),
        ("鉾立山荘の宿泊料金を教えてください。あと、鉾立の展望台からはどんな景色が見えるのですか。", "鉾立"),
        ("鉾立の展望台からはどんな景色？", None),
        ("鉾立山荘の料金は？", None),
        ("祓川ヒュッテの予約と雰囲気を知りたいのでプランを組んで。", None),
        ("祓川山荘の予約と雰囲気は？", "祓川ヒュッテ"),
        ("祓川ヒュッテと大平山荘の料金と雰囲気は？", None),
        ("知らない小屋の料金と雰囲気は？", None),
        ("Plan a trip to Haraikawa Hut: reservation and atmosphere?", None),
        ("Haraikawa Hut reservation and atmosphere?", "祓川ヒュッテ"),
    ],
)
def test_h_shape_head(text, expected):
    """両方の合図・単一見出し・プラン除外を確認する"""
    assert h_shape_head(text) == expected
