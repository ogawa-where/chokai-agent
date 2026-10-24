"""Actual chat graph bindings and deterministic experience answers, with a scripted LLM."""
from datetime import date, datetime

import pytest

from app.schemas.plan import PlanState
from app.usecases.plan_day import PlanTurn
from app.usecases.planning.dates import JST
from tests.planning_fakes import fair
from tests.test_chat_turn import ANSWER, SEARCH_STEP, ScriptedChatModel, collect, only, store  # noqa: F401
from tests.test_experience_step import run_sync_payload

NOW = datetime(2026,10,24,20,tzinfo=JST)
DAY = date(2026,10,25)


@pytest.mark.asyncio
@pytest.mark.parametrize('message,shown,expected', [
    ('おすすめは？',False,True), ('Any recommendations?',False,True),
    ('元滝がいい',True,True), ('おまかせで',True,True), ('明日',True,True),
    ('駐車場は？',True,False), ('おすすめの温泉は？',False,False),
])
async def test_experience_first_tool_binding(store,message,shown,expected):
    p, st = run_sync_payload() if shown else (None,PlanState())
    llm = ScriptedChatModel(script=[SEARCH_STEP,{'content':ANSWER}])
    t = PlanTurn(now=NOW,weather=fair(DAY),offer_options=True)
    await collect(messages=[{'role':'user','content':message}],llm=llm,store=store,
                  plan_turn=t,plan_payload=p,plan_state=st)
    forced = {'type':'function','function':{'name':'plan_day'}}
    if expected:
        assert llm.seen_tool_choice[0] == forced
    else:
        assert llm.seen_tool_choice[0] != forced


@pytest.mark.asyncio
async def test_chat_emits_experience_question_and_then_warm_reply(store):
    llm = ScriptedChatModel(script=[{'tool_calls':[{'name':'plan_day','id':'p','args':{}}]}])
    t = PlanTurn(now=NOW,weather=fair(DAY),offer_options=True)
    events = await collect(messages=[{'role':'user','content':'おすすめは？'}],llm=llm,store=store,plan_turn=t)
    assert only(events,'plan')[0]['status'] == 'need_experience'
    assert ''.join(x['text'] for x in only(events,'token')) == t.latest.question.text
    llm = ScriptedChatModel(script=[{'tool_calls':[{'name':'plan_day','id':'p','args':{}}]}])
    p=t.latest
    t = PlanTurn(now=NOW,weather=fair(DAY),offer_options=True)
    events = await collect(messages=[{'role':'user','content':'おまかせで'}],llm=llm,store=store,
                          plan_turn=t,plan_payload=p,plan_state=p.plan_state)
    assert only(events,'plan')[0]['status'] == 'need_date'
    text=''.join(x['text'] for x in only(events,'token'))
    assert text.startswith('おまかせで組みますね。')
