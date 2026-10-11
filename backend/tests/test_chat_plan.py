"""/chat の plan イベントと照合（21編 §7.1・§7.4）。LLM はフェイク、気象は固定。"""
from __future__ import annotations

from datetime import date

import pytest

from app.core.settings import Settings
from app.usecases.answer_check import fallback_text
from app.usecases.plan_day import PlanTurn
from tests.planning_fakes import NOW, fair, state
from tests.test_chat_turn import ANSWER, SEARCH_STEP, ScriptedChatModel, collect, kinds, only, store  # noqa: F401

DAY = date(2026, 10, 18)
MSG = "10月18日に車なしで、神社やお寺が好き"
PLAN_STEP = {"tool_calls": [{"name": "plan_day", "id": "call_p", "args": {
    "date_text": "10月18日",
    "has_car": {"value": False, "evidence": "車なしで"},
    "interest_changes": [{"tag": "faith_history", "direction": "like", "strength": "strong",
                          "evidence": "神社やお寺が好き"}],
}}]}


def turn(**kw) -> PlanTurn:
    return PlanTurn(now=NOW, weather=fair(DAY), **kw)


@pytest.mark.asyncio
async def test_plan_event_comes_before_tool_end_and_tokens(store):
    t = turn()
    llm = ScriptedChatModel(script=[PLAN_STEP, {"content": "カードの注意をご確認ください。よい1日を。"}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=t)
    k = kinds(events)
    assert k[:3] == ["tool_start", "plan", "tool_end"]
    assert k.index("plan") < k.index("token")
    assert k[-1] == "done"
    (start,) = only(events, "tool_start")
    assert start["tool"] == "plan_day" and start["label"] == "プランを組んでいます"
    (p,) = only(events, "plan")
    assert p["status"] == "ok" and p["date"] == "2026-10-18"
    assert p["plan_state"]["conditions"]["has_car"]["value"] is False
    (end,) = only(events, "tool_end")
    assert end["tool"] == "plan_day" and end["hit_count"] >= 1
    assert "".join(x["text"] for x in only(events, "token")) == "カードの注意をご確認ください。よい1日を。"
    # LLM に返したのは要約だけ（カードの全体ではない）
    tool_msg = llm.seen_messages[1][-1]
    assert len(str(tool_msg.content)) <= 1500


@pytest.mark.asyncio
async def test_violating_answer_is_replaced_by_the_template(store):
    t = turn()
    bad = "10月18日（土）は鳥海山に必ず行けます。入館料は999円です。"
    llm = ScriptedChatModel(script=[PLAN_STEP, {"content": bad}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=t)
    text = "".join(x["text"] for x in only(events, "token"))
    assert text == fallback_text(t.latest)
    assert "999円" not in text


@pytest.mark.asyncio
async def test_need_date_turn(store):
    t = turn()
    step = {"tool_calls": [{"name": "plan_day", "id": "c1", "args": {
        "youngest": {"value": "elementary_low", "evidence": "子ども"}}}]}
    llm = ScriptedChatModel(script=[step, {"content": " "}])
    events = await collect(messages=[{"role": "user", "content": "子どもと日帰りで行きたい"}],
                           llm=llm, store=store, plan_turn=t)
    (p,) = only(events, "plan")
    assert p["status"] == "need_date" and p["date_chips"]
    assert "行く日を教えてください" in "".join(x["text"] for x in only(events, "token"))


@pytest.mark.asyncio
async def test_plan_state_adds_the_current_plan_to_the_system_prompt(store):
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    await collect(messages=[{"role": "user", "content": "午後のやつの駐車場は？"}], llm=llm, store=store,
                  plan_state=state(DAY), plan_turn=turn())
    system = llm.seen_messages[0][0].content
    assert "## 現在のプラン" in system and "10月18日（日）" in system
    assert "午後:" in system


@pytest.mark.asyncio
async def test_non_plan_turn_streams_as_before(store):
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": ANSWER}])
    events = await collect(messages=[{"role": "user", "content": "丸池様はなぜ青いの？"}], llm=llm, store=store)
    assert "plan" not in kinds(events)
    assert len(only(events, "token")) >= 2  # ためずに逐次流している
    assert "## 現在のプラン" not in llm.seen_messages[0][0].content


@pytest.mark.asyncio
async def test_follow_up_uses_the_incoming_state(store):
    st = state(DAY, has_car=False)
    step = {"tool_calls": [{"name": "plan_day", "id": "c1", "args": {
        "effort": {"value": "easy", "evidence": "もっと楽に"}}}]}
    llm = ScriptedChatModel(script=[step, {"content": "カードの注意をご確認ください。"}])
    events = await collect(messages=[{"role": "user", "content": "もっと楽にして"}], llm=llm, store=store,
                           plan_state=st, plan_turn=turn(), settings=Settings())
    (p,) = only(events, "plan")
    c = p["plan_state"]["conditions"]
    assert c["effort"]["value"] == "easy" and c["has_car"]["value"] is False
    assert p["date"] == "2026-10-18" and p["change_note"]


@pytest.mark.asyncio
async def test_preamble_of_a_later_tool_call_is_not_repeated(store):
    """plan_day のあと、前置きを書いてから別のツールを呼び、最終応答で同じ文を繰り返す（実測）。"""
    t = turn()
    pre = "遊佐で組みました。カードの注意をご確認ください。" * 3
    second = {"preamble": pre, "tool_calls": [{"name": "scope_note", "args": {"reason": "x"}, "id": "c2"}]}
    llm = ScriptedChatModel(script=[PLAN_STEP, second, {"content": pre}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=t)
    assert "".join(x["text"] for x in only(events, "token")) == pre


@pytest.mark.asyncio
async def test_no_tools_are_offered_after_plan_day(store):
    llm = ScriptedChatModel(script=[PLAN_STEP, {"content": "カードの注意をご確認ください。"}])
    await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=turn())
    first = {t["function"]["name"] for t in llm.seen_tools[0]}
    assert "scope_note" in first and "plan_day" in first
    assert llm.seen_tools[1] is None  # plan_day のあとはツール無しで書く


@pytest.mark.asyncio
async def test_scope_note_batched_with_plan_day_is_skipped(store):
    step = {"tool_calls": [*PLAN_STEP["tool_calls"], {"name": "scope_note", "args": {"reason": "x"}, "id": "c9"}]}
    llm = ScriptedChatModel(script=[step, {"content": "カードの注意をご確認ください。"}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=turn())
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day"]


@pytest.mark.asyncio
async def test_scope_note_after_plan_day_is_skipped(store):
    second = {"tool_calls": [{"name": "scope_note", "args": {"reason": "x"}, "id": "c9"}]}
    llm = ScriptedChatModel(script=[PLAN_STEP, second, {"content": "カードの注意をご確認ください。"}])
    events = await collect(messages=[{"role": "user", "content": MSG}], llm=llm, store=store, plan_turn=turn())
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day"]
