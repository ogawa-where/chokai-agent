"""直しの発話（ja/en）。"""

import pytest

from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.shown_plan_replies import information_reply, proposal_reply
from tests.support.edit_ops_support import turn
from tests.support.planning_edit_engine_support import context, setup
from tests.support.planning_fakes import D


@pytest.mark.parametrize(
    "text",
    [
        "もう少しゆっくりにして",
        "もっとゆっくりめで",
        "のんびりにして",
        "余裕を持って",
        "詰め込みすぎ",
        "slower please",
        "more relaxed",
        "less packed",
    ],
)
def test_pace_really_removes_stop(text):
    t = turn(text=text, lang="en" if text.isascii() else "ja")
    ops = ops_from_text(text, t)
    assert ops and ops[0].op == "fewer"
    p = run_plan_edit(ops, t)
    assert set(activities(p)) < set(activities(t.plan_payload))
    assert ("外し" if t.lang == "ja" else "Removed") in p.change_note


@pytest.mark.parametrize("text", ["で、昼は牧場でジェラート食べたい", "For lunch I want gelato at Tsuchida Farm"])
def test_named_lunch_truthful(text):
    t = turn(text=text, lang="en" if text.isascii() else "ja")
    ops = ops_from_text(text, t)
    assert ops and ops[0].op == "set_lunch" and ops[0].target == "LUNCH-0002"
    p = run_plan_edit(ops, t)
    selected = any(s.lunch and s.lunch.spot_id == "LUNCH-0002" for s in p.slots)
    assert selected or ("合わない" if t.lang == "ja" else "does not fit") in p.change_note
    assert "更新しました" not in p.change_note


@pytest.mark.parametrize(
    "lang,text", [("ja", "丸池様は前行ったから外して"), ("en", "Remove Maruike Pond, I have already visited")]
)
def test_absent_remove_dismisses(lang, text):
    t = turn(text=text, lang=lang)
    t.plan_payload.slots = [s for s in t.plan_payload.slots if s.activity_id != "ACT-0214"]
    assert "ACT-0214" not in activities(t.plan_payload)
    p = run_plan_edit(ops_from_text(text, t), t)
    assert p.slots == t.plan_payload.slots
    assert any(d.id == "ACT-0214" for d in p.plan_state.dismissed)
    assert ("今のプランに入っていません" if lang == "ja" else "not in the current plan") in p.change_note
    assert ("この会話" if lang == "ja" else "this conversation") in p.change_note


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "ベンチで休めるとこ入れて"),
        ("en", "Add a bench to sit and rest"),
        ("ja", "お昼はちゃんと座って食べたい"),
        ("en", "I want a seated lunch"),
        ("ja", "ごはんやすいとこ"),
        ("en", "A cheap lunch please"),
    ],
)
def test_rest_and_food_not_an_extra_stop(lang, text):
    reply = information_reply(text, turn().plan_payload, D, lang)
    assert reply
    assert "もう1つ" not in reply and "どの場所のこと" not in reply
    assert "another experience" not in reply


@pytest.mark.parametrize("lang,text", [("ja", "帰りの電車は16時台がいいです"), ("en", "Return train at 4 pm")])
def test_return_train_reads_end(lang, text):
    t = turn(text=text, lang=lang)
    ops = ops_from_text(text, t)
    assert ops and ops[0].op == "set_end"
    p = run_plan_edit(ops, t)
    assert p.return_leg
    assert any(w in p.change_note for w in (("帰着", "帰り") if lang == "ja" else ("return", "back")))


@pytest.mark.parametrize("lang,text", [("ja", "代わりになにがいい？"), ("en", "What would be good instead?")])
def test_alternative_clarifies_without_target(lang, text):
    t = turn(text=text, lang=lang)
    p = proposal_reply(t)
    assert p.slots == t.plan_payload.slots
    assert ("どの体験" if lang == "ja" else "Which stop") in p.change_note


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "それでいい"),
        ("ja", "それで"),
        ("ja", "これでいい"),
        ("ja", "OK"),
        ("ja", "いいね"),
        ("ja", "決まり"),
        ("en", "that's fine"),
        ("en", "sounds good"),
        ("en", "perfect"),
    ],
)
@pytest.mark.asyncio
async def test_acceptance_no_tools(lang, text):
    from langchain_core.messages import HumanMessage

    from app.core.settings import Settings
    from app.usecases.chat_turn import stream_chat_turn

    t = turn(lang=lang)
    events = [e async for e in stream_chat_turn([HumanMessage(content=text)], plan_turn=t, settings=Settings())]
    assert not any(e["event"] in ("tool_start", "error") for e in events)
    reply = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert ("このプランで" if lang == "ja" else "this is your plan") in reply
