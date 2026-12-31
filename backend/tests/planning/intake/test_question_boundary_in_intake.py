from datetime import date, datetime
from unittest.mock import AsyncMock

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.usecases.answers.catalog_answers import catalog_answer
from app.usecases.dialogue.question_intent import question_not_plan
from app.usecases.planning.core.dates import JST, weekend_choices
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.plan_readers import normal_plan_readers, recognized_plan_request
from app.usecases.planning.run.run_plan_day import answer_pending_intake

QUESTIONS = [
    "法体の滝ってまだ行ける時期？",
    "杖をついた母と行ける所ってある？",
    "あいにくの雨なんだけど、おすすめある？",
    "わんちゃん連れて行ける？",
    "Can I visit Mototaki now?",
    "元滝はどこ",
    "何が見られる",
    "いつ開きますか",
    "どう行く",
    "どれくらい歩く",
    "犬も入れる？",
    "ワンコは大丈夫？",
    "ペット同伴できるか",
    "雨でも楽しめる？",
    "雨天のおすすめは",
    "車椅子でもいける？",
    "ベビーカーで入れる？",
    "母は足が悪いけど行ける？",
    "元滝は今開いてる？",
    "法体の滝はまだ見られる？",
    "Where is Mototaki",
    "Is it open now",
    "Are dogs allowed",
    "What can I do in the rain",
    "How long is the walk",
    "Could I bring my dog",
    "元滝ってどう？",
]
PLANS = [
    "明日元滝に行きたい",
    "法体の滝に行くプランを組んで",
    "杖の母と行けるプランを",
    "雨の日のプランを",
    "犬と回りたい",
    "ゆっくり過ごしたい",
    "丸池様に行きたい",
    "観光したい",
    "計画を作って",
    "元滝に連れてって",
    "プランをお願いできますか？",
    "雨でも回れるプランはある？",
    "Can you plan a trip?",
    "Make a trip to Mototaki",
    "I want to visit Mototaki",
    "Create an itinerary",
    "犬と行ける計画は？",
]


@pytest.mark.parametrize("text", QUESTIONS)
@pytest.mark.asyncio
async def test_question_boundary_at_all_intake_entries(text):
    assert question_not_plan(text)
    turn = PlanTurn(user_text=text, now=datetime(2026, 11, 8, 12, tzinfo=JST))
    assert not normal_plan_readers(turn)
    assert not recognized_plan_request(turn)
    assert await answer_pending_intake(turn, Settings()) is None
    assert not turn.payloads


@pytest.mark.parametrize("text", PLANS)
def test_explicit_plan_boundary(text):
    assert not question_not_plan(text)
    turn = PlanTurn(user_text=text)
    assert recognized_plan_request(turn)
    assert normal_plan_readers(turn)


@pytest.mark.parametrize(
    "text", QUESTIONS[:5] + ["Can I bring a dog?", "Where can I go with a wheelchair?", "What are rainy day options?"]
)
def test_catalog_topics(text):
    turn = PlanTurn(user_text=text, lang="en" if text.isascii() else "ja", now=datetime(2026, 11, 8, 12, tzinfo=JST))
    answer = catalog_answer(turn, get_planning_data())
    assert answer
    assert "どんな時間" not in answer
    if turn.lang == "en":
        assert "確認" not in answer


def test_saturday_sunday():
    assert weekend_choices("土日の天気どう？", date(2026, 11, 8)) == [date(2026, 11, 14), date(2026, 11, 15)]


@pytest.mark.asyncio
async def test_live_route(monkeypatch):
    from app.clients import osrm_client
    from app.usecases.geo.travel_estimate import live_route_answer

    call = AsyncMock(return_value={"routes": [{"duration": 1800}]})
    monkeypatch.setattr(osrm_client, "route", call)
    answer = await live_route_answer("吹浦駅から元滝まで車だと何分？", get_planning_data(), Settings())
    assert "30分" in answer
    call.assert_awaited_once()


@pytest.mark.asyncio
async def test_defensive_plan_tool_does_not_start_intake():
    from app.usecases.planning.core.turn_args import PlanDayArgs
    from app.usecases.planning.run.run_plan_day import run_plan_day

    turn = PlanTurn(user_text="元滝ってまだ行ける？")
    result = await run_plan_day(PlanDayArgs(), turn, Settings())
    assert turn.question and not turn.payloads and result.question is None


@pytest.mark.parametrize(
    "text",
    [
        "Geminiとは何が違う？",
        "Copilotと違いは？",
        "Claudeとの違いは？",
        "このAIは何のデータを参考にしている？",
        "What information is this AI based on?",
    ],
)
@pytest.mark.asyncio
async def test_self_answers(text):
    from app.usecases.chat_turn import stream_chat_turn

    turn = PlanTurn(user_text=text)
    events = [
        e async for e in stream_chat_turn([{"role": "user", "content": text}], plan_turn=turn, settings=Settings())
    ]
    assert [e["event"] for e in events] == ["token", "done"]
    answer = events[0]["data"]["text"]
    assert not any(w in answer for w in ["各編", "ナレッジ", "データモデル"])


def test_shown_rain_question_and_pinned_failure():
    from app.usecases.answers.consultation_answers import rain_plan_answer
    from app.usecases.planning.run.edit_texts import failure_text
    from tests.planning.edit.test_edit_ops import turn as edit_turn

    turn = edit_turn(text="雨降ったらどうしよう")
    shown = turn.plan_payload
    data = get_planning_data()
    assert rain_plan_answer(turn.user_text, shown, data)
    slot = next(s for s in shown.slots if s.activity_id)
    slot.pinned = True
    failures = [{"reason": "no_matching_place", "target": slot.activity_id}]
    answer = failure_text(failures, shown, data, turn.now, turn.weather, "ja")
    assert "丸池様" in answer and "選んでいただいた体験" in answer and "を外して" in answer
    slot.pinned = False
    shown.plan_state.pinned = {}
    shown.plan_state.day.include = {}
    shown.plan_state.day.edit_protected = []
    answer = failure_text(failures, shown, data, turn.now, turn.weather, "ja")
    assert "代わりに入る体験" in answer


@pytest.mark.asyncio
async def test_pending_catalog_answer_then_original_question():
    from app.schemas.plan import PlanPayload, PlanState, Question
    from app.usecases.chat_turn import stream_chat_turn

    shown = PlanPayload(
        status="need_question",
        plan_state=PlanState(intake=True),
        question=Question(key="values", text="どんな時間にしたいですか？", options=[]),
    )
    turn = PlanTurn(user_text="わんちゃん連れて行ける？", plan_payload=shown)
    before = shown.model_dump()
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": turn.user_text}], plan_turn=turn, settings=Settings()
        )
    ]
    assert events[0]["data"]["text"].endswith("続けて、どんな時間にしたいですか？")
    assert "ペット" in events[0]["data"]["text"]
    assert shown.model_dump() == before and not turn.payloads


@pytest.mark.asyncio
async def test_disabled_live_route_never_calls_router(monkeypatch):
    from app.clients import osrm_client
    from app.usecases.geo.travel_estimate import live_route_answer

    call = AsyncMock(side_effect=AssertionError("disabled router must not be called"))
    monkeypatch.setattr(osrm_client, "route", call)
    result = await live_route_answer(
        "吹浦駅から元滝まで車だと何分？", get_planning_data(), Settings(osrm_enabled=False)
    )
    assert result is None
    call.assert_not_called()


@pytest.mark.parametrize("text", QUESTIONS[:5])
@pytest.mark.asyncio
async def test_answers_do_not_call_external_services(monkeypatch, text):
    import httpx

    from app.usecases import chat_turn
    from app.usecases.chat_turn import llm_factory

    def forbidden(*args, **kwargs):
        raise AssertionError("information answer must stay offline")

    monkeypatch.setattr(llm_factory, "build_llm", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)
    t = PlanTurn(user_text=text, now=datetime(2026, 11, 8, 12, tzinfo=JST), lang="en" if text.isascii() else "ja")
    events = [
        e
        async for e in chat_turn.stream_chat_turn(
            [{"role": "user", "content": text}], plan_turn=t, settings=Settings(osrm_enabled=False)
        )
    ]
    assert [e["event"] for e in events] == ["token", "done"]
    assert events[0]["data"]["text"] and not t.payloads
