from types import SimpleNamespace
from app.usecases.conversation_memory import *
from app.usecases.chat_turn import dedupe_repeated_answer

def test_reply_history():
    assert distinct_plan_reply('同じです。', ['同じです！','別の返事']) == '行程はこのままです。'
    assert distinct_plan_reply('違います', ['同じです']) == '違います'
    assert reply_key(' OK! ') == reply_key('ok')

def test_marker():
    assert strip_history_markers('(Plan displayed. See “Current plan” for its contents.)', 'en') == 'The plan remains unchanged.'
    assert strip_history_markers('変更しました。（プランを表示しました。今の中身は「表示中のプラン」）') == '変更しました。'
    assert strip_history_markers('［前のプラン：記録済み］') == 'プランは変えていません。'

def test_hint():
    addition = 'Mototaki is already in your plan (from 10:10).'
    assert activity_hint_known(addition,'cool', [addition])
    assert activity_hint_known(addition,'the first stop', [])
    assert activity_hint_known(addition,'Mototaki?', [], ['Mototaki'])
    assert not activity_hint_known(addition,'where?', ['Other is already in your plan'])

def test_caveat():
    c = SimpleNamespace(rule_id='BEAR-2')
    render = lambda cs, lang: '注意：クマに注意。' if cs else ''
    assert novel_caveats([c], ['注意：クマに注意。'], '散策したい', 'ja', render) == []
    assert novel_caveats([c], ['注意：クマに注意。'], 'クマは？', 'ja', render) == [c]
    assert novel_caveats([c], ['注意：クマに注意。']+['別']*6, '散策したい', 'ja', render) == [c]

def test_confirmation():
    assert dedupe_confirmation('一次情報でご確認ください。\n説明です。一次情報でご確認ください。').count('一次情報') == 1

def test_fuzzy():
    a = '確認できたのは、別名がこの土地の水に由来しているという点です。資料にはその歴史も詳しく記載されています。'
    assert dedupe_repeated_answer(a+'\n\n'+a.replace('という点','こと')) == a
    assert dedupe_repeated_answer('- 短い行\n\n- 短い行').count('短い行') == 2

def test_confirmation_preserves_conditions_and_format():
    text = '道は閉鎖中です。一次情報でご確認ください。\n\n出典: 資料\n営業は一次情報でご確認ください。'
    fixed = dedupe_confirmation(text)
    assert '閉鎖中' in fixed and '\n\n出典: 資料\n' in fixed
    assert fixed.count('一次情報') == 1

def test_fuzzy_sentence():
    a = '確認できたのは、別名がこの土地の豊かな水の流れに由来しているという点で、資料にはその歴史も詳しく記載されています。'
    assert dedupe_repeated_answer(a + a.replace('という点で', 'ことで')) == a

def test_distinct_fallback():
    history = ['同じです。', '行程はこのままです。']
    assert distinct_plan_reply('同じです。', history) == 'プランは変えていません。'

def test_fuzzy_keeps_changed_numbers_and_negation():
    a = 'この施設について確認できたのは、こちらの資料に掲載された営業時間が午前9時からとなっているということです。'
    assert '午前10時' in dedupe_repeated_answer(a+'\n\n'+a.replace('午前9時','午前10時'))
    b = 'この施設について確認できたのは、こちらの資料に記載された条件で利用することができるということです。'
    assert 'できない' in dedupe_repeated_answer(b+'\n\n'+b.replace('できる','できない'))

def test_repeated_reply_for_actual_change_does_not_claim_unchanged():
    assert distinct_plan_reply('外しました。', ['外しました。'], changed=True) == 'プランを更新しました。'

import pytest

@pytest.mark.asyncio
async def test_edit_delegated_as_question_has_code_reply(monkeypatch):
    from app.schemas.plan import PlanPayload, PlanState
    from app.usecases.plan_day import PlanTurn
    from app.usecases.chat_turn import stream_chat_turn
    from app.core.settings import Settings
    from langchain_core.messages import HumanMessage
    shown = PlanPayload(status='ok', plan_state=PlanState())
    turn = PlanTurn(plan_payload=shown, lang='en', user_text='Back to our plan, can you give us longer for lunch?')
    async def block(*a):
        return 'Current plan'
    async def no_hint(*a):
        return None
    monkeypatch.setattr('app.usecases.plan_edit_tool.shown_plan_block', block)
    monkeypatch.setattr('app.usecases.chat_turn._placeless_hint', no_hint)
    class Graph:
        async def astream_events(self, *a, **kw):
            yield {'event':'on_tool_start', 'name':'edit_plan', 'run_id':'edit', 'data':{'input':{}}}
            turn.question = True  # run_plan_day returns shown, without adding an edited payload
            yield {'event':'on_tool_end', 'name':'edit_plan', 'run_id':'edit', 'data':{'output':'Current plan'}}
            raise AssertionError('No narration is needed for a delegated edit with no change')
    events = [e async for e in stream_chat_turn([{'role':'user', 'content':turn.user_text}],
        plan_turn=turn, graph=Graph(), settings=Settings())]
    assert [e['data']['text'] for e in events if e['event'] == 'token'] == ['The plan remains unchanged.']
    assert not any(e['event'] in ('plan','error') for e in events)
    assert events[-1]['event'] == 'done'

def test_marker_only_actual_change():
    assert strip_history_markers('(Plan displayed. See “Current plan” for its contents.)', 'en', changed=True) == 'I updated the plan.'

def test_confirmation_never_drops_safety_clause():
    text = 'クマの危険があるため一次情報でご確認ください。一次情報でご確認ください。'
    assert 'クマの危険' in dedupe_confirmation(text)
