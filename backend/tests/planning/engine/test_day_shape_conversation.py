from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.read.day_shape import day_shape_actions, day_shape_request
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.answer_text import slot_sentences
from tests.support.planning_fakes import NOW, fair, state

D = get_planning_data()
DAY = date(2027, 5, 15)


@pytest.mark.parametrize(
    "text,key,value",
    [
        ("午前にもう1つ入れたい", "count_morning", "+1"),
        ("add one more in the morning", "count_morning", "+1"),
        ("午後にもう1つ追加して", "count_afternoon", "+1"),
        ("one more in the afternoon", "count_afternoon", "+1"),
        ("もう1つ入れたい", "count_total", "+1"),
        ("add another stop", "count_total", "+1"),
        ("詰め込みたい", "pace", "full"),
        ("もっと少なくして、ゆっくり", "pace", "slow"),
        ("fewer stops, slower pace", "pace", "slow"),
        ("減らして", "count_total", "-1"),
        ("午後は温泉だけでいい", "period_tag", "afternoon:onsen"),
        ("only an onsen in the afternoon", "period_tag", "afternoon:onsen"),
        ("お昼は午前の近くで", "lunch_position", "morning"),
        ("lunch near the morning", "lunch_position", "morning"),
        ("お昼は午後の近く", "lunch_position", "afternoon"),
        ("lunch near the afternoon", "lunch_position", "afternoon"),
        ("お昼は途中で", "lunch_position", "between"),
        ("lunch halfway", "lunch_position", "between"),
        ("お昼は牧場で", "lunch_spot", None),
        ("lunch at the farm", "lunch_spot", None),
        ("お昼は九十九島の近くで", "lunch_near", None),
        ("lunch near Kujukushima", "lunch_near", None),
    ],
)
def test_requests(text, key, value):
    assert day_shape_request(text)
    actions = dict(day_shape_actions(text, D, state(DAY)))
    assert key in actions
    if value is not None:
        assert actions[key] == value
    shown = plan(state(DAY), NOW, fair(DAY))
    applied = apply_args(
        PlanDayArgs(),
        shown.plan_state,
        text,
        DAY,
        D,
        shown_status="ok",
        current_slots={f"{s.slot}#{i}": s.activity_id for i, s in enumerate(shown.slots) if s.activity_id},
    )
    assert applied.state.day != shown.plan_state.day


@pytest.mark.parametrize(
    "text",
    [
        "お昼はどこで食べられますか？",
        "午前にもう1つ入れなくていい",
        "午前にもう1つ入れないで",
        "don't add another stop",
        "Where can we have lunch?",
        "午後は知らないものだけ",
    ],
)
def test_no_request(text):
    assert not day_shape_actions(text, D)


@pytest.mark.parametrize("status", [None, "need_time", "need_question"])
def test_no_shown_plan(status):
    st = state(DAY)
    out = apply_args(PlanDayArgs(), st, "午前にもう1つ入れたい", DAY, D, shown_status=status)
    assert out.state.day == st.day


def lunch_context():
    from app.usecases.planning.core.assemble import assemble
    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.core.verify import verify_plan

    st = state(DAY, has_car=True, party_size=2, youngest="none")
    st.asked = ["party", "youngest", "has_car", "effort", "interest"]
    ctx = PlanContext.build(D, st, NOW, fair(DAY))
    res = assemble(ctx, {}, [], verify_plan)
    row = next(x for x in res.plan.items if x.kind == "lunch")
    spots = list(D.lunch_spots.values())[:2]
    row.lunch_options = {"between": spots[0], "morning": spots[1], "afternoon": spots[0]}
    return st, ctx, res, row


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_lunch_question_lowest_priority_once_after_plan(lang):
    from app.usecases.planning.write import intake_cards, render

    st, ctx, res, row = lunch_context()
    q = intake_cards.question(st, res, ctx, lang)
    assert q and q.kind == q.key == "lunch"
    assert len(q.options) == 3
    assert q.options[1].action.key == "lunch_position"
    assert q.options[1].action.value == "morning"
    p = plan(st, NOW, fair(DAY), q.options[1].action, lang=lang)
    assert "lunch" in p.plan_state.asked
    st.asked.append("lunch")
    assert intake_cards.question(st, res, ctx, lang) is None
    st.asked.remove("lunch")
    st.intake = True
    assert intake_cards.question(st, res, ctx, lang) is None
    st.asked.append("intake_done")
    assert intake_cards.question(st, res, ctx, lang).kind == "lunch"
    st.intake = False
    st.asked.remove("party")
    st.conditions.party_size.status = "default"
    st.conditions.youngest.status = "default"
    assert intake_cards.question(st, res, ctx, lang).key == "party"


def test_lunch_options_require_different_results():
    from app.usecases.planning.write import intake_cards, render

    st, ctx, res, row = lunch_context()
    spot = next(iter(D.lunch_spots.values()))
    for result in (spot, None):
        row.lunch_options = dict.fromkeys(["between", "morning", "afternoon"], result)
        assert next(s.lunch for s in render.build_slots(res, ctx) if s.lunch).options == []
    row.lunch_options = {"between": spot, "morning": None, "afternoon": spot}
    assert len(next(s.lunch for s in render.build_slots(res, ctx) if s.lunch).options) == 3
    assert intake_cards.question(st, res, ctx) is None


@pytest.mark.asyncio
async def test_day_snapshot_events_and_sources():
    from app.crud.repos_memory import MemoryRepos
    from app.schemas.plan import PlanAction, Question, QuestionOption
    from app.usecases.records.snapshot_store import save_snapshot

    repos = MemoryRepos()
    user = await repos.create_user("DAYTEST1", "Day", "ja")
    conv = await repos.create_conversation(user.id, "Day")
    st = state(DAY)
    first = plan(st, NOW, fair(DAY))
    action = PlanAction(kind="set_condition", key="lunch_position", value="morning")
    first.question = Question(
        kind="lunch", key="lunch", text="Lunch?", options=[QuestionOption(label="Morning", action=action)]
    )
    await save_snapshot(repos, user.id, conv.id, first, "chat", None, None)
    second = plan(first.plan_state, NOW, fair(DAY), action)
    await save_snapshot(repos, user.id, conv.id, second, "plan", action, None, answer_via="tap")
    assert second.plan_state.history[-1].reason == "question"
    third = plan(
        second.plan_state, NOW, fair(DAY), PlanAction(kind="set_condition", key="lunch_position", value="afternoon")
    )
    await save_snapshot(repos, user.id, conv.id, third, "plan", None, None)
    applied = apply_args(PlanDayArgs(), third.plan_state, "お昼は途中で", DAY, D, shown_status="ok")
    fourth = plan(applied.state, NOW, fair(DAY))
    await save_snapshot(repos, user.id, conv.id, fourth, "chat", None, None)
    events = await repos.list_events(user.id)
    assert [e.data["source"] for e in events if e.kind == "lunch_chosen"] == ["question", "control", "text"]
    counts = [e.data for e in events if e.kind == "activity_count"]
    assert len(counts) == 4
    assert all(c["total"] == c["morning"] + c["afternoon"] and isinstance(c["packed"], bool) for c in counts)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_packed_food_checks_come_from_matching_spot_data(lang):
    from app.usecases.planning.write import render

    st, ctx, res, row = lunch_context()
    owner = next(x for x in res.plan.items if x.act)
    owner.act = D.activities["ACT-0101"]
    owner.begin = 540
    owner.end = 960
    row.packed = True
    row.spot = None
    info = next(s.lunch for s in render.build_slots(res, ctx, lang) if s.lunch)
    matching = [spot for spot in D.lunch_spots.values() if spot.site_id in owner.act.site_ids]
    assert matching
    for spot in matching:
        assert any(spot.name[lang] in check and spot.food[lang] in check for check in info.checks)
    unrelated = next(spot for spot in D.lunch_spots.values() if spot.site_id not in owner.act.site_ids)
    assert all(unrelated.name[lang] not in check for check in info.checks)


@pytest.mark.asyncio
async def test_lunch_question_typed_answer():
    from app.schemas.plan import PlanAction, Question, QuestionOption
    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day

    shown = plan(state(DAY), NOW, fair(DAY))
    shown.question = Question(
        kind="lunch",
        key="lunch",
        text="お昼はどのあたりがいいですか？",
        options=[
            QuestionOption(
                label="午前の近く", action=PlanAction(kind="set_condition", key="lunch_position", value="morning")
            )
        ],
    )
    turn = PlanTurn(
        plan_state=shown.plan_state, plan_payload=shown, user_text="午前の近くで", now=NOW, weather=fair(DAY)
    )
    result = await run_plan_day(PlanDayArgs(), turn)
    assert result.plan_state.day.lunch_position == "morning"
    assert "lunch" in result.plan_state.asked
    assert next(h for h in reversed(result.plan_state.history) if h.kind == "lunch").reason == "question"


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_reply_four_rows_chronological_and_lunch_experience(lang):
    import re

    st, ctx, res, row = lunch_context()
    from app.usecases.planning.write import render
    from app.usecases.planning.write.answer_text import plan_answer_text

    p = plan(st, NOW, fair(DAY), lang=lang)
    rows = render.build_slots(res, ctx, lang)
    activity = next(s for s in rows if s.activity_id)
    lunch = next(s for s in rows if s.lunch)
    spot = next(iter(D.lunch_spots.values()))
    lunch.kind = "lunch"
    lunch.title = spot.name[lang]
    lunch.start = "12:00"
    lunch.lunch.packed = False
    lunch.lunch.spot_id = spot.id
    lunch.lunch.experience = spot.experience[lang]
    p.slots = [
        activity.model_copy(update={"start": "9:00"}),
        activity.model_copy(update={"start": "10:30"}),
        lunch,
        activity.model_copy(update={"slot": "afternoon", "start": "14:00"}),
    ]
    p.change_note = "Updated lunch." if lang == "en" else "お昼を変えました。"
    text = plan_answer_text(p, lang=lang)
    assert text.startswith(p.change_note)
    assert (
        text.index("9:00")
        < text.index("10:30")
        < text.index(spot.name[lang])
        < text.index("午後2:00" if lang == "ja" else "14:00")
    )
    assert spot.experience[lang].rstrip("。.") in text
    if lang == "en":
        assert not re.search(r"[ぁ-ゖァ-ヺ一-龯]", text)


def test_latest_lunch_request_replaces_previous_override():
    from app.schemas.plan import PlanAction
    from app.usecases.planning.apply.preferences import apply_action

    st = state(DAY)

    def change(key, value):
        nonlocal st
        st = apply_action(
            st,
            PlanAction(kind="set_condition", key=key, value=value),
            today=DAY,
            data=D,
            current_area=None,
            current_slots={},
        ).state

    change("lunch_spot", next(iter(D.lunch_spots)))
    change("lunch_near", "ACT-0216")
    assert st.day.lunch_spot is None and st.day.lunch_near
    change("lunch_position", "afternoon")
    assert st.day.lunch_near is None and st.day.lunch_spot is None


def test_english_summary_is_bounded_json_without_japanese():
    import json
    import re

    from app.usecases.planning.write.plan_summary import plan_block_text, summarize_payload

    st = state(DAY, effort="normal", has_car=True)
    st.day.pace = "full"
    p = plan(st, NOW, fair(DAY), lang="en")
    summary = summarize_payload(p, limit=600, lang="en")
    assert len(summary) <= 600
    assert len(json.loads(summary)["rows"]) == len(p.slots)
    assert not re.search(r"[ぁ-ゖァ-ヺ一-龯]", summary + plan_block_text(p, p.plan_state, D, lang="en"))


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("period", ["morning", "afternoon", "total"])
@pytest.mark.asyncio
async def test_count_failure_reports_outcome_and_resets_target(lang, period):
    from app.schemas.plan import PlanAction
    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day

    st = state(DAY, has_car=True)
    shown = plan(st, NOW, fair(DAY), lang=lang)
    # Four stops in a single period cannot fit this catalogue/day.
    key = "count_" + period
    direct = plan(shown.plan_state, NOW, fair(DAY), PlanAction(kind="set_condition", key=key, value=4), lang=lang)
    count = sum(bool(s.activity_id) and (period == "total" or s.slot == period) for s in direct.slots)
    if count < 4:
        assert ("見つかりませんでした" if lang == "ja" else "nothing else fits") in direct.change_note
        for p, target in direct.plan_state.day.counts.items():
            assert target <= sum(s.slot == p and bool(s.activity_id) for s in direct.slots)
    # Chat uses the displayed snapshot rather than a reassembled baseline.
    st.day.counts = {"morning": 2, "afternoon": 1}
    shown = plan(st, NOW, fair(DAY), lang=lang)
    text = (
        {"morning": "午前にもう1つ入れたい", "afternoon": "午後にもう1つ追加して", "total": "もう1つ入れたい"}[period]
        if lang == "ja"
        else {
            "morning": "add one more in the morning",
            "afternoon": "one more in the afternoon",
            "total": "add another stop",
        }[period]
    )
    result = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(
            plan_state=shown.plan_state, plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY), lang=lang
        ),
    )
    assert "。、" not in (result.change_note or "")
    assert "、。" not in (result.change_note or "")
    assert ("体験数を" if lang == "ja" else "activity count to") not in (result.change_note or "")


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("mode", ["add", "remove", "missing", "same", "lunch"])
@pytest.mark.parametrize("scope", ["morning", "afternoon", "total"])
def test_result_notes_titles_and_lunch(lang, mode, scope):
    from app.usecases.planning.write.change_notes import outcome_notes

    before = plan(state(DAY, has_car=True), NOW, fair(DAY), lang=lang)
    after = before.model_copy(deep=True)
    activities = [s for s in before.slots if s.activity_id]
    activity = activities[0]
    activity.slot = "afternoon" if scope == "afternoon" else "morning"
    next(s for s in after.slots if s.activity_id == activity.activity_id).slot = activity.slot
    period = scope
    if mode in ("add", "remove"):
        if mode == "add":
            before.slots = [s for s in before.slots if s.activity_id != activity.activity_id]
        else:
            after.slots = [s for s in after.slots if s.activity_id != activity.activity_id]
        targets = {p: sum(s.slot == p and bool(s.activity_id) for s in after.slots) for p in ("morning", "afternoon")}
        note = outcome_notes(before, after, [("count_" + period, "+1" if mode == "add" else "-1")], targets, D, lang)
        assert activity.title in note
        verb = (
            ("足しました" if mode == "add" else "ゆとり")
            if lang == "ja"
            else ("added" if mode == "add" else "breathing room")
        )
        assert verb in note
    else:
        spot = next(iter(D.lunch_spots.values()))
        after.plan_state.day.lunch_near = spot.site_id
        row = next(s for s in after.slots if s.lunch)
        row.lunch.spot_id = spot.id
        row.lunch.packed = False
        if mode == "missing":
            row.lunch.spot_id = None
        elif mode == "same":
            next(s for s in before.slots if s.lunch).lunch.spot_id = spot.id
        else:
            next(s for s in before.slots if s.lunch).lunch.spot_id = None
        note = outcome_notes(before, after, [("lunch_near", spot.site_id)], {}, D, lang)
        assert (
            ("見つかりませんでした" if lang == "ja" else "could not find") in note
            if mode == "missing"
            else spot.name[lang] in note
        )
        if mode == "same":
            assert ("すでに" if lang == "ja" else "already") in note


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_lunch_evidence_does_not_reaim_plan(lang):
    from app.usecases.planning.core.turn_args import AreaArg, InterestChange, ValueArg

    text = "お昼は九十九島の近くで" if lang == "ja" else "lunch near Kujukushima"
    args = PlanDayArgs(
        area_hint=AreaArg(value="kisakata_nakajimadai", evidence=text),
        interest_changes=[InterestChange(tag="drive_cycle", direction="like", strength="strong", evidence=text)],
        values=[ValueArg(value="move", direction="like", evidence=text)],
    )
    st = state(DAY)
    result = apply_args(args, st, text, DAY, D, shown_status="ok", lang=lang)
    assert result.state.excluded_areas == st.excluded_areas
    assert result.state.interests == st.interests
    assert result.state.values == st.values


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("mask", range(16))
def test_all_note_join_combinations(lang, mask):
    from app.usecases.planning.write.change_notes import join_diff, join_notes

    parts = (
        ["お昼を変えました。", "象潟で組みました", "温泉を多めにしました。", "（プランは変わりませんでした）"]
        if lang == "ja"
        else ["Lunch updated.", "Area updated.", "Interests updated.", "(Plan unchanged.)"]
    )
    chosen = [p if mask & (1 << i) else "" for i, p in enumerate(parts)]
    note = join_diff(join_notes([join_notes(chosen[:3], lang)], lang), chosen[3], lang) or ""
    assert "。、" not in note and "、。" not in note and ".." not in note


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.asyncio
async def test_lunch_note_in_conversation_describes_selected_place(lang):
    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day

    shown = plan(state(DAY, has_car=True), NOW, fair(DAY), lang=lang)
    text = "お昼は九十九島の近くで" if lang == "ja" else "lunch near Kujukushima"
    result = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(
            plan_state=shown.plan_state, plan_payload=shown, user_text=text, now=NOW, weather=fair(DAY), lang=lang
        ),
    )
    lunch = next((s.lunch for s in result.slots if s.lunch and s.lunch.spot_id and not s.lunch.packed), None)
    assert result.change_note
    if lang == "en":
        assert "Kujukushima" in result.change_note
    assert ("指定しました" if lang == "ja" else "Updated the location") not in result.change_note
    assert ("変わりませんでした" if lang == "ja" else "unchanged") not in result.change_note
    if lunch:
        assert D.lunch_spots[lunch.spot_id].name[lang] in result.change_note
    else:
        assert ("見つかりませんでした" if lang == "ja" else "could not find") in result.change_note


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("separator", ["。", "、", " and "])
def test_lunch_phrase_preserves_separate_interest_request(lang, separator):
    text = (
        ("お昼は九十九島の近くで" + separator + "温泉が好き")
        if lang == "ja"
        else (
            "Lunch near Kujukushima"
            + (". " if separator == "。" else ", " if separator == "、" else separator)
            + "I prefer onsen"
        )
    )
    result = apply_args(PlanDayArgs(), state(DAY), text, DAY, D, shown_status="ok", lang=lang)
    assert result.state.interests["onsen"].mean > 0
    assert result.state.excluded_areas == []


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.asyncio
async def test_live_rain_morning_unavailable_is_one_honest_sentence(lang):
    from app.schemas.plan import PlanAction
    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.planning.run.run_plan_day import run_plan_day
    from tests.support.planning_fakes import rain

    day = date(2026, 10, 27)
    st = state(day, has_car=True)
    st.excluded_areas = [area for area in D.areas if area != "kisakata_nakajimadai"]
    st.day.counts = {"morning": 2, "afternoon": 1}
    shown = plan(st, NOW, rain(day), lang=lang)
    assert sum(s.slot == "morning" and bool(s.activity_id) for s in shown.slots) == 2
    direct = plan(
        shown.plan_state, NOW, rain(day), PlanAction(kind="set_condition", key="count_morning", value="+1"), lang=lang
    )
    text = "午前にもう1つ入れたい" if lang == "ja" else "add one more in the morning"
    chat = await run_plan_day(
        PlanDayArgs(),
        PlanTurn(
            plan_state=shown.plan_state, plan_payload=shown, user_text=text, now=NOW, weather=rain(day), lang=lang
        ),
    )
    expected = (
        "午前にもう1つ入れようとしましたが、この日の時間と条件に合う体験が見つかりませんでした"
        if lang == "ja"
        else "I tried to add one more stop in the morning, but nothing else fits the time and conditions that day"
    )
    # 会話の「もう1つ」は直しの経路（edits.run_edit）。雨の日は雨を理由に1文で言い、行き止まりの
    # 「見つかりませんでした」ではなく、組めると確かめた案があればボタンで出す（チップの /plan は今までの1行）
    chat_expected = (
        "雨の日は屋根のある体験に絞っているので、もう1つは入りません。"
        if lang == "ja"
        else "Another experience does not fit: on a rainy day the plan keeps to sheltered experiences."
    )
    assert direct.change_note == expected
    assert chat.change_note.startswith(chat_expected)
    for result in (direct, chat):
        assert result.plan_state.day.counts["morning"] == 2
        later = plan(
            result.plan_state,
            NOW,
            rain(day),
            PlanAction(kind="set_condition", key="lunch_position", value="morning"),
            lang=lang,
        )
        assert later.plan_state.day.counts["morning"] == 2


def test_count_request_ignores_llm_interest_without_interest_words():
    """ "Add one more stop in the morning" で LLM が wetland を付け「More wetlands…」が出た"""
    from datetime import date

    from app.catalog.activity_store import get_planning_data
    from app.schemas.plan import PlanState
    from app.usecases.planning.apply.apply_args import apply_args
    from app.usecases.planning.core.turn_args import InterestChange, PlanDayArgs

    st = PlanState()
    st.conditions.visit_date.value = date(2027, 5, 15)
    args = PlanDayArgs(
        interest_changes=[InterestChange(tag="wetland_forest", direction="like", strength="strong", evidence="morning")]
    )
    out = apply_args(
        args,
        st,
        "Add one more stop in the morning",
        date(2027, 5, 14),
        get_planning_data(),
        lang="en",
        current_slots={"morning": "ACT-0106"},
    )
    assert "wetland_forest" not in out.state.interests
    assert any(d.startswith("interest:") for d in out.dropped)


@pytest.mark.parametrize(
    "text,position",
    [
        ("お昼は午前の体験の近くで", "morning"),
        ("お昼は午後の体験の近くで", "afternoon"),
        ("お昼は行程の途中で", "between"),
        ("lunch near the morning stop", "morning"),
        ("lunch near the afternoon stop", "afternoon"),
        ("lunch on the way", "between"),
        ("お昼は中間で", "between"),
    ],
)
def test_lunch_phrases(text, position):
    from app.usecases.planning.read.day_shape import day_shape_actions

    assert day_shape_actions(text) == [("lunch_position", position)]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_lunch_details_and_option_labels(lang):
    from app.usecases.i18n import t
    from app.usecases.planning.write import render

    st, ctx, res, row = lunch_context()
    lunch = next(s.lunch for s in render.build_slots(res, ctx, lang) if s.lunch)
    assert lunch.links
    assert lunch.links[0].url in [s["url"] for s in row.spot.sources]
    from urllib.parse import urlsplit

    assert lunch.links[0].label == (
        "公式サイト" if lang == "ja" else f"{urlsplit(lunch.links[0].url).hostname} (Japanese page)"
    )
    assert lunch.kind_label == t("lunch.kind." + row.spot.kind, lang)
    assert [o.label for o in lunch.options] == [t("lunch.option." + p, lang) for p in row.lunch_options]
    assert t("lunch.position.between", lang) == ("行程の途中" if lang == "ja" else "on the way")
    assert t("lunch.position.morning", lang) == ("午前の体験の近く" if lang == "ja" else "near the morning stop")
    assert t("lunch.position.afternoon", lang) == ("午後の体験の近く" if lang == "ja" else "near the afternoon stop")
    assert render._lunch_closed(None, ctx.day, lang) is None
    assert render._lunch_closed({"weekdays": [2]}, ctx.day, lang)
    assert render._lunch_closed({"closed_ranges": [{"start": "01-01", "end": "01-01"}]}, ctx.day, lang)
