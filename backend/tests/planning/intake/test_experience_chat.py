"""本物のチャットグラフの束縛と、決まった体験の答え（LLM は台本）"""

from datetime import date, datetime

import pytest

from app.schemas.plan import PlanState
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from tests.support.chat_fakes import ANSWER, SEARCH_STEP, ScriptedChatModel, collect, only, store
from tests.support.experience_step_support import run_sync_payload
from tests.support.planning_fakes import fair

NOW = datetime(2026, 10, 24, 20, tzinfo=JST)
DAY = date(2026, 10, 25)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message,shown,expected",
    [
        ("おすすめは？", False, True),
        ("Any recommendations?", False, True),
        ("元滝がいい", True, True),
        ("おまかせで", True, True),
        ("明日", True, True),
        ("駐車場は？", True, False),
        ("おすすめの温泉は？", False, False),
    ],
)
async def test_experience_first_tool_binding(store, message, shown, expected):
    p, st = run_sync_payload() if shown else (None, PlanState())
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    t = PlanTurn(now=NOW, weather=fair(DAY), offer_options=True)
    await collect(
        messages=[{"role": "user", "content": message}],
        llm=llm,
        store=store,
        plan_turn=t,
        plan_payload=p,
        plan_state=st,
    )
    forced = {"type": "function", "function": {"name": "plan_day"}}
    if expected:
        assert llm.seen_tool_choice[0] == forced
    else:
        assert llm.seen_tool_choice[0] != forced


@pytest.mark.asyncio
async def test_chat_emits_experience_question_and_then_warm_reply(store):
    llm = ScriptedChatModel(script=[{"tool_calls": [{"name": "plan_day", "id": "p", "args": {}}]}])
    t = PlanTurn(now=NOW, weather=fair(DAY), offer_options=True)
    events = await collect(messages=[{"role": "user", "content": "おすすめは？"}], llm=llm, store=store, plan_turn=t)
    assert only(events, "plan")[0]["status"] == "need_experience"
    assert "".join(x["text"] for x in only(events, "token")) == t.latest.question.text
    llm = ScriptedChatModel(script=[{"tool_calls": [{"name": "plan_day", "id": "p", "args": {}}]}])
    p = t.latest
    t = PlanTurn(now=NOW, weather=fair(DAY), offer_options=True)
    events = await collect(
        messages=[{"role": "user", "content": "おまかせで"}],
        llm=llm,
        store=store,
        plan_turn=t,
        plan_payload=p,
        plan_state=p.plan_state,
    )
    assert only(events, "plan")[0]["status"] == "need_date"
    text = "".join(x["text"] for x in only(events, "token"))
    assert text.startswith("おまかせで組みますね。")


@pytest.mark.asyncio
async def test_more_experiences_never_calls_llm(store):
    from app.schemas.plan import PlanPayload
    from app.usecases.planning.apply.preferences import push_history
    from tests.support.experience_step_support import decision, liked
    from tests.support.planning_fakes import D

    st = liked("water")
    st.intake = True
    st.asked = ["values", "experience"]
    d = decision(st)
    push_history(st, "experience", "options", None, ",".join(d.option_ids))
    p = PlanPayload(status="need_experience", plan_state=st, question=d.question)
    seen = set(d.option_ids)
    for message in ("他にないですか？", "ほかには？"):
        llm = ScriptedChatModel(script=[])
        turn = PlanTurn(now=NOW, weather=fair(DAY), offer_options=True)
        events = await collect(
            messages=[{"role": "user", "content": message}],
            llm=llm,
            store=store,
            plan_turn=turn,
            plan_payload=p,
            plan_state=p.plan_state,
        )
        assert only(events, "plan")[0]["status"] == "need_experience"
        assert "".join(x["text"] for x in only(events, "token")).startswith("こんなのはどうですか？")
        assert not llm.seen_tool_choice
        p = turn.latest
        ids = {o.activity_id for o in p.question.options if o.activity_id}
        assert not seen & ids
        seen |= ids
