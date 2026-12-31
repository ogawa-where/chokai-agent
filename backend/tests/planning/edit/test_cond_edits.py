"""条件の変更（人数の言い直し・出発時刻・日付・雨・過ぎた日）の実 LLM 通しで見つかった不具合の回帰"""

from __future__ import annotations

from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanPayload
from app.usecases.i18n import t as tr
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read.party_roster import restated_party
from app.usecases.planning.run.engine import plan
from tests.support.chat_fakes import ScriptedChatModel, collect, only
from tests.support.clock import DAY
from tests.support.planning_fakes import NOW, fair, rain, state, unknown


def _shown(st, weather=None) -> PlanPayload:
    return plan(st, NOW, weather or fair(DAY), data=get_planning_data())


async def converse(st, text, args, weather=None, store=None):
    """表示中のプランに、台本の plan_day の引数で1ターン話しかける。（本文, 最後のプラン）"""
    t = PlanTurn(now=NOW, weather=weather or fair(DAY))
    llm = ScriptedChatModel(script=[{"tool_calls": [{"name": "plan_day", "id": "c", "args": args}]}])
    events = await collect(
        messages=[{"role": "user", "content": text}],
        llm=llm,
        store=store,
        plan_state=st,
        plan_payload=_shown(st, weather),
        plan_turn=t,
    )
    body = "".join(e["text"] for e in only(events, "token"))
    for r in only(events, "answer_replace"):
        body = r["text"]
    plans = only(events, "plan")
    return body, (plans[-1] if plans else None)


@pytest.mark.asyncio
async def test_restated_party_that_cannot_be_decided_is_asked_again(store):
    """「大人2人子ども2人、いや大人3人」: 子どもが残るのか決められない。人数も学年も変えず、人数を聞き直す。"""
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    body, p = await converse(
        st,
        "大人2人子ども2人、いや大人3人",
        {
            "party_size": {"value": 3, "evidence": "大人3人"},
            "youngest": {"value": "elementary_low", "evidence": "子ども"},
        },
        store=store,
    )
    assert body == tr("answer.party_restated", "ja")
    assert "小学" not in body
    assert p is None or (
        p["plan_state"]["conditions"]["party_size"]["value"] == 2
        and p["plan_state"]["conditions"]["youngest"]["value"] == "none"
    )


@pytest.mark.asyncio
async def test_restated_adult_count_takes_the_last_number(store):
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    body, p = await converse(st, "大人2人、いや3人", {"party_size": {"value": 3, "evidence": "3人"}}, store=store)
    assert p["plan_state"]["conditions"]["party_size"]["value"] == 3


@pytest.mark.parametrize(
    "text,expected",
    [
        ("大人2人、いや3人", (3, None)),
        ("5人じゃなくて3人", (3, None)),
        ("大人2人子ども2人、いや大人3人子ども1人", (4, 1)),
        ("大人2人子ども2人、いや大人3人", None),
        ("2人か3人", None),
        ("two adults, actually three adults", (3, None)),
        ("2 adults, actually 3", (3, None)),
        ("2 adults and 2 kids, actually 3", None),
        ("2 adults and 2 kids, actually 3 adults", None),
    ],
)
def test_restated_party_reads_only_what_the_last_words_decide(text, expected):
    assert restated_party(text) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,args",
    [
        ("電車で行きたい", {"has_car": {"value": False, "evidence": "電車で"}}),
        ("出発は11時にして", {"start_text": "11時"}),
    ],
)
async def test_peak_sentence_is_not_added_to_a_logistics_change(store, text, args):
    """「見ごろを優先」と答えたあと、出発や交通を変えた返事に、頼んでいない見ごろの話を足さない。"""
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    st.peak_first = True
    body, p = await converse(st, text, args, store=store)
    print(body)
    assert "見ごろ" not in body


@pytest.mark.asyncio
async def test_date_change_keeps_the_departure_the_user_stated_after_the_stay_choice(store):
    """滞在の札で決めた出発は日が変わると聞き直すが、そのあとに自分で言った出発の時刻は日付を変えても残す。"""
    from app.schemas.plan import HistoryEntry

    st = state(DAY, party_size=2, has_car=True, youngest="none", start_time=660)
    st.asked = ["stay"]
    st.history = [
        HistoryEntry(seq=1, kind="stay", target="full"),
        HistoryEntry(seq=2, kind="set_condition", target="start_time", change="660"),
    ]
    body, p = await converse(st, "日付を10月25日にして", {"date_text": "10月25日"}, store=store)
    assert p["plan_state"]["conditions"]["start_time"]["value"] == 660
    assert p["departure"] is None or p["departure"]["time"] == "11:00"


@pytest.mark.asyncio
async def test_date_change_still_asks_again_about_a_time_set_only_by_the_stay_choice(store):
    from app.schemas.plan import HistoryEntry

    st = state(DAY, party_size=2, has_car=True, youngest="none", start_time=540)
    st.asked = ["stay"]
    st.history = [HistoryEntry(seq=1, kind="stay", target="full")]
    body, p = await converse(st, "日付を10月25日にして", {"date_text": "10月25日"}, store=store)
    assert p["plan_state"]["conditions"]["start_time"]["value"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("text,evidence", [("雨の日にしたい", "雨の日"), ("雨の日にしたい", "雨の日にしたい")])
async def test_rain_day_request_rebuilds_the_plan_as_a_user_chosen_rain_day(store, text, evidence):
    """「雨の日にしたい」は返事だけで終わらず、利用者が選んだ雨の日（屋内中心）としてプランを組み直す。予報が取れなくても。"""
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    body, p = await converse(
        st, text, {"weather_mode": {"value": "rain", "evidence": evidence}}, weather=unknown(), store=store
    )
    print(body)
    assert p is not None and p["plan_state"]["weather_mode"] == "rain"
    assert p["mode"] == "rain"


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["雨の日にしたい", "雨の日のプランにして", "雨にしたい", "I want a rainy day plan"])
async def test_rain_day_request_does_not_need_the_model_to_pass_the_mode(store, text):
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    body, p = await converse(st, text, {}, weather=unknown(), store=store)
    print(text, "->", body[:100])
    assert p is not None and p["plan_state"]["weather_mode"] == "rain"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("雨の日にしたい", True),
        ("雨の日版にしてほしい", True),
        ("I want a rainy day plan", True),
        ("雨の日は屋内がいい", False),
        ("雨でも歩きたい", False),
        ("I want to walk even in the rain", False),
        ("散策したい", False),
    ],
)
def test_rain_day_wish_is_a_rain_change_request(text, expected):
    from app.usecases.dialogue.question_intent import rain_change_request

    assert rain_change_request(text) is expected


TODAY = date(2026, 12, 17)


@pytest.mark.parametrize(
    "text,parsed,choices",
    [
        ("12月の第一土曜", None, [date(2027, 12, 4)]),  # 今月の第1土曜（12/5）は過ぎている。1年先に飛ばさず聞き返す
        ("12月の第3土曜", date(2026, 12, 19), []),  # まだ先
        ("1月の第一土曜", date(2027, 1, 2), []),  # 月ごと過ぎていれば来年のその月
        ("10月の第1土曜", date(2027, 10, 2), []),
        ("来年12月の第一土曜", date(2027, 12, 4), []),
    ],
)
def test_past_weekday_of_this_month_is_asked_not_moved_a_year(text, parsed, choices):
    from app.usecases.planning.core.dates import ambiguous_date_choices, parse_date_text

    assert parse_date_text(text, TODAY) == parsed
    assert ambiguous_date_choices(text, TODAY) == choices


@pytest.mark.asyncio
async def test_past_weekday_of_this_month_asks_back_in_a_chat_turn(store):
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    body, p = await converse(st, "10月の第一土曜に変えて", {"date_text": "10月の第一土曜"}, store=store)
    # 表示中のプランがあるので、プランと日付はそのまま、来年のその日は問いとして出すだけ
    assert p["status"] == "ok" and p["plan_state"]["conditions"]["visit_date"]["value"] == DAY.isoformat()
    assert [o["action"]["value"] for o in p["question"]["options"] if o["action"]["kind"] == "set_condition"] == [
        "2027-10-02"
    ]
    assert "過ぎ" in body


@pytest.mark.parametrize(
    "text,parsed,choices",
    [
        ("the first Saturday of December", None, [date(2027, 12, 4)]),
        ("first Saturday in December", None, [date(2027, 12, 4)]),
        ("the 2nd Sunday of January", date(2027, 1, 10), []),
        ("the third Saturday of December", date(2026, 12, 19), []),
        ("the first Saturday of December 2027", date(2027, 12, 4), []),
        ("the first Sunday of March", date(2027, 3, 7), []),
    ],
)
def test_english_nth_weekday_reads_like_the_japanese_one(text, parsed, choices):
    from app.usecases.planning.core.dates import ambiguous_date_choices, parse_date_text

    assert parse_date_text(text, TODAY) == parsed
    assert ambiguous_date_choices(text, TODAY) == choices


@pytest.mark.parametrize(
    "text,parsed,choices",
    [
        ("12月5日にして", None, [date(2027, 12, 5)]),  # 今月で過ぎた日付は聞き返す
        ("12/5にして", None, [date(2027, 12, 5)]),
        ("December 5", None, [date(2027, 12, 5)]),
        ("12月17日", TODAY, []),
        ("12月20日", date(2026, 12, 20), []),
        ("3月10日にして", date(2027, 3, 10), []),  # 月ごと過ぎていれば従来どおり来年
        ("March 10", date(2027, 3, 10), []),
        ("来年の12月5日", date(2027, 12, 5), []),
    ],
)
def test_past_date_of_this_month_is_asked_not_moved_a_year(text, parsed, choices):
    from app.usecases.planning.core.dates import ambiguous_date_choices, parse_date_text

    assert parse_date_text(text, TODAY) == parsed
    assert ambiguous_date_choices(text, TODAY) == choices


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,arg,chip",
    [
        ("10月5日にして", "10月5日", "2027-10-05"),
        ("the first Saturday of October", "first Saturday of October", "2027-10-02"),
    ],
)
async def test_past_date_of_this_month_asks_back_in_a_chat_turn_too(store, text, arg, chip):
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    body, p = await converse(st, text, {"date_text": arg}, store=store)
    assert (
        p["status"] == "ok" and p["plan_state"]["conditions"]["visit_date"]["value"] == DAY.isoformat()
    )  # プランと日付はそのまま
    assert [o["action"]["value"] for o in p["question"]["options"] if o["action"]["kind"] == "set_condition"] == [chip]


@pytest.mark.parametrize(
    "text,parsed,choices",
    [
        ("October 28, 2027", date(2027, 10, 28), []),  # 年を言っていれば、今月で過ぎた月日でも言った年
        ("Oct 28th, 2027", date(2027, 10, 28), []),
        ("28 October 2027", date(2027, 10, 28), []),
        ("October 28 2027", date(2027, 10, 28), []),
        ("October 28", None, [date(2027, 10, 28)]),
        ("October 28, 2025", None, []),  # 過ぎた年は決めない
    ],
)
def test_english_month_day_with_a_year_keeps_that_year(text, parsed, choices):
    from app.usecases.planning.core.dates import ambiguous_date_choices, parse_date_text

    today = date(2026, 10, 30)
    assert parse_date_text(text, today) == parsed
    assert ambiguous_date_choices(text, today) == choices


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "args",
    [
        {
            "party_size": {"value": 3, "evidence": "大人3人"},
            "youngest": {"value": "elementary_low", "evidence": "子ども"},
        },
        {},
    ],
)
async def test_restated_party_is_asked_again_even_when_the_weather_changed(store, args):
    """表示中のプランを組んだあとに天気が変わっていると、「天気の情報が更新されました」だけが返り、人数の聞き直しが消えた"""
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    t = PlanTurn(now=NOW, weather=fair(DAY))
    shown = _shown(st)
    shown.plan_state.weather_sig = "古い予報"  # プランを組んだあとに予報が更新された
    llm = ScriptedChatModel(script=[{"tool_calls": [{"name": "plan_day", "id": "c", "args": args}]}])
    events = await collect(
        messages=[{"role": "user", "content": "大人2人子ども2人、いや大人3人"}],
        llm=llm,
        store=store,
        plan_state=shown.plan_state,
        plan_payload=shown,
        plan_turn=t,
    )
    body = "".join(e["text"] for e in only(events, "token"))
    for r in only(events, "answer_replace"):
        body = r["text"]
    assert body == tr("answer.party_restated", "ja")
    assert "天気" not in body


class _NoLLM(ScriptedChatModel):
    """呼ばれた回数を数える LLM（決まった形の答えは LLM を通さない確認用。呼ばれたら失敗させる）。"""

    def _next(self, messages, kwargs):
        self.seen_messages.append(list(messages))
        raise RuntimeError("LLM が呼ばれた")


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", ["大人3人です", "3人です", "大人三人", "大人3人で。"])
async def test_answer_to_the_party_question_is_applied_without_the_llm(store, reply):
    """人数の聞き直しへの「大人3人です」は、LLM を通さず人数に反映する"""
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    shown = _shown(st)
    messages = [
        {"role": "user", "content": "大人2人子ども2人、いや大人3人"},
        {"role": "assistant", "content": tr("answer.party_restated", "ja")},
        {"role": "user", "content": reply},
    ]
    llm = _NoLLM()
    events = await collect(
        messages=messages,
        llm=llm,
        store=store,
        plan_state=shown.plan_state,
        plan_payload=shown,
        plan_turn=PlanTurn(now=NOW, weather=fair(DAY)),
    )
    assert llm.seen_messages == []
    p = only(events, "plan")[-1]
    assert p["plan_state"]["conditions"]["party_size"]["value"] == 3
    assert p["plan_state"]["conditions"]["youngest"]["value"] == "none"
    assert "3人にしました" in "".join(e["text"] for e in only(events, "token"))


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", ["大人3人子ども1人です", "3人くらい", "子ども2人です", "大人2人です"])
async def test_other_answers_to_the_party_question_still_go_through_the_llm(store, reply):
    st = state(DAY, party_size=2, has_car=True, youngest="none")
    shown = _shown(st)
    messages = [{"role": "assistant", "content": tr("answer.party_restated", "ja")}, {"role": "user", "content": reply}]
    llm = _NoLLM()
    await collect(
        messages=messages,
        llm=llm,
        store=store,
        plan_state=shown.plan_state,
        plan_payload=shown,
        plan_turn=PlanTurn(now=NOW, weather=fair(DAY)),
    )
    assert llm.seen_messages
