from types import SimpleNamespace

import pytest

from app.usecases.answers.answer_display import clean_english_answer
from app.usecases.answers.highlights import compute_highlights


def highlights(text, question, sources=(), **kwargs):
    spans = compute_highlights(text, question, lang=kwargs.pop("lang", "ja"), tool_texts=sources, **kwargs)
    assert len(spans) <= 3
    for i, span in enumerate(spans):
        assert text[span["start"] : span["end"]] == span["text"]
        assert "\n" not in span["text"]
        assert not span["text"].endswith("。")
        if i:
            assert spans[i - 1]["end"] <= span["start"]
    return spans


@pytest.mark.parametrize(
    "question,text,source,expected",
    [
        (
            "祓川ヒュッテは予約が要りますか？",
            "祓川ヒュッテは予約不要で利用できます。景色も楽しめます。",
            "予約不要",
            "予約不要",
        ),
        ("電話を教えて", "電話は0184-22-1234です。", "0184-22-1234", "0184-22-1234"),
        ("アクセスは？", "駅から車で約20分です。", "車で約20分", "車で約20分"),
        ("開いている時期は？", "利用期間は4月下旬〜11月上旬です。", "4月下旬～11月上旬", "4月下旬〜11月上旬"),
        (
            "Do I need a reservation for the hut?",
            "No reservation needed. Enjoy your visit.",
            "No reservation needed",
            "No reservation needed",
        ),
    ],
)
def test_grounded_facts(question, text, source, expected):
    spans = highlights(text, question, [source], lang="en" if question.isascii() else "ja")
    assert len(spans) == 1
    assert spans[0]["kind"] == "fact"
    assert expected in spans[0]["text"]


@pytest.mark.parametrize(
    "source,count", [("営業時間10:00-21:00、大人350円", 2), ("営業時間10:00-21:00、大人500円", 1), ("", 0)]
)
def test_multiple_asked_values(source, count):
    spans = highlights("営業時間は10:00〜21:00、料金は大人350円です。", "あぽん西浜の営業時間と料金は？", [source])
    assert len(spans) == count


def test_english_hours_and_fees():
    spans = highlights(
        "Hours are 9:00-17:00, admission costs ¥500.", "What are the hours and fees?", ["9:00～17:00 ¥500"], lang="en"
    )
    assert len(spans) == 2


@pytest.mark.parametrize(
    "question,text,expected",
    [
        ("駐車場はありますか？", "駐車場はあります。無料で利用できます。", "駐車場はあります"),
        (
            "丸池様ってどんなところ？",
            "丸池様は湧水で満たされた青い池です。木々に囲まれています。",
            "丸池様は湧水で満たされた青い池です",
        ),
        ("予約は必要？", "予約は不要です。", "予約は不要です"),
    ],
)
def test_answer(question, text, expected):
    assert highlights(text, question)[0]["text"] == expected


def test_limit_and_asked_types():
    text = "料金は500円。料金は600円。料金は700円。料金は800円。電話は0184-22-1234。"
    spans = highlights(text, "料金は？", [text])
    assert len(spans) == 3
    assert all("電話" not in s["text"] for s in spans)


def test_caveats_tails_and_sources():
    text = "**営業時間は10:00〜21:00**（出典: guide.md）。\n注意：料金は350円です。\n料金は500円です。"
    spans = highlights(text, "営業時間と料金は？", [text], exclude_from=text.index("料金は500"))
    assert [s["text"] for s in spans] == ["営業時間は10:00〜21:00"]
    assert highlights("[営業時間10:00〜21:00](https://example.com)", "営業時間は？", [text]) == []


def test_final_english_offsets():
    text = clean_english_answer(
        "Hours at Maruike-sama (丸池様) are 9:00-17:00 (Source: guide.md). Please check the latest information."
    )
    spans = highlights(text, "What are the hours?", ["9:00-17:00"], lang="en")
    assert spans[0]["text"] == "Hours at Maruike-sama are 9:00-17:00"


@pytest.mark.parametrize(
    "status", ["need_date", "need_time", "need_experience", "need_question", "day_over", "no_plan"]
)
def test_plan_questions(status):
    assert highlights("自然を楽しむ一日です。", "", plan_mode=True, plan_payload={"status": status}) == []


def test_plan_theme_and_edit():
    payload = SimpleNamespace(status="ok", theme=SimpleNamespace(text="自然を楽しむ一日です"), change_note=None)
    assert (
        highlights("自然を楽しむ一日です。3件組みました。", "", plan_mode=True, plan_payload=payload)[0]["text"]
        == payload.theme.text
    )
    payload.change_note = "昼食を変更しました。次は池です。"
    assert highlights(payload.change_note, "", plan_mode=True, plan_payload=payload)[0]["text"] == "昼食を変更しました"
    payload.suggest_new_conversation = True
    assert highlights(payload.change_note, "", plan_mode=True, plan_payload=payload) == []


@pytest.mark.parametrize(
    "text,question", [("こんにちは！", "こんにちは"), ("", "料金は？"), ("Please check hours 9:00-17:00.", "hours?")]
)
def test_no_highlights(text, question):
    assert highlights(text, question, [text]) == []


def test_bad_input_and_long_clause():
    assert compute_highlights(None, None, lang="ja") == []
    assert highlights("あ" * 100 + "。", "どんなところ？") == []


@pytest.mark.parametrize(
    "text",
    [
        "- **営業時間は９：００〜１７：００**。",
        "1. **営業時間は9:00〜17:00**。",
        "営業時間は9:00〜17:00\n見学できます",
    ],
)
def test_normalization_lists_and_lines(text):
    spans = highlights(text, "営業時間は？", ["9:00 - 17:00"])
    assert len(spans) == 1
    assert spans[0]["text"].startswith("営業時間は")
    assert len(spans[0]["text"]) <= 60


def test_source_only_fact_and_excluded_body():
    text = "営業時間（出典: 9:00-17:00）です。"
    assert highlights(text, "営業時間は？", ["9:00-17:00"]) == []
    assert highlights("料金は350円。", "料金は？", ["350円"], exclude_from=0) == []
    assert highlights("電話は0184-22-1234。", "電話を教えて") == []


def test_no_matching_time_range():
    assert highlights("営業時間は9:00-17:00。", "営業時間は？", ["9:00-12:00、13:00-17:00"]) == []


def test_equivalent_reservation_phrase():
    spans = highlights("No reservation is needed.", "Do I need a reservation?", ["No reservation needed"], lang="en")
    assert spans[0]["kind"] == "fact"


def test_fallbacks_and_scope():
    from app.usecases.i18n import t

    for lang in ("ja", "en"):
        for key in ("answer.empty", "answer.no_grounded"):
            assert highlights(t(key, lang), "教えて", lang=lang) == []
    assert highlights("私は鳥海国定公園のご案内が専門です。", "東京について教えて") == []


@pytest.mark.parametrize(
    "text",
    [
        "予約が必要か確認できません。",
        "申し訳ありません。予約については不明です。",
        "I cannot confirm whether a reservation is required.",
    ],
)
def test_uncertain_generic_answers(text):
    assert highlights(text, "予約が必要ですか？", [text]) == []


def test_real_parking_capacity_without_unasked_walk():
    text = "元滝伏流水には駐車場があり、普通車21台・大型車9台と記載されています。駐車場から遊歩道は約750mで、徒歩約10分です。"
    spans = highlights(text, "元滝の駐車場は？", [text])
    assert len(spans) == 1
    assert "普通車21台・大型車9台" in spans[0]["text"]
    assert spans[0]["kind"] == "fact"
    assert highlights(text, "元滝の駐車場は？", ["徒歩約10分"]) == []
    assert any("10分" in s["text"] for s in highlights(text, "駐車場と徒歩何分？", [text]))


def test_real_english_parking_capacity():
    text = "The Mototaki Spring Water parking lot is listed as holding **21 regular cars and 9 large vehicles** (source: guide.md)."
    spans = highlights(text, "How many cars can park at Mototaki?", [text], lang="en")
    assert len(spans) == 1
    assert "21 regular cars and 9 large vehicles" in spans[0]["text"]
    assert (
        highlights(text, "How many cars can park at Mototaki?", ["22 regular cars and 8 large vehicles"], lang="en")
        == []
    )


def test_real_plan_balanced_parentheses():
    text = "温泉・ひと休みの体験はもうプランに入っています（あぽん西浜）。"
    spans = highlights(text, "", plan_mode=True, plan_payload={"status": "ok", "change_note": text})
    assert spans[0]["text"] == text[:-1]


def test_real_phone_cut_before_unmatched_parenthesis():
    text = "Apon Nishihama's phone number is **0234-77-3333** (address: 2-70 Nishihama, Fuhara, Yuza Town)."
    spans = highlights(text, "What's their phone number?", [text], lang="en")
    assert spans[0]["text"] == "Apon Nishihama's phone number is **0234-77-3333"


@pytest.mark.parametrize(
    "opening,closing", [("（", "）"), ("(", ")"), ("「", "」"), ("『", "』"), ("【", "】"), ("[", "]")]
)
def test_all_bracket_pairs_at_span_boundaries(opening, closing):
    text = f"電話は0234-77-3333です{opening}住所、続き{closing}。"
    assert highlights(text, "電話は？", [text])[0]["text"] == "電話は0234-77-3333です"
    text = f"{closing} 電話は0234-77-3333です。"
    assert highlights(text, "電話は？", [text])[0]["text"] == "電話は0234-77-3333です"


@pytest.mark.parametrize("apostrophe", ["'", "’"])
def test_real_uncertain_english_replies(apostrophe):
    text = "I couldn't confirm in the materials I have whether there's a toilet at the Mototaki Spring Water site. The knowledge only mentions the parking lot (21 regular cars, 9 large vehicles) and the ~750 m walkway, but no toilet facilities."
    assert highlights(text.replace("'", apostrophe), "Is there a toilet?", [text], lang="en") == []
    text = "I don't have access to weather information for Tokyo — my materials cover only Chokai Quasi-National Park."
    assert highlights(text.replace("'", apostrophe), "What's the weather in Tokyo?", [text], lang="en") == []


@pytest.mark.parametrize(
    "uncertainty",
    [
        "確認できません",
        "確認できませんでした",
        "記載されていません",
        "記載がありません",
        "分かりません",
        "わかりません",
        "手元の資料では不明です",
        "ナレッジには情報がありません",
        "明記はありません",
        "明記がありません",
        "明記されていません",
        "明記なし",
        "記載はありません",
        "情報はありません",
        "見当たりません",
        "I couldn't confirm",
        "I could not find",
        "I can't verify",
        "I cannot confirm",
        "I don't have information",
        "I do not have access to information",
        "not listed",
        "not mentioned",
        "no information",
        "I'm not sure",
        "I’m not sure",
        "not stated",
        "not specified",
        "doesn't say",
        "doesn’t say",
        "does not say",
        "no mention",
    ],
)
def test_first_sentence_uncertainty_blocks_all_highlights(uncertainty):
    text = f"{uncertainty}。料金は500円です。トイレがあります。"
    spans = highlights(text, "料金とトイレはある？", [text])
    assert spans == []
    assert highlights(f"{uncertainty}、料金は500円です。", "料金は？", [text]) == []
    body = "トイレがあります。"
    assert highlights(body + uncertainty, "トイレはある？", exclude_from=len(body))[0]["kind"] == "answer"


@pytest.mark.parametrize(
    "question",
    [
        "トイレはある？",
        "トイレある？",
        "トイレあります？",
        "トイレはありますか？",
        "トイレ使える？",
        "トイレ入れる？",
        "利用できる？",
    ],
)
def test_real_japanese_plain_yesno(question):
    text = "元滝伏流水にはトイレがあると記載されています。"
    assert highlights(text, question)[0]["text"] == text[:-1]


@pytest.mark.parametrize(
    "answer",
    [
        "トイレがあり便利です",
        "トイレはないです",
        "トイレは無いです",
        "トイレはなしです",
        "利用できる施設です",
        "利用できない施設です",
        "入れます",
        "使えます",
        "利用できます",
    ],
)
def test_japanese_direct_forms(answer):
    assert highlights(answer + "。", "利用できる？")[0]["kind"] == "answer"


@pytest.mark.parametrize(
    "question", ["Is there a toilet?", "Are there toilets?", "Does it have a toilet?", "Can I use the toilet?"]
)
@pytest.mark.parametrize(
    "answer",
    [
        "There's a toilet.",
        "There is a toilet.",
        "There are toilets.",
        "A toilet is available.",
        "It has a toilet.",
        "They have a toilet.",
        "You can enter.",
        "You can't enter.",
        "It isn't available.",
        "They aren't available.",
        "No toilets.",
    ],
)
def test_english_yesno_forms(question, answer):
    assert highlights(answer, question, lang="en")[0]["kind"] == "answer"


def test_real_hours_prefer_intent_phrase_with_last_entry():
    text = "あぽん西浜（鳥海温泉保養センター あぽん西浜）の営業時間は **6:00〜21:30（最終受付21:00）** と記載されています。"
    spans = highlights(text, "あぽん西浜の営業時間は？", [text])
    assert [s["text"] for s in spans] == ["営業時間は **6:00〜21:30（最終受付21:00）"]


def test_real_reservation_facts_suppress_answer_and_dangling_markdown():
    text = (
        "祓川ヒュッテ（秋田県営祓川山荘）は、**「宿直（管理人）がいる日」に限り宿泊でき、その日は要予約**です。\n\n"
        "- **予約の要否**: 宿直のいる日は要予約。…\n"
        "- それ以外の日は避難小屋として開放され、水道は使えますがガス・電気は管理人滞在時のみです。"
    )
    spans = highlights(text, "祓川ヒュッテは予約が要りますか？", [text])
    assert [s["kind"] for s in spans] == ["fact", "fact"]
    assert [s["text"] for s in spans] == ["その日は要予約", "予約の要否**: 宿直のいる日は要予約"]


def test_real_uncertain_apon_hours_do_not_highlight_nishihama_beach():
    text = (
        "I couldn't confirm the opening hours or fees of Apon Nishihama in the materials I have. …\n"
        "- Nishihama Beach in Yuza Town was open July 17 (Fri) – August 16 (Sun) in 2026, "
        "with swimming hours 8:30–17:00 (source: guide.md)"
    )
    assert highlights(text, "What are the opening hours and fees of Apon Nishihama?", [text], lang="en") == []


@pytest.mark.parametrize("annotation", ["※季節により変動", " — note that hours may change", " — Note: seasonal hours"])
def test_real_hours_cut_before_annotation(annotation):
    text = "営業時間**: 6:00〜21:30（最終受付21:00）" + annotation
    spans = highlights(text, "営業時間は？", [text])
    assert [s["text"] for s in spans] == ["営業時間**: 6:00〜21:30（最終受付21:00）"]


def test_later_uncertainty_keeps_grounded_facts():
    text = "料金は500円です。営業時間は確認できませんでした。"
    assert [s["text"] for s in highlights(text, "料金と営業時間は？", [text])] == ["料金は500円です"]


@pytest.mark.parametrize(
    "text",
    [
        "祓川ヒュッテ（秋田県営祓川山荘）について、ナレッジに「要予約／予約不要」の明記はありません。"
        "（出典: guide.md）\n\n確認できたのは次の点です。宿直のいる日は要予約です。",
        "祓川ヒュッテ（秋田県営祓川山荘）について、ナレッジに「予約が必要か」の明記はありません。"
        "手元の資料では、予約の要否・予約方法・予約開始日は確認できませんでした。",
    ],
)
def test_real_haraikawa_reservation_uncertainty(text):
    assert highlights(text, "祓川ヒュッテは予約が要りますか？", ["要予約。予約不要。予約が必要。"]) == []


@pytest.mark.parametrize(
    "sentence",
    [
        "ナレッジに「要予約／予約不要」の明記はありません。",
        "要予約、予約不要のどちらかは不明です。",
        "予約が必要かは不明です。",
        "要予約 ※資料に明記はありません。",
        "The guide does not say whether booking required applies.",
        "Whether reservation is required is not specified.",
    ],
)
def test_uncertain_sentence_never_provides_fact_tokens(sentence):
    text = "料金は500円です。" + sentence
    spans = highlights(text, "料金と予約について教えて", [text])
    assert [s["text"] for s in spans] == ["料金は500円です"]


def test_plan_reply_marks_the_change_sentence_not_the_acknowledgement():
    from app.usecases.answers.highlights import compute_highlights

    text = "Got it — you prefer a quieter day. I slowed the pace by trimming stops. Removed Falls Walk (Mototaki). Back at 14:25."
    for payload in ({"status": "ok", "change_note": text}, None):
        found = compute_highlights(text, "", lang="en", plan_mode=True, plan_payload=payload)
        assert [h["text"] for h in found] == ["I slowed the pace by trimming stops"]
    added = "Added Mototaki Spring Water Walk in the afternoon. Back at 16:05."
    found = compute_highlights(
        added, "", lang="en", plan_mode=True, plan_payload={"status": "ok", "change_note": added}
    )
    assert [h["text"] for h in found] == ["Added Mototaki Spring Water Walk in the afternoon"]


def test_duration_range_uses_one_unit():
    from app.usecases.i18n import t

    assert t("dur.range_h", "en", lo=1, hi=3) == "1–3 h"
    assert t("dur.range_h", "ja", lo=1, hi=3) == "1〜3時間"
    assert t("dur.range_min", "en", lo=30, hi=45) == "30–45 min"
