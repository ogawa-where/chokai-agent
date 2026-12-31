"""自然な言い方を、表示中の行程への操作として検証する。"""

import pytest

from app.core.settings import Settings
from app.usecases.chat_turn.agent_graph import build_graph
from app.usecases.chat_turn.graph_state import initial_state
from app.usecases.dialogue.edit_requested import edit_requested
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.read.edit_request import PlanEditOp, ops_from_text
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.plan_readers import normal_plan_readers, recognized_plan_request
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.planning.edit.test_edit_ops import turn as base_turn
from tests.planning.edit.test_planning_edit_engine import D
from tests.support.chat_fakes import ScriptedChatModel


def turn(shown=None, text=""):
    return base_turn(shown, text, lang="en" if text.isascii() else "ja")


@pytest.mark.parametrize(
    "text",
    [
        "ちょっと詰め込みすぎかな。ひとつ減らして",
        "Feels a bit packed. Can you remove one stop?",
        "さっきのプランに戻って、最後の寄り道は減らして",
        "Back to our plan, can you remove the last detour?",
    ],
)
@pytest.mark.asyncio
async def test_remove_one_never_adds(text):
    t = turn(text=text)
    ops = ops_from_text(text, t)
    assert [o.op for o in ops] == ["fewer"]
    assert edit_requested(t) and not normal_plan_readers(t)
    p = await run_plan_day(PlanDayArgs(), t)
    assert len(activities(p)) == len(activities(t.plan_payload)) - 1
    assert set(activities(p)) < set(activities(t.plan_payload))


@pytest.mark.parametrize(
    "text,kind",
    [
        ("やっぱり短い散歩をひとつ足せる？", "short_walk"),
        ("午後に短い散歩を足せる？", "short_walk"),
        ("短い散歩を足して", "short_walk"),
        ("Actually, could you add one short walk?", "short_walk"),
        ("Could you add a short walk in the afternoon?", "short_walk"),
        ("水辺で休む時間も足せるかな", "water_break"),
        ("Could you add some time to relax by the water?", "water_break"),
        ("午後の体験を別の景色のいいところに替えて", "scenic"),
        ("Swap the afternoon activity for somewhere with a view", "scenic"),
        ("わかった。午後は屋根のある体験に替えて", "indoor"),
        ("Okay, swap the afternoon for something sheltered", "indoor"),
    ],
)
@pytest.mark.asyncio
async def test_attribute_candidates_are_verified(text, kind):
    t = turn(text=text)
    ops = ops_from_text(text, t)
    assert len(ops) == 1 and ops[0].kind == kind
    assert edit_requested(t) and not normal_plan_readers(t)
    before = t.plan_payload.model_dump()
    p = await run_plan_day(PlanDayArgs(), t)
    assert t.plan_payload.model_dump() == before
    assert p.edit_result and p.status == "ok"
    added = set(activities(p)) - set(activities(t.plan_payload))
    for aid in added:
        a = D.activities[aid]
        if kind == "short_walk":
            assert a.dmax <= 60 and any(w in a.title.lower() for w in ("散歩", "散策", "遊歩", "フットパス", "walk"))
        if kind == "water_break":
            assert "water" in (a.primary_tag, a.secondary_tag) and a.dmax <= 60
        if kind == "scenic":
            assert D.value_tags[aid]["view"] > 0
        if kind == "indoor":
            assert a.indoor_outdoor == "indoor"
        if ops[0].when:
            assert activities(p)[aid].slot == ops[0].when
    if not added:
        assert not p.edit_result["changed"]
        assert "好み" not in p.change_note and "materials" not in p.change_note


@pytest.mark.parametrize(
    "text",
    [
        "歩く量は少なめで、休憩多めにして",
        "Less walking and more breaks, please",
        "全体にゆったりした感じにして",
        "Make the whole day more relaxed, please",
        "もう少し歩くところを減らして",
        "Can you reduce the walking a bit?",
        "Nothing too strenuous, please",
        "写真をゆっくり撮れるプランがいい",
        "I'd like plenty of time for photos",
        "その分、休む時間を取りたい",
        "I'd rather use that time for a break",
        "同じお願いだけど、最後は予定を詰めずにのんびりしたい",
        "Same request really, I just want the end of the day to feel unhurried",
    ],
)
@pytest.mark.asyncio
async def test_relaxed_does_not_extend_return(text):
    t = turn(text=text)
    ops = ops_from_text(text, t)
    assert ops and ops[0].op == "fewer" and ops[0].kind == "relaxed"
    p = await run_plan_day(PlanDayArgs(), t)
    assert p.plan_state.conditions.end_time == t.plan_payload.plan_state.conditions.end_time
    assert len(activities(p)) <= len(activities(t.plan_payload))
    assert p.edit_result
    if p.edit_result["changed"]:
        assert p.plan_state.day.pace == "slow"
    assert "終了を" not in p.change_note and "Extended" not in p.change_note


@pytest.mark.parametrize(
    "text,kind",
    [
        ("お昼は地元のものを食べたいな", "local"),
        ("I'd like something local for lunch", "local"),
        ("お昼は地元の料理がいい", "local"),
        ("Can we have something local for lunch?", "local"),
        ("I'd like local food for lunch", "local"),
        ("お昼を少し早めにしたいんだけど", "earlier"),
        ("Can we have lunch a bit earlier?", "earlier"),
        ("さっきのプランに戻るね。お昼の休憩を長くして", "longer"),
        ("Back to our plan, can you give us longer for lunch?", "longer"),
        ("つまり、ごはんの時間をもう少しゆっくり取りたいってこと", "longer"),
        ("I mean I'd rather not rush our meal", "longer"),
        ("お昼はもう少しゆっくりにして", "longer"),
        ("つまり食後に急ぎたくないんだ", "longer"),
        ("I mean I don't want to rush after eating", "longer"),
    ],
)
@pytest.mark.asyncio
async def test_unsupported_lunch_adjustment_explains_without_other_edits(text, kind):
    t = turn(text=text)
    assert ops_from_text(text, t) == [PlanEditOp(op="set_lunch", kind=kind)]
    assert edit_requested(t) and not normal_plan_readers(t)
    p = await run_plan_day(PlanDayArgs(), t)
    assert p.slots == t.plan_payload.slots
    assert not p.edit_result["changed"]
    assert p.edit_result["not_applied"][0]["reason"] == "lunch_" + kind
    assert "好み" not in p.change_note and "materials" not in p.change_note and "雨の日" not in p.change_note
    assert ("You could" if t.lang == "en" else "案") in p.change_note


@pytest.mark.parametrize(
    "text", ["午前と午後の体験を入れ替えられる？", "Can you switch the morning and afternoon activities?"]
)
@pytest.mark.asyncio
async def test_switch_periods(text):
    t = turn(text=text)
    old = activities(t.plan_payload)
    ops = ops_from_text(text, t)
    assert ops and all(o.op == "move" for o in ops)
    assert {o.target: o.when for o in ops} == {
        a: "afternoon" if s.slot == "morning" else "morning" for a, s in old.items()
    }
    assert edit_requested(t)
    p = await run_plan_day(PlanDayArgs(), t)
    assert p.edit_result
    if p.edit_result["changed"]:
        assert all(activities(p)[o.target].slot == o.when for o in ops)
    else:
        assert p.slots == t.plan_payload.slots and "materials" not in p.change_note


@pytest.mark.parametrize(
    "text", ["プランの話に戻って、午後は一か所だけにして", "Back to the plan, let's do just one afternoon stop"]
)
def test_one_afternoon_is_idempotent(text):
    t = turn(text=text)
    first = run_plan_edit([], t)
    assert sum(s.slot == "afternoon" for s in activities(first).values()) <= 1
    second = run_plan_edit([], turn(first, text))
    assert second.slots == first.slots
    assert not second.edit_result["changed"]
    assert ("already" if text.isascii() else "すでに") in second.change_note


@pytest.mark.parametrize(
    "text",
    [
        "雨が降ったら散策はやめた方がいい？",
        "雨なら予定を変えた方がいい？",
        "Should we skip that walk if it rains?",
        "Should we stop the walk if we hear thunder?",
        "最初の散歩って何分くらいかかるの？",
        "How long does the first walk take?",
        "鳥海山の名前の由来も気になる",
        "I'm curious about the name Mount Chokai. Where's it from?",
        "鳥海山の名前って不思議だよね。由来は？",
        "Mount Chokai is an interesting name. Where does it come from?",
    ],
)
@pytest.mark.asyncio
async def test_plan_questions_have_no_planning_tools(text):
    t = turn(text=text)
    assert not ops_from_text(text, t) and not edit_requested(t)
    assert not recognized_plan_request(t)
    model = ScriptedChatModel(script=[{"content": "案内です。"}])
    graph = build_graph(model, settings=Settings(force_first_tool_call=False))
    await graph.ainvoke(initial_state([{"role": "user", "content": text}]), {"configurable": {"plan_turn": t}})
    assert not {"plan_day", "edit_plan"} & {s["function"]["name"] for s in model.seen_tools[0]}
    p = await run_plan_day(PlanDayArgs(), t)
    assert p is t.plan_payload and t.question and not t.payloads


@pytest.mark.parametrize(
    "text", ["How tall is Mount Chokai?", "I'm curious about the name Mount Chokai. Where's it from?"]
)
@pytest.mark.asyncio
async def test_fact_questions_do_not_continue_pending_intake(text):
    t = turn(text=text)
    t.plan_payload.status = "need_date"
    model = ScriptedChatModel(script=[{"content": "An answer."}])
    graph = build_graph(model, settings=Settings(force_first_tool_call=False))
    await graph.ainvoke(initial_state([{"role": "user", "content": text}]), {"configurable": {"plan_turn": t}})
    assert not {"plan_day", "edit_plan"} & {s["function"]["name"] for s in model.seen_tools[0]}


def test_missing_morning_or_afternoon_explains_switch_failure():
    t = turn(text="午前と午後の体験を入れ替えられる？")
    t.plan_payload.slots = [s for s in t.plan_payload.slots if s.slot != "afternoon"]
    p = run_plan_edit([], t)
    assert p.slots == t.plan_payload.slots
    assert p.edit_result["not_applied"][0]["reason"] == "missing_pair"
    assert "入れ替えられません" in p.change_note


def test_lunch_rephrase_keeps_the_reason_and_meal_alternative():
    t = turn(text="お昼の休憩を長くして")
    first = run_plan_edit([], t)
    second = run_plan_edit([], turn(first, "つまり、ごはんの時間をもう少しゆっくり取りたいってこと"))
    assert second.slots == first.slots and not second.edit_result["changed"]
    assert second.change_note != first.change_note
    assert "昼食" in second.change_note and "午後" in second.change_note
    assert "出発時刻" not in second.change_note


@pytest.mark.asyncio
async def test_switch_applies_when_both_periods_are_feasible():
    from tests.planning.edit.test_planning_edit_engine import run, setup

    st = setup(540)
    st.day.include = {"ACT-0106": "morning", "ACT-0214": "afternoon"}
    st.day.edit_area = "kisakata_nakajimadai"
    t = turn(run(st), "午前と午後の体験を入れ替えられる？")
    before = activities(t.plan_payload)
    p = await run_plan_day(PlanDayArgs(), t)
    assert p.edit_result["changed"]
    assert set(activities(p)) == set(before)
    assert all(activities(p)[a].slot != row.slot for a, row in before.items())


@pytest.mark.parametrize("text", ["午後は一か所だけにして", "Let's do just one afternoon stop"])
@pytest.mark.asyncio
async def test_one_afternoon_from_zero_requests_an_addition_in_that_period(text):
    t = turn(text=text)
    t.plan_payload.slots = [s for s in t.plan_payload.slots if s.slot != "afternoon"]
    assert ops_from_text(text, t) == [PlanEditOp(op="more", when="afternoon", kind="one")]
    assert not normal_plan_readers(t)
    p = await run_plan_day(PlanDayArgs(), t)
    assert p.edit_result and "好み" not in p.change_note
    assert set(activities(t.plan_payload)) <= set(activities(p))


@pytest.mark.parametrize(
    "text",
    [
        "季節を変えて同じ場所を撮るのも楽しそう",
        "It'd be fun to photograph the same place in different seasons",
        "でも写真を撮りに行くとなると出かけちゃう",
        "But I'll always go out for a photo",
    ],
)
@pytest.mark.asyncio
async def test_photo_reflections_do_not_edit_or_note_plan_preferences(text):
    t = turn(text=text)
    assert not edit_requested(t) and not ops_from_text(text, t)
    model = ScriptedChatModel(script=[{"content": "That sounds fun."}])
    graph = build_graph(model, settings=Settings(force_first_tool_call=True))
    await graph.ainvoke(initial_state([{"role": "user", "content": text}]), {"configurable": {"plan_turn": t}})
    assert not model.seen_tools[0]
    assert not t.payloads


@pytest.mark.parametrize(
    "text", ["午後の寄り道を絞って、のんびりしたいって意味ね", "Less walking in the afternoon and more breaks, please"]
)
@pytest.mark.asyncio
async def test_relaxed_afternoon_does_not_remove_morning_stops(text):
    t = turn(text=text)
    assert ops_from_text(text, t)[0].when == "afternoon"
    morning = {a for a, row in activities(t.plan_payload).items() if row.slot == "morning"}
    p = await run_plan_day(PlanDayArgs(), t)
    assert morning <= set(activities(p))


@pytest.mark.asyncio
async def test_relaxed_afternoon_without_afternoon_keeps_morning_duration():
    t = turn(text="午後の寄り道を絞って、のんびりしたいって意味ね")
    morning = next(s for s in t.plan_payload.slots if s.activity_id and s.slot == "morning")
    t.plan_payload.slots = [morning]
    p = await run_plan_day(PlanDayArgs(), t)
    assert p.slots == t.plan_payload.slots
    assert not p.edit_result["changed"]


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("op", ["set_start", "set_end"])
@pytest.mark.parametrize("route", ["plan_day", "edit_plan"])
@pytest.mark.asyncio
async def test_unchanged_time_acknowledges_the_condition(lang, op, route):
    from app.usecases.chat_turn.plan_narration import chat_plan_text
    from app.usecases.planning.core.plan_view import clock
    from tests.planning.edit.test_planning_edit_engine import run, setup

    t = base_turn(shown=run(setup(540), lang=lang), lang=lang)
    before = t.plan_payload
    value = getattr(before.plan_state.conditions, "start_time" if op == "set_start" else "end_time").value
    value = value if value is not None else 16 * 60
    when = clock(value)
    t.user_text = (
        (f"Start at {when}" if op == "set_start" else f"Back by {when}")
        if lang == "en"
        else (f"出発は{when}からにして" if op == "set_start" else f"帰りは{when}までにしたい")
    )
    # 前の直しの記録を持つ表示中プランでも、前の返事へ戻らない。
    before.edit_result = {"reply": "Old edit reply", "changed": True}
    before.change_note = ""
    p = (
        await run_plan_day(PlanDayArgs(), t)
        if route == "plan_day"
        else run_plan_edit([PlanEditOp(op=op, time=t.user_text)], t)
    )
    assert p.slots == before.slots
    answer = chat_plan_text(p, t, Settings())
    assert when in answer
    assert (p.departure.time if op == "set_start" else p.return_leg.time) in answer
    assert ("itinerary stays" if lang == "en" else "行程はそのまま") in answer
    assert not any(s in answer for s in ["preference", "好み", "materials", "Old edit reply"])
    if route == "edit_plan":
        assert not p.question
        assert "unresolved_or_unchanged_time" not in str(p.edit_result)
        assert p.edit_result["reply"] == answer


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_time_ack_never_claims_unmet_or_changed_itinerary(lang):
    from app.usecases.planning.run.edit_texts import unchanged_time_reply

    t = base_turn(lang=lang)
    before = t.plan_payload
    assert unchanged_time_reply(before, before, [PlanEditOp(op="set_end", time="until 9:00")], lang) is None
    assert unchanged_time_reply(before, before, [PlanEditOp(op="set_start", time="10:30")], lang) is None
    assert (
        unchanged_time_reply(
            before, before, [PlanEditOp(op="set_end", time="until 17:00"), PlanEditOp(op="fewer")], lang
        )
        is None
    )
    after = before.model_copy(deep=True)
    after.slots.pop()
    assert unchanged_time_reply(before, after, [PlanEditOp(op="set_end", time="until 17:00")], lang) is None


@pytest.mark.parametrize("text", ["Tell me about the Kujukushima in Kisakata too", "九十九島のことも教えて"])
@pytest.mark.asyncio
async def test_c2_kujukushima_question_searches_without_preference(text):
    t = turn(text=text)
    model = ScriptedChatModel(script=[{"content": "An answer."}])
    graph = build_graph(model, settings=Settings(force_first_tool_call=True))
    await graph.ainvoke(initial_state([{"role": "user", "content": text}]), {"configurable": {"plan_turn": t}})
    names = {s["function"]["name"] for s in model.seen_tools[0]}
    assert names & {"search_knowledge", "grep_knowledge"}
    assert not names & {"plan_day", "edit_plan"}


def test_name_origin_eval_allows_factual_uncertainty_but_rejects_edit_refusal():
    import json
    import re
    from pathlib import Path

    cases = map(
        json.loads, (Path(__file__).resolve().parents[4] / "eval/dialogue/cases.jsonl").read_text().splitlines()
    )
    case = next(c for c in cases if c["id"] == "L2-EN-EDIT-103")
    pattern = case["turns"][3]["expect"]["answer.not_regex"]
    assert not re.search(pattern, "So I couldn't confirm the etymology of Chokai in the materials I have.")
    assert re.search(pattern, "I couldn't confirm a change in the materials I have.")
    assert re.search(pattern, "Plan displayed")


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_already_timely_edit_keeps_slots_without_replanning(monkeypatch, lang):
    from app.usecases.chat_turn.plan_narration import chat_plan_text
    from tests.planning.edit.test_planning_edit_engine import run, setup

    shown = run(setup(540), lang=lang)
    assert shown.return_leg and shown.return_leg.time < "16:00"
    t = base_turn(shown=shown, lang=lang, text="Back by 16:00" if lang == "en" else "帰りは16時までにしたい")

    def no_rebuild(*a, **kw):
        raise AssertionError("An already timely itinerary must keep its durations and order")

    monkeypatch.setattr("app.usecases.planning.run.engine.plan", no_rebuild)
    p = run_plan_edit([], t)
    assert p.slots == shown.slots and p.return_leg == shown.return_leg
    assert p.plan_state.conditions.end_time.value == 960
    assert shown.plan_state.conditions.end_time.value is None
    assert "16:00" in p.change_note
    t2 = base_turn(shown=p, lang=lang, text=t.user_text, previous=p.change_note)
    again = run_plan_edit([], t2)
    assert "16:00" in again.edit_result["reply"]
    assert "16:00" in chat_plan_text(again, t2, Settings())
    assert not again.question


@pytest.mark.parametrize(
    "text",
    [
        "でも写真を撮りに出かけちゃう。午後の温泉は外して",
        "But I'll always go out for a photo. Remove the last stop.",
        "何分かかる？午後の温泉は外して",
        "Should we leave? Remove the last stop.",
    ],
)
def test_reflection_or_question_does_not_mask_edit(text):
    from app.usecases.planning.read.edit_parse import is_plan_question, is_plan_reflection

    assert not is_plan_reflection(text)
    assert not is_plan_question(text)
    assert any(o.op == "remove" for o in ops_from_text(text, turn(text=text)))


@pytest.mark.parametrize(
    "text", ["別の季節も楽しそう", "つい散歩しちゃう", "It'd be fun to explore", "I'll always enjoy the view"]
)
def test_general_reflections(text):
    from app.usecases.planning.read.edit_parse import is_plan_reflection

    assert is_plan_reflection(text)


@pytest.mark.parametrize(
    "text,required",
    [
        ("午前と午後を入れ替えて、帰りは16時までにして", {"move", "set_end"}),
        ("昼食を早めて、温泉を外して", {"set_lunch", "remove"}),
    ],
)
def test_compound_ops_and_return_deadline(text, required):
    t = turn(text=text)
    ops = ops_from_text(text, t)
    assert required <= {o.op for o in ops}
    p = run_plan_edit(ops, t, user_text=text)
    if "set_end" in required:
        assert p.return_leg and p.return_leg.time <= "16:00"
        assert p.plan_state.conditions.end_time.value <= 960


@pytest.mark.parametrize(
    "text",
    ["日帰り温泉の料金は？", "プランにある滝は何という名前？", "Can you explain the plan?", "Tell me about the plan"],
)
def test_pending_information_questions_are_not_plan_requests(text):
    from app.schemas.plan import PlanPayload, PlanState
    from app.usecases.dialogue.plan_day_routing import pending_plan_allowed

    assert not pending_plan_allowed(PlanPayload(status="need_date", plan_state=PlanState()), text)
