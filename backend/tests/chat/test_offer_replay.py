"""表示本文の保持と、提案から受け入れまでの往復（ja/en）。"""

from copy import deepcopy

import pytest

from app.schemas.plan import Dismissed
from app.usecases.answers.answer_display import clean_user_wording, preserve_answer_body
from app.usecases.planning.core.plan_view import activities, minutes
from app.usecases.planning.read.edit_request import from_spec
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.shown_plan_replies import (
    acceptance_edit_spec,
    contextual_reply,
    proposal_reply,
    sunset_reply,
)
from tests.planning.edit.test_edit_ops import turn
from tests.planning.edit.test_planning_edit_engine import run, setup


def accept(offered, lang, spec=None):
    text = "それで" if lang == "ja" else "yes"
    spec = spec or acceptance_edit_spec(offered, text)
    assert spec is not None
    t = turn(shown=offered, text=text, lang=lang)
    result = run_plan_edit([from_spec(spec)], t, user_text=text)
    # UI のボタンは plan_action.apply_plan_action から run_edit を使う。
    from app.usecases.planning.run.plan_edit import run_edit
    from tests.planning.edit.test_planning_edit_engine import D

    clicked = run_edit(spec, offered.plan_state, offered, t.now, t.weather, D, lang).payload
    assert clicked.status == result.status
    assert clicked.slots == result.slots
    assert clicked.return_leg == result.return_leg
    return result


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_sunset_offer_replays_the_advertised_time_and_experience(lang):
    p = sunset_reply(
        turn(text="夕日見れるとこ入れられる？" if lang == "ja" else "Can you add a sunset spot?", lang=lang)
    )
    spec = acceptance_edit_spec(p, "それで" if lang == "ja" else "yes")
    assert spec and spec.target and spec.until and spec.when == "evening"
    result = accept(p, lang)
    row = activities(result)[spec.target]
    assert f"{row.start}〜{row.end}" in p.change_note if lang == "ja" else f"{row.start}–{row.end}" in p.change_note
    assert set(activities(p)) <= set(activities(result))
    assert minutes(result.return_leg.time) <= spec.until
    assert result.plan_state.conditions.end_time.value == spec.until


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_rain_alternative_replays_without_restoring_dismissed(lang):
    shown = run(setup(540), lang)
    shown.mode = "rain"
    shown.plan_state.weather_mode = "rain"
    shown.plan_state.dismissed.append(Dismissed(id="ACT-0214"))
    # A dismissed place outside the displayed plan must never become the alternative.
    shown.plan_state.dismissed.append(Dismissed(id="ACT-0601"))
    t = turn(
        shown=shown,
        text="代わりになにがいい？" if lang == "ja" else "What would be good instead?",
        lang=lang,
        previous=shown.slots[0].title,
    )
    p = proposal_reply(t)
    assert p and p.mode == "rain"
    if p.question:
        spec = acceptance_edit_spec(p, "yes")
        assert spec.target != "ACT-0601" and spec.with_id != "ACT-0601"
        result = accept(p, lang)
        assert result.mode == "rain"
        assert spec.with_id in activities(result) if spec.op == "replace" else spec.target in activities(result)
        assert "ACT-0601" not in activities(result)
    assert "戻す" not in p.change_note and "Restore" not in p.change_note


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ja", "お昼は子どもが食べられるとこがいい"),
        ("ja", "ごはんやすいとこ"),
        ("en", "ok and lunch somewhere kids like"),
        ("en", "cheap lunch please"),
    ],
)
def test_lunch_options_are_reachable_and_replay(lang, text):
    t = turn(text=text, lang=lang)
    p = contextual_reply(t)
    assert p.question and p.question.free_text
    assert "observation tower" not in p.change_note and "展望塔" not in p.change_note
    for option in p.question.options:
        if option.action.kind != "edit":
            continue
        from app.usecases.planning.core.turn_args import EditSpec

        spec = EditSpec.loads(option.action.value)
        result = accept(p, lang, spec)
        assert result.status == "ok"
        assert set(activities(t.plan_payload)) <= set(activities(result))
        if spec.target != "packed":
            assert any(s.lunch and s.lunch.spot_id == spec.target for s in result.slots)


@pytest.mark.parametrize(
    "lang,text", [("ja", "雨でも子どもが飽きないとこにしたい"), ("en", "somewhere kids can play even in the rain")]
)
def test_rain_child_wish_is_handled_without_llm_preference_ack(lang, text):
    t = turn(text=text, lang=lang)
    p = contextual_reply(t)
    assert p and "好みとして" not in p.change_note
    if p.question:
        result = accept(p, lang)
        assert result.mode == "rain" and set(activities(result)) != set(activities(t.plan_payload))
    else:
        assert p.slots == t.plan_payload.slots
        assert "条件" in p.change_note if lang == "ja" else "none fit" in p.change_note


@pytest.mark.parametrize(
    "lang,text", [("ja", "もっと早く終わりたい"), ("en", "ok back to the plan, can we finish earlier")]
)
def test_earlier_uses_a_verified_shorter_stay_or_drop(lang, text):
    t = turn(text=text, lang=lang)
    p = contextual_reply(t)
    assert p
    result = accept(p, lang) if p.question else p
    assert minutes(result.return_leg.time) < minutes(t.plan_payload.return_leg.time)
    assert "No shorter itinerary" not in p.change_note


@pytest.mark.parametrize(
    "original,tail",
    [
        ("元滝にはトイレの記載があります。丸池様は確認できません。現地でご確認ください。", "現地でご確認ください。"),
        ("授乳室は資料では確認できませんでした。施設の窓口でご確認ください。", "施設の窓口でご確認ください。"),
        ("The materials list a toilet at Mototaki. Please check locally.", "Please check locally."),
        ("Nursing rooms are not confirmed in the materials. Please check locally.", "Please check locally."),
    ],
)
def test_display_keeps_body_when_only_caution_survives(original, tail):
    assert preserve_answer_body(original, tail) == original
    assert preserve_answer_body(original, original) == original


@pytest.mark.parametrize(
    "text",
    [
        "両方ともトイレの記載があります。授乳室は確認できませんでした。",
        "Both stops have toilets. Nursing rooms are not confirmed.",
    ],
)
def test_universal_claim_cleanup_does_not_leave_one_sentence(text):
    assert clean_user_wording(text) == text


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_single_fixed_duration_stop_can_offer_an_earlier_return(lang):
    st = setup(540)
    st.day.keep_only = ["ACT-1002"]
    st.day.include = {"ACT-1002": "any"}
    st.weather_mode = "rain"
    st.day.lunch_skip = True
    shown = run(st, lang)
    p = contextual_reply(
        turn(
            shown=shown,
            lang=lang,
            text="早く終わりたい" if lang == "ja" else "ok back to the plan, can we finish earlier",
        )
    )
    assert p.question and p.question.free_text
    result = accept(p, lang)
    assert result.mode == "rain"
    assert minutes(result.return_leg.time) < minutes(shown.return_leg.time)
    assert result.return_leg.time in p.change_note
