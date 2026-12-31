"""Paraphrases must reach grounded answers and actual plan edits."""

import asyncio
from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.usecases.answers.catalog_answers import catalog_answer
from app.usecases.answers.consultation_answers import rain_plan_answer
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.planning.core.dates import JST, parse_time_text, sun_times, weekend_choices
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.run.run_plan_day import run_plan_day
from tests.support.edit_ops_support import turn as edit_turn
from tests.support.forecast_support import weather
from tests.support.planning_fakes import D

NOW = datetime(2026, 11, 8, 12, tzinfo=JST)


def turn(text):
    return PlanTurn(user_text=text, now=NOW)


@pytest.mark.parametrize("place", ["元滝", "獅子ヶ鼻湿原", "丸池様"])
@pytest.mark.parametrize("question", ["って今行ける？", "は今の時期でも見られる？", "は今やってる？", "は今日見れる？"])
def test_place_access(place, question):
    answer = catalog_answer(turn(place + question), D)
    assert answer and "確認" in answer
    assert 1 <= answer.count("。") <= 2
    assert catalog_answer(turn("知らない場所って今行ける？"), D) is None


@pytest.mark.parametrize(
    "text",
    [
        "車椅子で行ける場所は？",
        "足が悪い祖父でも行ける場所はある？",
        "歩くのが大変でもおすすめの場所は？",
        "ベビーカーで行ける場所は？",
    ],
)
def test_accessibility(text):
    answer = catalog_answer(turn(text), D)
    assert answer and "・" in answer
    for row in answer.splitlines():
        if row.startswith("・"):
            a = next(a for a in D.activities.values() if a.title in row)
            assert a.raw["accessibility"]["wheelchair"] in ("accessible", "partial")
    if "ベビーカー" in text:
        assert "ベビーカー対応は資料では確認できない" in answer


@pytest.mark.parametrize(
    "text", ["雨の日に行けるところは？", "雨が降ったらどこへ行けばいい？", "雨天時のおすすめは？", "天気が悪い日は？"]
)
@pytest.mark.asyncio
async def test_rain_catalog_through_chat(text):
    events = [
        e
        async for e in stream_chat_turn([{"role": "user", "content": text}], plan_turn=turn(text), settings=Settings())
    ]
    assert [e["event"] for e in events] == ["token", "done"]
    assert "屋内" in events[0]["data"]["text"] and "・" in events[0]["data"]["text"]


@pytest.mark.parametrize(
    "text",
    [
        "東京からどうやって行く？",
        "仙台からはどうやって行く？",
        "大阪からの行き方は？",
        "札幌からどう行く？",
        "名古屋からのアクセスは？",
    ],
)
def test_outside_access(text):
    answer = catalog_answer(turn(text), D)
    assert answer and "羽越本線" in answer and "庄内" in answer
    assert answer.endswith("日帰りプランの出発地は鳥海山周辺から選べます。")
    if "東京" not in text:
        assert "新幹線" not in answer and "羽田" not in answer


@pytest.mark.parametrize("text", ["今週末の天気は？", "週末の天気は？", "今度の週末は雨？", "this weekend weather?"])
def test_sunday_weekend(text):
    assert weekend_choices(text, NOW.date()) == [date(2026, 11, 14), date(2026, 11, 15)]


@pytest.mark.parametrize("text", ["今週末の天気は？", "週末の天気は？", "今度の週末は雨？"])
@pytest.mark.asyncio
async def test_sunday_forecast(text, weather):
    from app.usecases.answers.forecast import forecast_result

    t = turn(text)
    t.weather = weather
    result = await forecast_result(text, "", t, Settings())
    assert [d["date"] for d in result["days"]] == ["2026-11-14", "2026-11-15"]


@pytest.mark.parametrize(
    "text,index",
    [
        ("2番目を別のにして", 1),
        ("最初のやつを別のにして", 0),
        ("1つ目を別のにして", 0),
        ("最後のを別のにして", -1),
        ("二番目を別のにして", 1),
        ("次のを別のにして", 1),
    ],
)
@pytest.mark.asyncio
async def test_ordinal_end_to_end(text, index):
    t = edit_turn(text=text)
    ordered = list(activities(t.plan_payload))
    target = ordered[index]
    ops = ops_from_text(text, t)
    assert len(ops) == 1 and ops[0].target == target and ops[0].kind == "other"
    before = t.plan_payload.model_dump()
    p = await asyncio.wait_for(run_plan_day(PlanDayArgs(), edit_turn(t.plan_payload, text=text)), timeout=10)
    assert target not in activities(p)
    assert set(ordered) - {target} <= set(activities(p))
    assert len(activities(p)) == len(ordered)
    events = [
        e
        async for e in stream_chat_turn(
            [{"role": "user", "content": text}], plan_turn=t, settings=Settings(question_writer=False)
        )
    ]
    plans = [e["data"] for e in events if e["event"] == "plan"]
    assert plans and target not in [s["activity_id"] for s in plans[-1]["slots"]]
    assert t.plan_payload.model_dump() == before
    assert not any(e["event"] == "error" for e in events)


@pytest.mark.parametrize(
    "text", ["このプランは雨でも大丈夫？", "雨が降っても平気？", "雨でも楽しめる？", "天気が悪くても問題ない？"]
)
@pytest.mark.asyncio
async def test_rain_shown(text):
    t = edit_turn(text=text)
    assert rain_plan_answer(text, t.plan_payload, D)
    events = [e async for e in stream_chat_turn([{"role": "user", "content": text}], plan_turn=t, settings=Settings())]
    assert [e["event"] for e in events] == ["token", "done"]
    assert "予報" in events[0]["data"]["text"]
    for other in ["明日は雨でも平気？", "来週の日曜は雨でも平気？", "11月15日は雨でも平気？"]:
        assert rain_plan_answer(other, t.plan_payload, D) is None


@pytest.mark.parametrize(
    "text,start,end",
    [
        ("明後日の朝だけ、3時間くらい", 540, 720),
        ("明後日の午前だけ、3時間くらい", 540, 720),
        ("午前中だけ2時間程度", 540, 660),
        ("午後だけ3時間くらい", 780, 960),
    ],
)
@pytest.mark.asyncio
async def test_duration(text, start, end):
    assert parse_time_text(text, sun_times(NOW.date())) == (start, end)
    from tests.support.planning_fakes import fair

    t = turn(text)
    t.weather = fair(date(2026, 11, 10), now=NOW)
    p = await run_plan_day(PlanDayArgs(), t, Settings(question_writer=False))
    assert p.plan_state.conditions.start_time.value == start
    assert p.plan_state.conditions.end_time.value == end


@pytest.mark.parametrize(
    "text",
    [
        "ChatGPTとどう違うの？",
        "普通のAIと何が違うの？",
        "他のAIとの違いは？",
        "一般的なAIとどう違う？",
        "データの情報源はどこ？",
        "どういう情報をもとに答えてるの？",
        "何を根拠にしてる？",
        "どんな情報を元に答えるの？",
    ],
)
@pytest.mark.asyncio
async def test_about(text):
    events = [e async for e in stream_chat_turn([{"role": "user", "content": text}], settings=Settings())]
    assert [e["event"] for e in events] == ["token", "done"]
    answer = events[0]["data"]["text"]
    assert "気象庁" in answer
    assert not any(word in answer for word in ["全14編", "ナレッジ", "出典を添え", "検索"])


def test_open_now_does_not_swallow_plan_requests():
    from types import SimpleNamespace

    from app.catalog.activity_store import get_planning_data
    from app.schemas.plan import PlanState
    from app.usecases.answers.catalog_answers import access_answer

    turn = SimpleNamespace(
        user_text="今日元滝に行けるプランを組んで", now=None, weather=None, current_state=lambda: PlanState()
    )
    assert access_answer(turn, get_planning_data()) is None
