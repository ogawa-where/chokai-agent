"""選択肢の表示語と発話の意味を合わせる。"""

import pytest

from app.schemas.plan import PlanAction, Question, QuestionOption
from app.usecases.i18n import t
from app.usecases.planning.write.intake_cards import fill_answers, youngest_label

# 表記が違っても同じ意味の対応。全生成箇所は plan57_options.md に記載。
PAIRS = [
    ("intake.skip", "answer.skip", "決めずに進める", "決めずに進めてください", "Skip for now", "Skip this for now."),
    (
        "option.omakase",
        "answer.omakase",
        "おまかせで組む",
        "おまかせで組んでください",
        "Leave it to me",
        "I'll leave it to you",
    ),
    (
        "values.omakase",
        "values.omakase_answer",
        "おまかせ",
        "おまかせします",
        "Leave it to you",
        "I'll leave it to you",
    ),
    ("question.party_solo", "answer.party_solo", "ひとり", "ひとりで行きます", "Just me", "Just me"),
    ("question.party_two", "answer.party_two", "大人2人", "大人2人で行きます", "2 adults", "Two adults"),
    (
        "question.party_group",
        "answer.party_group",
        "大人3人以上",
        "大人3人以上で行きます",
        "3+ adults",
        "Three or more adults",
    ),
    (
        "question.party_children",
        "answer.party_children",
        "子どもと一緒",
        "子どもと一緒に行きます",
        "With children",
        "With children",
    ),
    (
        "voi.children",
        "answer.party_children",
        "子どもも一緒",
        "子どもと一緒に行きます",
        "With children",
        "With children",
    ),
    (
        "voi.older",
        "voi.answer_older",
        "75歳以上の方も一緒",
        "75歳以上の方も一緒です",
        "With someone 75+",
        "Someone aged 75 or over is coming",
    ),
    (
        "voi.wheelchair",
        "voi.answer_wheelchair",
        "車いすの方も一緒",
        "車いすを使う人も一緒です",
        "With a wheelchair user",
        "Someone uses a wheelchair",
    ),
    ("question.car_yes", "answer.car_yes", "車あり", "車で行きます", "With a car", "We'll drive"),
    ("question.car_no", "answer.car_no", "車なし", "車はありません", "Without a car", "No car"),
    ("effort.easy", "answer.effort_easy", "らく", "ゆっくり歩ける程度がいいです", "Easy", "Easy walking, please"),
    ("effort.normal", "answer.effort_normal", "ふつう", "ふつうに歩けます", "Normal", "Normal walking is fine"),
    ("effort.hard", "answer.effort_hard", "しっかり", "しっかり歩きたいです", "Active", "We'd like a good hike"),
]


@pytest.mark.parametrize("label_key,answer_key,ja_label,ja_answer,en_label,en_answer", PAIRS)
def test_semantic_pairs(label_key, answer_key, ja_label, ja_answer, en_label, en_answer):
    assert (t(label_key, "ja"), t(answer_key, "ja")) == (ja_label, ja_answer)
    assert (t(label_key, "en"), t(answer_key, "en")) == (en_label, en_answer)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_generated_answers(lang):
    for key, values in [
        ("effort", ["easy", "normal", "hard"]),
        ("has_car", [True, False]),
        ("youngest", ["preschool", "elementary_low", "elementary_high", "junior_high_plus"]),
    ]:
        options = [
            QuestionOption(
                label=t(("youngest." if key == "youngest" else "effort.") + value, lang)
                if isinstance(value, str)
                else t("question.car_yes" if value else "question.car_no", lang),
                action=PlanAction(kind="set_condition", key=key, value=value),
            )
            for value in values
        ]
        q = Question(key=key, text="?", options=options)
        fill_answers(q, lang)
        for option, value in zip(q.options, values):
            expected = (
                t("answer.youngest", lang, label=youngest_label(value, lang))
                if key == "youngest"
                else t("answer.effort_" + value, lang)
                if key == "effort"
                else t("answer.car_yes" if value else "answer.car_no", lang)
            )
            assert option.answer == expected
    for key, arg in [("answer.interest", "tag"), ("answer.experience", "title"), ("values.answer", "label")]:
        assert "LABEL" in t(key, lang, **{arg: "LABEL"})
