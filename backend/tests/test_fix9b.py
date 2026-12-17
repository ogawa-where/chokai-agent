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


# ---- M-3: 相づち・感想への返事は、プランの中身を言い直さない決まった短い返事 ----

@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang', [
    ('ありがとう', 'ja'), ('いいですね', 'ja'), ('なるほど', 'ja'), ('これで行きます', 'ja'), ('Thanks', 'en'), ('Sounds good', 'en'), ('Got it', 'en'), ("We'll go with this", 'en')])
async def test_an_acknowledgement_of_a_shown_plan_gets_a_fixed_reply_that_does_not_retell_the_plan(text, lang):
    from edit5_support import shown_plan
    from test_edit7 import reply_of, route

    from tests.chat_fakes import ScriptedChatModel
    shown, weather = shown_plan(lang)
    model = ScriptedChatModel(script=[{'content': 'お昼も軽くできてよかったですね。丸池様と遊楽里とあぽん西浜です。'}])
    events, _ = await route(text, lang, shown, weather, llm=model)
    assert events is not None
    reply = reply_of(events)
    assert reply and not model.seen_messages  # LLM の自由文に任せない
    assert not any(n in reply for n in ('丸池', 'あぽん', '遊楽里', 'Maruike', 'Apon', 'Yurari', 'lunch', 'お昼'))
    assert not [e for e in events if e['event'] == 'plan']


@pytest.mark.asyncio
@pytest.mark.parametrize('text,lang', [('いいですね、でも温泉は外して', 'ja'), ('Thanks, but skip the hot spring', 'en')])
async def test_an_acknowledgement_that_carries_a_request_is_not_an_acknowledgement(text, lang):
    from edit5_support import shown_plan
    from test_edit7 import plan_of, route

    from app.usecases.small_talk import small_talk_kind
    assert small_talk_kind(text, lang) is None
    shown, weather = shown_plan(lang)
    events, _ = await route(text, lang, shown, weather)
    payload = plan_of(events) if events else None
    assert events is None or (payload and 'ACT-1001' not in [s['activity_id'] for s in payload['slots']])
