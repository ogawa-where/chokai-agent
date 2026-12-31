"""test_forecast.py と、それを読む試験が共有する部品。"""

from datetime import date, datetime

import pytest

from app.clients import jma_client
from app.schemas.weather import DayForecast, WeatherContext
from app.usecases.planning.core.dates import JST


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
