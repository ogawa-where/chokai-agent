"""固定した気象庁応答による会話経路"""

import json
from datetime import date, datetime

import pytest
from langchain_core.messages import HumanMessage, ToolMessage

from app.clients import jma_client
from app.core.settings import Settings
from app.schemas.weather import DayForecast, WeatherContext
from app.usecases.answers.forecast import forecast_question
from app.usecases.chat_turn import stream_chat_turn
from app.usecases.chat_turn.agent_graph import build_graph
from app.usecases.chat_turn.graph_state import initial_state
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.tools import ToolContext, get_forecast, use_tool_context
from tests.support.chat_fakes import ScriptedChatModel


@pytest.fixture
def weather(monkeypatch):
    ctx = WeatherContext(
        fetched_at=datetime(2026, 11, 1, 17, tzinfo=JST),
        forecast_ok=True,
        forecasts={
            p: [
                DayForecast(
                    date=date(2026, 11, 2),
                    weather_code="203",
                    weather_text="くもり時々雨",
                    pop=80,
                    pop_periods={"06–12": 80, "12–18": 40},
                    temp_max=13,
                    temp_min=7,
                    source_area=p,
                )
            ]
            for p in ("050000", "060000")
        },
        forecast_issued={p: datetime(2026, 11, 1, 17, tzinfo=JST) for p in ("050000", "060000")},
    )

    async def fetch(**kwargs):
        return ctx

    monkeypatch.setattr(jma_client, "fetch_weather_context", fetch)
    return ctx


def turn(text, lang="ja"):
    return PlanTurn(user_text=text, now=datetime(2026, 11, 1, 18, tzinfo=JST), lang=lang)


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["明日の天気を教えて", "明日の降水確率は？"])
async def test_weather_first_and_result(weather, text):
    # 最終文を予め埋めず、実際のツール結果を読むフェイク。
    class ForecastModel(ScriptedChatModel):
        async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
            return self._generate(messages, stop=stop, **kwargs)

        def _next(self, messages, kwargs):
            if any(isinstance(m, ToolMessage) for m in messages):
                payload = json.loads(next(m.content for m in messages if isinstance(m, ToolMessage)))
                f = payload["areas"][0]
                self.script = [{"content": f"{f['weather_text']}、降水確率{f['pop']}%（{f['source']}）。"}]
                self._cursor = 0
            return super()._next(messages, kwargs)

    model = ForecastModel(script=[{"tool_calls": [{"name": "get_forecast", "args": {"when": "明日"}, "id": "wx"}]}])
    graph = build_graph(model, settings=Settings(), tools=[get_forecast])
    events = [
        event
        async for event in stream_chat_turn(
            messages=[{"role": "user", "content": text}],
            llm=model,
            graph=graph,
            plan_turn=turn(text),
            settings=Settings(),
        )
    ]
    answer = "".join(event["data"]["text"] for event in events if event["event"] == "token")
    assert next(event["data"]["tool"] for event in events if event["event"] == "tool_start") == "get_forecast"
    assert model.seen_tool_choice[0] == {"type": "function", "function": {"name": "get_forecast"}}
    assert "くもり時々雨" in answer
    assert "80%" in answer
    assert "17時発表" in answer


@pytest.mark.asyncio
@pytest.mark.parametrize("when", ["12月3日", "2026年10月31日"])
async def test_outside(weather, when):
    with use_tool_context(ToolContext(plan_turn=turn(when + "の天気は？"))):
        result = json.loads(await get_forecast.ainvoke({"when": when}))
    assert all(a["status"] == "unavailable" and "まだ出ていません" in a["message"] for a in result["areas"])


@pytest.mark.asyncio
async def test_failure(weather):
    weather.forecasts = {}
    with use_tool_context(ToolContext(plan_turn=turn("明日の降水確率は？"))):
        result = await get_forecast.ainvoke({"when": "明日"})
    assert "いま予報を取得できませんでした" in result
    assert all("pop" not in area and "weather_text" not in area for area in json.loads(result)["areas"])


@pytest.mark.parametrize(
    "text,expected",
    [
        ("明日、雨でも楽しめるプラン", False),
        ("土曜は雨？", True),
        ("Is it cold tomorrow?", True),
        ("A rainy day trip tomorrow", False),
    ],
)
def test_routing(text, expected):
    assert forecast_question(text) is expected


@pytest.mark.asyncio
async def test_area_and_mountain(weather):
    with use_tool_context(ToolContext(plan_turn=turn("明日の象潟の天気は？"))):
        result = json.loads(await get_forecast.ainvoke({"when": "明日"}))
    assert len(result["areas"]) == 1
    assert result["areas"][0]["pop_periods"] == {"06–12": 80, "12–18": 40}
    assert result["areas"][0]["temp_min"] == 7
    assert "mountain_note" not in result
    with use_tool_context(ToolContext(plan_turn=turn("Tomorrow weather on Mount Chokai?", "en"))):
        result = json.loads(await get_forecast.ainvoke({"when": "tomorrow"}))
    assert "summit" in result["mountain_note"]
    assert "issued 2026-11-01 17:00 JST" in result["areas"][0]["source"]
    with use_tool_context(ToolContext(plan_turn=turn("明日の山の天気は？"))):
        result = json.loads(await get_forecast.ainvoke({"when": "明日"}))
    assert "mountain_note" in result
    with use_tool_context(ToolContext(plan_turn=turn("明日の山形県庄内の天気は？"))):
        result = json.loads(await get_forecast.ainvoke({"when": "明日"}))
    assert "mountain_note" not in result


@pytest.mark.asyncio
async def test_rain_plan_stays_plan_day(weather):
    from app.usecases.tools import plan_day

    model = ScriptedChatModel(
        script=[{"tool_calls": [{"name": "plan_day", "args": {"date_text": "明日"}, "id": "plan"}]}, {"content": ""}]
    )
    t = turn("明日、雨でも楽しめるプラン")
    t.weather = weather
    graph = build_graph(model, settings=Settings(), tools=[plan_day, get_forecast])
    await graph.ainvoke(initial_state([HumanMessage(content=t.user_text)]), config={"configurable": {"plan_turn": t}})
    assert model.seen_tool_choice[0] == {"type": "function", "function": {"name": "plan_day"}}
    assert t.payloads


@pytest.mark.asyncio
async def test_weekend_returns_both_days(weather):
    from app.usecases.answers.forecast import forecast_result

    t = turn("週末は雨？")
    t.now = datetime(2026, 11, 8, 12, tzinfo=JST)
    result = await forecast_result("週末", "", t, Settings())
    assert [r["date"] for r in result["days"]] == ["2026-11-14", "2026-11-15"]
    assert all(a["status"] == "unavailable" for d in result["days"] for a in d["areas"])

    weather.forecasts = {
        pref: [rows[0].model_copy(update={"date": date(2026, 11, d), "pop": pop}) for d, pop in [(14, 80), (15, 20)]]
        for pref, rows in weather.forecasts.items()
    }
    t.weather = weather
    result = await forecast_result("週末", "", t, Settings())
    assert [r["areas"][0]["pop"] for r in result["days"]] == [80, 20]
