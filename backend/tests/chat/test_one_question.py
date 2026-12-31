"""自由文の問いを1つに整える。"""

import pytest

from app.usecases.dialogue.first_question_only import keep_first_question
from app.usecases.dialogue.question_writer import question_shape


@pytest.mark.parametrize(
    "text,lang,expected",
    [
        ("鳥海山の相談ですね。いつ行きますか？何人ですか？", "ja", "鳥海山の相談ですね。いつ行きますか？"),
        ("いつ行きますか？希望があれば教えてください。", "ja", "いつ行きますか？"),
        ("以下を教えてください。\n1. 日付\n2. 人数", "ja", "まず、日付を教えてください。"),
        (
            "ご相談ですね。\n次の点を教えてください。\n- 日付\n- 人数",
            "ja",
            "ご相談ですね。\nまず、日付を教えてください。",
        ),
        (
            "晴れの前提です。以下を教えてください。\n- 日付\n- 人数",
            "ja",
            "晴れの前提です。まず、日付を教えてください。",
        ),
        ("いつ行きますか？", "ja", "いつ行きますか？"),
        ("見どころです。\n- 滝\n- 森", "ja", "見どころです。\n- 滝\n- 森"),
        ("Sounds good. When will you visit? How many people?", "en", "Sounds good. When will you visit?"),
        ("Tell me your date. Let me know your party size.", "en", "Tell me your date."),
        ("Tell me the following:\n1. your date\n2. your party size", "en", "First, tell me your date."),
        ("When will you visit?", "en", "When will you visit?"),
        ("Highlights:\n- waterfall\n- forest", "en", "Highlights:\n- waterfall\n- forest"),
        # 答えの途中の問い（見出し・言い換え）と、かぎ括弧の中の「？」は削らない
        ("鳥海山の高さは？ 2,236mです。いつ行きますか？", "ja", "鳥海山の高さは？ 2,236mです。いつ行きますか？"),
        (
            "「どこが近い？」とよく聞かれます。象潟が近いです。",
            "ja",
            "「どこが近い？」とよく聞かれます。象潟が近いです。",
        ),
        (
            "以下の点に注意してください。\n- 熊の出没があります\n- 冬季は通行止めです\n安全のため入山を控えてください。",
            "ja",
            "以下の点に注意してください。\n- 熊の出没があります\n- 冬季は通行止めです\n安全のため入山を控えてください。",
        ),
        (
            "次の点を教えてください。\n- 日付\n- 人数\n分かる範囲で大丈夫です。",
            "ja",
            "次の点を教えてください。\n- 日付\n- 人数\n分かる範囲で大丈夫です。",
        ),
        ("元滝は象潟にあります。いつ行きますか？何人で行きますか？", "ja", "元滝は象潟にあります。いつ行きますか？"),
    ],
)
def test_keep_first(text, lang, expected):
    assert keep_first_question(text, lang) == expected


@pytest.mark.parametrize(
    "text,lang",
    [("いつ行きますか？何人ですか？", "ja"), ("When? How many?", "en"), ("Tell me your date. How many people?", "en")],
)
def test_writer_rejects_two(text, lang):
    assert not question_shape(text, lang)
