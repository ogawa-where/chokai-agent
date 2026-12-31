"""返答の形を純粋な計画で再現する。"""

import re
from datetime import date
from time import perf_counter

import pytest

from app.schemas.plan import Origin
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn
from app.usecases.planning.read.edit_request import PlanEditOp
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import plan_context_block, run_edit, run_plan_edit
from tests.planning.edit.test_planning_edit_engine import NOW, D
from tests.support.planning_fakes import rain, state


@pytest.fixture
def researcher():
    day = date(2026, 10, 31)
    st = state(day, start_time=540)
    st.weather_mode = "fair"
    st.pinned = {"morning": "ACT-0802"}
    st.day.include = dict.fromkeys(("ACT-0802", "ACT-0703", "ACT-1002"), "any")
    st.day.edit_area = D.site_of(D.activities["ACT-0802"]).area
    st.day.lunch_spot = "LUNCH-0002"
    st.day.pace = "full"
    st.origin = Origin(kind="here", label="現在地", lat=39.386, lon=140.049)
    wx = rain(day, now=NOW)
    for forecasts in wx.forecasts.values():
        for forecast in forecasts:
            forecast.pop = 60
    shown = plan(st, NOW, wx, data=D)
    assert shown.status == "ok"
    shown.plan_state.day.include = {"ACT-0802": "any"}
    return shown, wx


def edit(shown, wx, ops, text="", lang="ja", previous=""):
    return run_plan_edit(
        ops, PlanTurn(plan_payload=shown, now=NOW, weather=wx, lang=lang, user_text=text, prev_assistant=previous)
    )


def reduced(researcher):
    shown, wx = researcher
    return edit(shown, wx, [PlanEditOp(op="fewer")]), wx


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_lunch_already_at_farm_has_data_reason_and_verified_options(researcher, lang):
    shown, wx = reduced(researcher)
    p = edit(
        shown,
        wx,
        [PlanEditOp(op="set_lunch")],
        "昼食の場所も考えて" if lang == "ja" else "Please think about lunch too.",
        lang,
    )
    assert D.lunch_spots["LUNCH-0002"].name[lang] in p.change_note
    assert D.lunch_spots["LUNCH-0002"].experience[lang].rstrip("。.") in p.change_note
    assert p.question and len(p.question.options) <= 2
    for option in p.question.options:
        spec = EditSpec.loads(option.action.value)
        replay = run_edit(spec, p.plan_state, p, NOW, wx, D, lang).payload
        assert spec.target == "packed" or any(s.lunch and s.lunch.spot_id == spec.target for s in replay.slots)
    assert (
        "お弁当" in p.change_note
        or "packed lunch" in p.change_note
        or any(EditSpec.loads(o.action.value).target != "packed" for o in p.question.options)
    )
    if all(EditSpec.loads(o.action.value).target == "packed" for o in p.question.options):
        assert (
            "ほかに見つかりませんでした" if lang == "ja" else "No other reachable experience lunch spot"
        ) in p.change_note


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_later_departure_names_consequence_and_return(researcher, lang):
    shown, wx = reduced(researcher)
    p = edit(shown, wx, [PlanEditOp(op="set_start", time="11:00")], "もっと遅くに出発したい。11時とか", lang)
    assert p.plan_state.conditions.start_time.value == 660
    assert p.return_leg.time in p.change_note
    assert (
        ("行程は同じ" in p.change_note or "行き先は同じ" in p.change_note)
        if lang == "ja"
        else ("stays the same" in p.change_note or "stops stay" in p.change_note)
    )
    assert not re.search(r"\.[A-Z]", p.change_note)
    if lang == "en" and len(activities(shown)) == 2:
        assert "The stops stay the same" in p.change_note or "The itinerary stays the same" in p.change_note


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_extend_more_two_then_repeat_twice(researcher, lang):
    shown, wx = reduced(researcher)
    shown = edit(shown, wx, [PlanEditOp(op="set_start", time="11:00")], lang=lang)
    ops = [PlanEditOp(op="extend_evening"), PlanEditOp(op="more", count=2)]
    text = "帰る遅くなって良いので、もっといっぱい行きたいです。"
    first = edit(shown, wx, ops, text, lang)
    print(lang, first.change_note)
    assert first.edit_result["status"] == "partial"
    assert len(set(activities(first)) - set(activities(shown))) == 1
    assert first.return_leg.time in first.change_note
    assert (
        "1か所" in first.change_note
        if lang == "ja"
        else re.search(r"(?:1|One) (?:additional |more )?stop", first.change_note)
    )
    assert "ご希望のすべて" not in first.change_note
    assert first.question and any("Restore" in o.label or "戻す" in o.label for o in first.question.options)
    for option in first.question.options:
        spec = EditSpec.loads(option.action.value)
        replay = run_edit(spec, first.plan_state, first, NOW, wx, D, lang).payload
        assert set(activities(first)) < set(activities(replay))
    assert "道の駅象潟「ねむの丘」展望温泉" not in first.change_note
    assert sum(n.rule_id == "PLAN-EVENING" for n in first.day_checks) == 1
    second = edit(first, wx, ops, text, lang, first.change_note)
    third = edit(second, wx, ops, text, lang, second.change_note)
    print(second.change_note, third.change_note)
    assert second.change_note != third.change_note
    assert not any("Remove" in o.label or "外す" in o.label for o in third.question.options)
    assert not re.search(r"\.[A-Z]", second.change_note)
    assert "下の候補" not in second.change_note
    assert "16:42）では" not in second.change_note
    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.core.plan_view import clock

    effective = PlanContext.build(D, third.plan_state, NOW, wx)
    assert clock(effective.end) in third.change_note
    for p in (first, second, third):
        assert len([s for s in re.split(r"。|\.\s|\.$", p.change_note) if s.strip()]) <= 3
        if lang == "en":
            assert not re.search(r"[ぁ-んァ-ヶ一-龥]", p.change_note)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_context_rain_probability_no_fair_label_or_empty_candidates(researcher, lang):
    shown, wx = reduced(researcher)
    block = plan_context_block(shown, shown.plan_state, D, now=NOW, weather=wx, lang=lang)
    assert "晴れの日版" not in block and "fair /" not in block
    assert not re.search(r"(足せる候補：|Candidates: )\s*(?:\n|$)", block)
    assert "60%" in block


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_explicit_old_end_does_not_block_extension_trial(lang):
    from tests.planning.edit.test_edit_ops import turn
    from tests.planning.edit.test_planning_edit_engine import run, setup

    st = setup()
    st.conditions.end_time.value = 1000
    shown = run(st)
    offered = run_plan_edit([PlanEditOp(op="more")], turn(shown, lang=lang))
    assert offered.question and any(
        EditSpec.loads(o.action.value).op == "extend" for o in offered.question.options if o.action.kind == "edit"
    )
    assert "延ば" in offered.change_note if lang == "ja" else "Extending" in offered.change_note
    applied = run_plan_edit([PlanEditOp(op="extend_evening"), PlanEditOp(op="more", count=2)], turn(shown, lang=lang))
    assert len(activities(applied)) > len(activities(shown))
    assert applied.plan_state.day.evening_until > 1000


def test_context_restorable_evening_stop(researcher):
    shown, wx = reduced(researcher)
    shown = edit(shown, wx, [PlanEditOp(op="set_start", time="11:00")])
    extended = edit(shown, wx, [PlanEditOp(op="extend_evening"), PlanEditOp(op="more", count=2)])
    started = perf_counter()
    block = plan_context_block(extended, extended.plan_state, D, now=NOW, weather=wx)
    elapsed = (perf_counter() - started) * 1000
    print(f"復帰候補の文脈: {elapsed:.2f} ms, {len(block)} chars")
    assert elapsed < 150 and len(block) <= 700
    assert "眺海の湯" in block and "（外した）" in block
    restored = edit(extended, wx, [PlanEditOp(op="more", count=2), PlanEditOp(op="extend_evening")])
    assert "ACT-1002" in activities(restored)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_final_chat_pipeline_guards_offered_and_unchanged(monkeypatch, researcher, lang):
    from app.usecases.chat_turn import plan_narration
    from app.usecases.planning.run.edit_texts import distinct_edit_reply

    monkeypatch.setattr(plan_narration, "get_planning_data", lambda settings: D)
    shown, wx = researcher
    p = edit(shown, wx, [PlanEditOp(op="set_lunch")], lang=lang)
    t = PlanTurn(plan_payload=shown, now=NOW, weather=wx, lang=lang, prev_assistant=p.change_note)
    answer = plan_narration.chat_plan_text(p, t, None)
    assert answer != p.change_note
    assert answer != (
        "Still, " + p.change_note[:1].lower() + p.change_note[1:] if lang == "en" else "やはり、" + p.change_note
    )
    assert distinct_edit_reply("Ａ！", "A", lang) != "Ａ！"


def test_replace_with_indoors_is_a_facility_attribute(researcher):
    shown, wx = reduced(researcher)
    target = "ACT-0703"
    p = edit(
        shown,
        wx,
        [PlanEditOp(op="replace", target=target, kind="indoors")],
        "Swap the horse riding for something indoors.",
        "en",
    )
    assert target not in activities(p)
    added = set(activities(p)) - set(activities(shown))
    assert added and all(D.activities[a].indoor_outdoor == "indoor" for a in added)


def test_add_existing_stop_preserves_already_explanation(researcher):
    shown, wx = reduced(researcher)
    p = edit(shown, wx, [PlanEditOp(op="add", target="ACT-0802")], lang="en")
    assert "already in your plan" in p.change_note
    assert not p.edit_result["changed"]


@pytest.mark.parametrize("wet", [False, True])
def test_english_second_stop_case_setup_is_reachable(wet):
    from app.schemas.plan import PlanAction
    from app.usecases.planning.apply.preferences import apply_action
    from tests.support.planning_fakes import fair

    st = state(date(2027, 10, 28), start_time=540, end_time=990)
    origin = next(o for o in D.origins if o.id == "ORG-0011")
    st.origin = Origin(kind="station", ref=origin.id, label=origin.label, lat=origin.lat, lon=origin.lon)
    for action in [
        PlanAction(kind="set_condition", key="count_total", value=2),
        PlanAction(kind="pin", activity_id="ACT-0809", slot="morning"),
        PlanAction(kind="pin", activity_id="ACT-0214", slot="afternoon"),
    ]:
        st = apply_action(st, action, today=NOW.date(), data=D, current_area=None, current_slots={}, lang="en").state
    p = plan(st, NOW, (rain if wet else fair)(st.conditions.visit_date.value, now=NOW), data=D, lang="en")
    assert p.status == "ok"
    assert set(activities(p)) == {"ACT-0809", "ACT-0214"}
    assert activities(p)["ACT-0214"].slot == "afternoon"
