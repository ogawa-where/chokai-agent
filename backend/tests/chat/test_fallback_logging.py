import logging
from datetime import datetime

import pytest

from app.core.settings import Settings
from app.usecases.answers import forecast
from app.usecases.dialogue import intent_router
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn


@pytest.mark.asyncio
async def test_intent_failure_logs_type_only(caplog):
    class Broken:
        async def ainvoke(self, messages):
            raise RuntimeError("秘密の発話")

    with caplog.at_level(logging.WARNING):
        assert await intent_router.classify_intent("秘密の発話", {}, llm=Broken()) is None
    assert "RuntimeError" in caplog.text
    assert "秘密の発話" not in caplog.text


@pytest.mark.parametrize("text", ["明日の天気", "週末の天気"])
@pytest.mark.asyncio
async def test_forecast_failure_logs_type_only(monkeypatch, caplog, text):
    async def broken(**kwargs):
        raise RuntimeError("秘密の発話")

    monkeypatch.setattr(forecast.jma_client, "fetch_weather_context", broken)
    turn = PlanTurn(user_text=text, now=datetime(2026, 11, 1, 18, tzinfo=JST), lang="ja")
    with caplog.at_level(logging.WARNING):
        result = await forecast.forecast_result(text, None, turn, Settings())
    assert result
    assert "RuntimeError" in caplog.text
    assert "秘密の発話" not in caplog.text
