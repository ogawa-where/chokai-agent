"""Regressions found in live QA."""

import asyncio
from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.plan import Origin, PlanAction, PlanPayload, PlanState
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.run_plan_day import answer_pending_intake
from app.usecases.planning.write.condition_text import condition_reply_text, natural_condition_note
from app.usecases.planning.write.why_plan import why_plan_answer
from tests.planning.engine.test_why_plan import shown

D = get_planning_data()


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("effort", ["easy", "hard"])
def test_unchanged_effort(lang, effort):
    previous = shown(lang == "en")
    updated = previous.model_copy(deep=True)
    updated.plan_state.conditions.effort.value = effort
    reply = natural_condition_note(updated, previous, {"effort": effort}, D, lang)
    assert ("組み直しました" if lang == "ja" else "rebuilt") not in reply
    assert ("そのまま" if lang == "ja" else "kept") in reply
    if effort == "easy":
        assert reply == condition_reply_text(updated, previous, lang, keys=["effort"])
        assert reply.count("。" if lang == "ja" else ".") == 2
        assert ("体力を「らく」にしました。" if lang == "ja" else "I set the activity level to Easy.") in reply
    updated.slots[0].start = "10:00"
    changed = natural_condition_note(updated, previous, {"effort": effort}, D, lang)
    assert ("組み直しました" if lang == "ja" else "rebuilt") in changed


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_natural_why_date_and_origin(lang):
    p = shown(lang == "en")
    p.date = date(2026, 11, 9)
    p.plan_state.origin = Origin(kind="station", ref="ORG-0006", label="道の駅おおうち", lat=39.44, lon=140.09)
    reply = why_plan_answer("why this plan", p, lang).splitlines()[0]
    assert "2026-11-09" not in reply and "出発地：" not in reply
    assert ("11月9日（月）" if lang == "ja" else "on Mon, Nov 9") in reply
    assert ("道の駅おおうちから" if lang == "ja" else "from 道の駅おおうち") in reply
    if lang == "en":
        p.plan_state.conditions.party_size.value = 1
        assert "1 person," in why_plan_answer("why this plan", p, lang)


@pytest.mark.parametrize("month", [7, 11])
@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("path", ["outside", "unknown", "unavailable"])
def test_undated_origin_uses_today(month, lang, path):
    now = datetime(2026, month, 8, 9, tzinfo=JST)
    st = PlanState()
    if path == "outside":
        turn = PlanTurn(
            plan_payload=PlanPayload(status="need_question", plan_state=st),
            user_text="秋田駅から出発",
            now=now,
            lang=lang,
        )
        result = asyncio.run(answer_pending_intake(turn, Settings(question_writer=False)))
    else:
        result = plan(
            st,
            now,
            None,
            data=D,
            lang=lang,
            action=PlanAction(kind="chip", chip_id="origin:here" if path == "unavailable" else "origin:unknown-place"),
        )
    assert result.question.key == "origin"
    ids = [o.action.chip_id for o in result.question.options]
    assert ("origin:ORG-0013" in ids) == (month == 7)
    assert st.conditions.visit_date.value is None
    assert result.plan_state.conditions.visit_date.value is None


def test_japanese_afternoon_uses_twelve_hour_clock():
    from app.usecases.planning.write.answer_text import slot_sentences

    p = shown()
    assert "午後1:00は「旧青山本邸の見学」。" in slot_sentences(p)
    p.slots[1].start = "12:05"
    assert "午後12:05は「旧青山本邸の見学」。" in slot_sentences(p)


def test_why_without_optional_schedule_has_no_dangling_comma():
    p = shown()
    p.plan_state.conditions.start_time.value = None
    p.plan_state.conditions.end_time.value = None
    reply = why_plan_answer("なんでこのプラン？", p).splitlines()[0]
    assert "、の一日" not in reply
    assert "3人・車での一日" in reply
