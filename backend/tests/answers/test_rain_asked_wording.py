"""予報が無いまま利用者が雨の日を指定したとき、「雨の予報」と言わない。"""

from datetime import date

import pytest

from app.usecases.planning.core.plan_view import rain_basis
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.answer_text import plan_answer_text
from tests.support.planning_fakes import NOW, fair, rain, state, unknown

DAY = date(2026, 10, 18)


def _plan(weather, lang="ja"):
    st = state(DAY, party_size=2, has_car=True)
    st.weather_mode = "rain"
    return plan(st, NOW, weather, lang=lang)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_asked_rain_without_a_forecast_is_not_called_a_forecast(lang):
    p = _plan(unknown(DAY), lang)
    assert p.mode == "rain" and not p.weather.available
    assert rain_basis(p) == "asked"
    text = plan_answer_text(p, "雨の日にしたい", lang=lang)
    assert "雨の予報" not in text and "is forecast" not in text


def test_a_real_rain_forecast_is_still_called_a_forecast():
    p = _plan(rain(DAY))
    assert rain_basis(p) == "forecast"
    assert "雨の予報" in plan_answer_text(p, "雨の日にしたい", lang="ja")


def test_checked_weather_words_follow_the_basis():
    from app.usecases.answers.thought import _checked_weather_words

    p = _plan(unknown(DAY))
    assert _checked_weather_words(p) == ("ご希望の雨の日", "a rainy day, as you asked")
    assert _checked_weather_words(_plan(rain(DAY))) == ("雨の予報", "rain")
    assert _checked_weather_words(plan(state(DAY, party_size=2, has_car=True), NOW, fair(DAY))) == (
        "晴れの予報",
        "fair weather",
    )
