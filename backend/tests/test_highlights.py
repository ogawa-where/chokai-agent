from types import SimpleNamespace

import pytest

from app.usecases.highlights import compute_highlights
from app.usecases.answer_display import clean_english_answer


def highlights(text, question, sources=(), **kwargs):
    spans = compute_highlights(text, question, lang=kwargs.pop('lang', 'ja'), tool_texts=sources, **kwargs)
    assert len(spans) <= 3
    for i, span in enumerate(spans):
        assert text[span['start']:span['end']] == span['text']
        assert '\n' not in span['text']
        assert not span['text'].endswith('。')
        if i:
            assert spans[i-1]['end'] <= span['start']
    return spans


@pytest.mark.parametrize('question,text,source,expected', [
    ('祓川ヒュッテは予約が要りますか？', '祓川ヒュッテは予約不要で利用できます。景色も楽しめます。', '予約不要', '予約不要'),
    ('電話を教えて', '電話は0184-22-1234です。', '0184-22-1234', '0184-22-1234'),
    ('アクセスは？', '駅から車で約20分です。', '車で約20分', '車で約20分'),
    ('開いている時期は？', '利用期間は4月下旬〜11月上旬です。', '4月下旬～11月上旬', '4月下旬〜11月上旬'),
    ('Do I need a reservation for the hut?', 'No reservation needed. Enjoy your visit.', 'No reservation needed', 'No reservation needed'),
])
def test_grounded_facts(question, text, source, expected):
    spans = highlights(text, question, [source], lang='en' if question.isascii() else 'ja')
    assert len(spans) == 1
    assert spans[0]['kind'] == 'fact'
    assert expected in spans[0]['text']


@pytest.mark.parametrize('source,count', [('営業時間10:00-21:00、大人350円', 2), ('営業時間10:00-21:00、大人500円', 1), ('', 0)])
def test_multiple_asked_values(source, count):
    spans = highlights('営業時間は10:00〜21:00、料金は大人350円です。', 'あぽん西浜の営業時間と料金は？', [source])
    assert len(spans) == count


def test_english_hours_and_fees():
    spans = highlights('Hours are 9:00-17:00, admission costs ¥500.', 'What are the hours and fees?', ['9:00～17:00 ¥500'], lang='en')
    assert len(spans) == 2


@pytest.mark.parametrize('question,text,expected', [
    ('駐車場はありますか？', '駐車場はあります。無料で利用できます。', '駐車場はあります'),
    ('丸池様ってどんなところ？', '丸池様は湧水で満たされた青い池です。木々に囲まれています。', '丸池様は湧水で満たされた青い池です'),
    ('予約は必要？', '予約は不要です。', '予約は不要です'),
])
def test_answer(question, text, expected):
    assert highlights(text, question)[0]['text'] == expected


def test_limit_and_asked_types():
    text = '料金は500円。料金は600円。料金は700円。料金は800円。電話は0184-22-1234。'
    spans = highlights(text, '料金は？', [text])
    assert len(spans) == 3
    assert all('電話' not in s['text'] for s in spans)


def test_caveats_tails_and_sources():
    text = '**営業時間は10:00〜21:00**（出典: guide.md）。\n注意：料金は350円です。\n料金は500円です。'
    spans = highlights(text, '営業時間と料金は？', [text], exclude_from=text.index('料金は500'))
    assert [s['text'] for s in spans] == ['営業時間は10:00〜21:00']
    assert highlights('[営業時間10:00〜21:00](https://example.com)', '営業時間は？', [text]) == []


def test_final_english_offsets():
    text = clean_english_answer('Hours at Maruike-sama (丸池様) are 9:00-17:00 (Source: guide.md). Please check the latest information.')
    spans = highlights(text, 'What are the hours?', ['9:00-17:00'], lang='en')
    assert spans[0]['text'] == 'Hours at Maruike-sama are 9:00-17:00'


@pytest.mark.parametrize('status', ['need_date', 'need_time', 'need_experience', 'need_question', 'day_over', 'no_plan'])
def test_plan_questions(status):
    assert highlights('自然を楽しむ一日です。', '', plan_mode=True, plan_payload={'status': status}) == []


def test_plan_theme_and_edit():
    payload = SimpleNamespace(status='ok', theme=SimpleNamespace(text='自然を楽しむ一日です'), change_note=None)
    assert highlights('自然を楽しむ一日です。3件組みました。', '', plan_mode=True, plan_payload=payload)[0]['text'] == payload.theme.text
    payload.change_note = '昼食を変更しました。次は池です。'
    assert highlights(payload.change_note, '', plan_mode=True, plan_payload=payload)[0]['text'] == '昼食を変更しました'
    payload.suggest_new_conversation = True
    assert highlights(payload.change_note, '', plan_mode=True, plan_payload=payload) == []


@pytest.mark.parametrize('text,question', [('こんにちは！', 'こんにちは'), ('', '料金は？'), ('Please check hours 9:00-17:00.', 'hours?')])
def test_no_highlights(text, question):
    assert highlights(text, question, [text]) == []


def test_bad_input_and_long_clause():
    assert compute_highlights(None, None, lang='ja') == []
    assert highlights('あ'*100+'。', 'どんなところ？') == []


@pytest.mark.parametrize('text', [
    '- **営業時間は９：００〜１７：００**。',
    '1. **営業時間は9:00〜17:00**。',
    '営業時間は9:00〜17:00\n見学できます',
])
def test_normalization_lists_and_lines(text):
    spans = highlights(text, '営業時間は？', ['9:00 - 17:00'])
    assert len(spans) == 1
    assert spans[0]['text'].startswith('営業時間は')
    assert len(spans[0]['text']) <= 60


def test_source_only_fact_and_excluded_body():
    text = '営業時間（出典: 9:00-17:00）です。'
    assert highlights(text, '営業時間は？', ['9:00-17:00']) == []
    assert highlights('料金は350円。', '料金は？', ['350円'], exclude_from=0) == []
    assert highlights('電話は0184-22-1234。', '電話を教えて') == []


def test_no_matching_time_range():
    assert highlights('営業時間は9:00-17:00。', '営業時間は？', ['9:00-12:00、13:00-17:00']) == []


def test_equivalent_reservation_phrase():
    spans = highlights('No reservation is needed.', 'Do I need a reservation?',
                       ['No reservation needed'], lang='en')
    assert spans[0]['kind'] == 'fact'


def test_fallbacks_and_scope():
    from app.usecases.i18n import t
    for lang in ('ja', 'en'):
        for key in ('answer.empty', 'answer.no_grounded'):
            assert highlights(t(key, lang), '教えて', lang=lang) == []
    assert highlights('私は鳥海国定公園のご案内が専門です。', '東京について教えて') == []


@pytest.mark.parametrize('text', ['予約が必要か確認できません。', '申し訳ありません。予約については不明です。',
                                 "I cannot confirm whether a reservation is required."])
def test_uncertain_generic_answers(text):
    assert highlights(text, '予約が必要ですか？', [text]) == []
