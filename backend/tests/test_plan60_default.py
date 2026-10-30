"""計画60：曖昧な相談はアプリの文脈で日帰りの聞き取りへ。"""
import pytest

from app.usecases.pending_reply import plan_intent, bare_affirmative, default_plan_request
from app.usecases.small_talk import small_talk_kind
from app.usecases.conversation_memory import drop_scope_intake
from tests.test_plan54_pending import _graph_tools

REQUESTS = ['企画を立てたい', '計画を立てたい', 'プランがほしい', '企画', 'プラン', '旅行', '観光',
            'ドライブ', '何かしたい', 'ハイキングをしたい', 'スケジュールを決めたい',
            'plan', 'planning', 'I want to make a plan', 'Build a plan', 'Put together a plan',
            'Help me plan', 'itinerary', 'trip', 'I want to go somewhere', 'a day out',
            'what should I do', 'ideas?']


@pytest.mark.parametrize('text', REQUESTS)
def test_vague_intent(text):
    assert plan_intent(text)


@pytest.mark.asyncio
@pytest.mark.parametrize('text', REQUESTS + ['相談があります', 'ちょっと相談', 'Help me'])
async def test_vague_first_turn_forces_plan(text):
    model, _ = await _graph_tools(text, None)
    assert model.seen_tool_choice[0] == {'type': 'function', 'function': {'name': 'plan_day'}}


@pytest.mark.parametrize('text', ['旅行が好き', '旅行は楽しかった', '企画の仕事です', '企画の仕事をしています',
                                  'ありがとう', 'へえ', '鳥海山とは', '鳥海山について', '東京のおすすめ',
                                  'Tell me about Chokai', 'こんにちは', 'はい', '今日は寒いね'])
def test_default_boundaries(text):
    assert not plan_intent(text)
    assert not default_plan_request(text)


@pytest.mark.parametrize('text', ['ありがとう', 'へえ'])
def test_small_talk_preserved(text):
    assert small_talk_kind(text)


@pytest.mark.parametrize('text', ['はい', 'お願いします。', 'そうです', 'それで', 'yes', 'please!', 'sure'])
def test_bare_affirmative(text):
    assert bare_affirmative(text)


@pytest.mark.parametrize('text', ['ありがとう', 'へえ', 'はい、ありがとう', 'yes but why?', 'sure, thanks', 'いいえ'])
def test_not_bare_affirmative(text):
    assert not bare_affirmative(text)


@pytest.mark.asyncio
@pytest.mark.parametrize('text', ['はい', 'お願いします', 'そうです', 'それで', 'yes', 'please', 'sure'])
async def test_affirmative_after_scope_or_search_enters_intake(text):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.test_chat_turn import ScriptedChatModel
    model = ScriptedChatModel(script=[{'tool_calls': [{'name': 'plan_day', 'args': {}}]}])
    events = [e async for e in stream_chat_turn(
        [{'role': 'user', 'content': '企画を立てたい'},
         {'role': 'assistant', 'content': '鳥海国定公園での日帰り旅行のプランを組んでほしい、というご依頼でしょうか？'},
         {'role': 'user', 'content': text}], llm=model,
        settings=Settings(answer_check_enabled=False, caveats_enabled=False))]
    assert model.seen_tool_choice[0] == {'type': 'function', 'function': {'name': 'plan_day'}}
    assert any(e['event'] == 'plan' for e in events)


@pytest.mark.parametrize('text,lang', [
    ('何の企画か分かりません。どういったご依頼でしょうか？', 'ja'),
    ('鳥海国定公園での日帰りプランの相談でしょうか？', 'ja'),
    ('What kind of plan do you mean?', 'en'),
    ('Do you mean a day trip in Chokai Quasi-National Park?', 'en'),
])
def test_scope_guard(text, lang):
    assert drop_scope_intake(text, lang) == (
        'What would you like to do in Chokai Quasi-National Park?' if lang == 'en'
        else '鳥海国定公園で、どんなことをしたいですか？')


@pytest.mark.asyncio
@pytest.mark.parametrize('text', ['企画を立てたい', 'プラン', '何かしたい', 'I want to make a plan', 'ideas?'])
async def test_first_request_emits_question(text):
    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn
    from tests.test_chat_turn import ScriptedChatModel
    model = ScriptedChatModel(script=[{'tool_calls': [{'name': 'plan_day', 'args': {}}]}])
    events = [e async for e in stream_chat_turn(
        [{'role': 'user', 'content': text}], llm=model,
        settings=Settings(answer_check_enabled=False, caveats_enabled=False))]
    plans = [e['data'] for e in events if e['event'] == 'plan']
    assert plans and plans[-1]['status'] == 'need_date'
    assert plans[-1]['date_chips']
    answers = ''.join(e['data'].get('text', '') for e in events if e['event'] in ('answer', 'answer_replace'))
    assert '何の企画' not in answers and 'ご依頼でしょうか' not in answers
