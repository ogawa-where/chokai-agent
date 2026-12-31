"""「雨の日にしたい」の組み直し: 行程が変わらないときは「組みました」と言わない。"""

import pytest

from app.usecases.chat_turn import stream_chat_turn
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import rebuild_for_direction
from tests.support.plan_edit_support import DAY, NOW, fair, plan, state
from tests.support.planning_fakes import D

CHOSEN = {
    "ACT-0214": "morning",
    "ACT-1001": "afternoon",
    "ACT-0905": "morning",
}  # 利用者が選んだ体験（丸池様は雨でも可）


def _shown(include, lang="ja"):
    st = state(DAY, party_size=2, start_time=540, has_car=True)
    st.day.include = include
    w = fair(DAY, now=NOW)
    return plan(st, NOW, w, lang=lang), w


def _ids(p):
    return [s.activity_id for s in p.slots]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_unchanged_rain_rebuild_says_so(lang):
    shown, w = _shown(CHOSEN, lang)
    result = rebuild_for_direction(shown, "rain", NOW, w, D, lang)
    assert _ids(result) == _ids(shown) and result.plan_state.weather_mode == "rain"
    note = result.change_note
    if lang == "ja":
        assert "組みました" not in note and "変えていません" in note and "丸池様" in note
    else:
        assert "made a plan" not in note and "no change for rain" in note.lower()


def test_changed_rain_rebuild_keeps_the_made_note_and_adds_what_changed():
    shown, w = _shown({})
    result = rebuild_for_direction(shown, "rain", NOW, w, D, "ja")
    assert (
        _ids(result) != _ids(shown)
        and result.change_note.startswith("雨でも楽しめる案を組みました。")
        and result.proposal_note == "雨でも楽しめる案を組みました"
    )


@pytest.mark.asyncio
async def test_rain_wish_reply_matches_the_plan():
    shown, w = _shown(CHOSEN)
    turn = PlanTurn(plan_payload=shown, user_text="雨の日にしたい", lang="ja", now=NOW, weather=w)
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": "雨の日にしたい"}], llm=None, plan_turn=turn, plan_payload=shown
        )
    ]
    text = "".join(e["data"].get("text", "") for e in events if e["event"] == "token")
    plans = [e["data"] for e in events if e["event"] == "plan"]
    assert [s["activity_id"] for s in plans[0]["slots"]] == _ids(shown)
    assert "組みました" not in text and "変えていません" in text
