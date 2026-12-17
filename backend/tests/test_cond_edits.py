"""条件の変更（人数の言い直し・出発時刻・日付・雨・過ぎた日）の実 LLM 通し確認で見つかった不具合（2026-12-17）。"""
from __future__ import annotations

from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanPayload
from app.usecases.i18n import t as tr
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from app.usecases.planning.read.party_roster import restated_party
from tests.chat_fakes import ScriptedChatModel, collect, only
from tests.planning_fakes import NOW, fair, rain, state, unknown

DAY = date(2026, 10, 18)


def _shown(st, weather=None) -> PlanPayload:
    return plan(st, NOW, weather or fair(DAY), data=get_planning_data())


async def converse(st, text, args, weather=None, store=None):
    """表示中のプランに、台本の plan_day の引数で1ターン話しかける。（本文, 最後のプラン）"""
    t = PlanTurn(now=NOW, weather=weather or fair(DAY))
    llm = ScriptedChatModel(script=[{"tool_calls": [{"name": "plan_day", "id": "c", "args": args}]}])
    events = await collect(messages=[{"role": "user", "content": text}], llm=llm, store=store,
                           plan_state=st, plan_payload=_shown(st, weather), plan_turn=t)
    body = "".join(e["text"] for e in only(events, "token"))
    for r in only(events, "answer_replace"):
        body = r["text"]
    plans = only(events, "plan")
    return body, (plans[-1] if plans else None)


@pytest.mark.asyncio
async def test_restated_party_that_cannot_be_decided_is_asked_again(store):
    """「大人2人子ども2人、いや大人3人」: 子どもが残るのか決められない。人数も学年も変えず、人数を聞き直す。"""
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    body, p = await converse(st, "大人2人子ども2人、いや大人3人", {
        "party_size": {"value": 3, "evidence": "大人3人"}, "youngest": {"value": "elementary_low", "evidence": "子ども"}}, store=store)
    assert body == tr("answer.party_restated", "ja")
    assert "小学" not in body
    assert p is None or (p["plan_state"]["conditions"]["party_size"]["value"] == 2
                         and p["plan_state"]["conditions"]["youngest"]["value"] == "none")


@pytest.mark.asyncio
async def test_restated_adult_count_takes_the_last_number(store):
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    body, p = await converse(st, "大人2人、いや3人", {"party_size": {"value": 3, "evidence": "3人"}}, store=store)
    assert p["plan_state"]["conditions"]["party_size"]["value"] == 3


@pytest.mark.parametrize("text,expected", [
    ("大人2人、いや3人", (3, None)), ("5人じゃなくて3人", (3, None)),
    ("大人2人子ども2人、いや大人3人子ども1人", (4, 1)),
    ("大人2人子ども2人、いや大人3人", None), ("2人か3人", None),
    ("two adults, actually three adults", (3, None)), ("2 adults and 2 kids, actually 3 adults", None),
])
def test_restated_party_reads_only_what_the_last_words_decide(text, expected):
    assert restated_party(text) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("text,args", [
    ("電車で行きたい", {"has_car": {"value": False, "evidence": "電車で"}}),
    ("出発は11時にして", {"start_text": "11時"}),
])
async def test_peak_sentence_is_not_added_to_a_logistics_change(store, text, args):
    """「見ごろを優先」と答えたあと、出発や交通を変えた返事に、頼んでいない見ごろの話を足さない。"""
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    st.peak_first = True
    body, p = await converse(st, text, args, store=store)
    print(body)
    assert "見ごろ" not in body
