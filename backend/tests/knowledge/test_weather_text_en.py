"""気象庁の天気の文の英訳（全 118 コード）と、期間の境目の理由の言い方。日本語は変えない。"""

import re
from datetime import date

import pytest

from app.clients.jma_client import _WEATHER_TEXT
from app.usecases.i18n import weather_text

SPOT = {
    "晴れ": "Sunny",
    "晴れ一時雨": "Sunny with brief rain",
    "晴れ時々雨": "Sunny with occasional rain",
    "くもり時々雪": "Cloudy with occasional snow",
    "くもり時々晴れ": "Cloudy, occasionally sunny",
    "雨後くもり": "Rain, later cloudy",
    "晴れ後一時雨": "Sunny, later brief rain",
    "朝の内雨後晴れ": "Rain in the morning, later sunny",
    "晴れ夕方から雨": "Sunny, rain from the evening",
    "くもり時々雨で雷を伴う": "Cloudy with occasional rain and thunder",
    "雨一時強く降る": "Rain, briefly heavy",
    "雨で暴風を伴う": "Rain with violent winds",
    "くもり海上海岸は霧か霧雨": "Cloudy, fog or drizzle over the sea and coast",
    "晴れ朝夕一時雨": "Sunny with brief rain in the morning and evening",
    "雨か雪後晴れ": "Rain or snow, later sunny",
    "風雪強い": "Strong winds and snow",
    "雨のち晴れ": "Rain, later sunny",
}


@pytest.mark.parametrize("code,ja", sorted(_WEATHER_TEXT.items()))
def test_every_jma_code_has_natural_english(code, ja):
    en = weather_text(ja, "en")
    assert not re.search(r"[぀-ヿ一-鿿]", en), (code, ja, en)  # 日本語が残らない
    assert en[0].isupper() and not en.endswith((",", " ")) and "  " not in en and "(" not in en
    assert weather_text(ja, "ja") == ja


@pytest.mark.parametrize("ja,en", sorted(SPOT.items()))
def test_spot_translations(ja, en):
    assert weather_text(ja, "en") == en


def test_unknown_words_stay_japanese():
    assert weather_text("わからない天気", "en") == "わからない天気"


def test_season_edge_is_not_called_out_of_season():
    from datetime import datetime

    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.core.dates import JST
    from app.usecases.planning.core.gates import evaluate
    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.write.render_notices import unavailable_reason
    from tests.support.planning_fakes import fair, state

    data = get_planning_data()
    act = data.activities["ACT-0905"]  # 10/1〜12/31 の例年の窓。12/26 は終わりの境目（10日以内）
    now = datetime(2026, 12, 14, 10, tzinfo=JST)
    day = date(2026, 12, 26)
    ctx = PlanContext.build(data, state(day), now, fair(day, now=now))
    ev = evaluate(act, ctx, rain_mode=False)
    assert ev.block and ev.block.rule.id == "PLAN-SEASON-EDGE"
    ja, en = unavailable_reason(ctx, act, ev, "ja"), unavailable_reason(ctx, act, ev, "en")
    assert "期間外" not in ja and "境目" in ja and "outside its season" not in en and "edge" in en


@pytest.mark.parametrize(
    "ja,en",
    [
        ("晴れ後突風を伴う", "Sunny, with some changes"),
        ("雨所により雷を伴う", "Rain, with some changes"),
        ("晴れ朝のうち霧", "Sunny, fog in the morning"),
        ("雪後晴れ所により雨", "Snow, later sunny, rain in places"),
    ],
)
def test_unreadable_sentence_keeps_only_the_leading_word_in_english(ja, en):
    out = weather_text(ja, "en")
    assert out == en and not re.search(r"[぀-ヿ一-鿿]", out)
