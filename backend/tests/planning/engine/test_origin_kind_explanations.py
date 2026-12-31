"""出発地・受け入れ・種類・発話に基づく説明（ja/en）。"""

import re
from datetime import date

import pytest

from app.usecases.i18n import t
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.turn_args import InterestChange, PlanDayArgs
from app.usecases.planning.read.area_mentions import area_mention
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.shown_plan_replies import acceptance_edit_spec
from tests.planning.edit.test_edit_ops import turn
from tests.planning.edit.test_planning_edit_engine import NOW, D, run, setup
from tests.support.planning_fakes import fair


@pytest.mark.parametrize("text", ["6時に鉾立から", "from Hokodate", "酒田から飛島へ"])
def test_origin_is_not_area(text):
    assert area_mention(text, D, allow_origin=False) == ("tobishima" if "飛島へ" in text else None)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_closed_mountain_builds_elsewhere_with_explanation(lang):
    st = setup(540)
    st.conditions.visit_date.value = date(2026, 11, 7)
    st.excluded_areas = [a for a in D.areas if a != "hokodate_blueline"]
    result = plan(st, NOW, fair(st.conditions.visit_date.value, now=NOW), data=D, lang=lang)
    assert result.status == "ok"
    assert result.area.id != "hokodate_blueline"
    assert any(("closed for winter" if lang == "en" else "山上は冬期閉鎖なので") in n for n in result.notes)
    assert result.plan_state.excluded_areas == []


@pytest.mark.parametrize("lang,text", [("ja", "滝を足して"), ("en", "add a waterfall"), ("en", "add falls")])
def test_waterfall_is_a_specific_kind(lang, text):
    tr = turn(text=text, lang=lang)
    ops = ops_from_text(text, tr)
    assert ops[0].kind == "waterfall"
    result = run_plan_edit(ops, tr, user_text=text)
    added = {s.activity_id for s in result.slots if s.activity_id} - {
        s.activity_id for s in tr.plan_payload.slots if s.activity_id
    }
    assert all(re.search("滝|waterfall|falls", D.activities[a].title, re.I) for a in added)
    if result.question:
        for option in result.question.options:
            if option.action.kind == "edit" and option.action.value:
                assert "丸池" not in option.label
    assert result.change_note


@pytest.mark.parametrize("lang,text", [("ja", "温泉は最後にして"), ("en", "put hot springs last")])
def test_kind_already_last(lang, text):
    shown = run(setup(), lang)
    tr = turn(shown, text, lang)
    result = run_plan_edit(ops_from_text(text, tr), tr, user_text=text)
    assert result.slots == shown.slots
    assert ("最後" if lang == "ja" else "last") in result.change_note
    assert result.question is None


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_profile_interests_not_claimed_as_spoken(lang):
    from app.usecases.planning.write.experience import decide

    st = setup(540)
    decision = decide(st, NOW, fair(st.conditions.visit_date.value, now=NOW), D, lang, area=None, place_label=None)
    assert decision.question
    assert "お好きと伺" not in decision.question.text
    assert "Since you like" not in decision.question.text


@pytest.mark.parametrize(
    "key,kw",
    [
        ("answer.made", dict(day="Sunday", where="", n=1)),
        ("decision.placed", dict(count=1, start="10:00", end="11:00", lunch="")),
    ],
)
def test_english_singular(key, kw):
    assert "1 experience" in t(key, "en", **kw)
    assert "1 experiences" not in t(key, "en", **kw)


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,text", [("ja", "それでいい"), ("en", "sounds good")])
@pytest.mark.parametrize("detour", [False, True])
async def test_keep_only_offer_acceptance(lang, text, detour):
    from langchain_core.messages import AIMessage, HumanMessage

    from app.core.settings import Settings
    from app.schemas.plan import PlanAction, Question, QuestionOption
    from app.usecases.chat_turn import stream_chat_turn

    shown = run(setup(), lang)
    shown.change_note = "No change fits." if lang == "en" else "この直しは入りません。"
    shown.question = Question(
        kind="edit",
        key="edit",
        text=shown.change_note,
        options=[QuestionOption(label="このままで", action=PlanAction(kind="skip_question", key="edit"))],
    )
    assert acceptance_edit_spec(shown, text) is None
    previous = "Lunch is here." if detour else shown.change_note
    tr = turn(shown, text, lang)
    events = [
        e
        async for e in stream_chat_turn(
            [AIMessage(content=previous), HumanMessage(content=text)], plan_turn=tr, settings=Settings()
        )
    ]
    reply = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    assert ("このプランを登録" if lang == "ja" else "Save this plan") in reply
    assert not any(e["event"] == "plan" for e in events)


@pytest.mark.parametrize("lang,text", [("ja", "おまかせ"), ("en", "up to you")])
def test_delegation_cannot_invent_hiking_interest(lang, text):
    from app.schemas.plan import PlanState

    applied = apply_args(
        PlanDayArgs(
            interest_changes=[InterestChange(tag="mountain", direction="like", strength="strong", evidence=text)]
        ),
        PlanState(),
        text,
        NOW.date(),
        D,
        lang=lang,
    )
    assert "mountain" not in applied.state.interests


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,text", [("ja", "自然、静かな場所"), ("en", "nature, quiet places")])
async def test_nature_ack_is_not_doubled(lang, text):
    from tests.planning.intake.test_intake_remainder import Talk

    talk = Talk(lang)
    await talk.say("なんかいい感じのプランつくって" if lang == "ja" else "any good day trip here")
    await talk.say(text)
    assert "got it. Understood." not in talk.bubble
    assert "ですね。承知しました。" not in talk.bubble


@pytest.mark.parametrize("lang,text", [("ja", "温泉は最後にして"), ("en", "put hot springs last")])
def test_two_baths_already_end_with_bath(lang, text):
    shown = run(setup(), lang)
    bath = next(s for s in shown.slots if s.activity_id and D.activities[s.activity_id].primary_tag == "onsen")
    other = next(a for a in D.activities.values() if a.primary_tag == "onsen" and a.id != bath.activity_id)
    earlier = bath.model_copy(
        deep=True, update={"activity_id": other.id, "title": other.name(lang), "start": "10:00", "end": "11:00"}
    )
    shown.slots.insert(0, earlier)
    result = run_plan_edit(ops_from_text(text, turn(shown, text, lang)), turn(shown, text, lang), user_text=text)
    assert result.slots == shown.slots
    assert ("も温泉ですが" if lang == "ja" else "also hot spring") in result.change_note
    assert result.change_note.count("、") >= 0 and len(result.change_note) > 20
    assert result.question is None
