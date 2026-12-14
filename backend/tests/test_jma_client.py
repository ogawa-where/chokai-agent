"""気象庁クライアント（clients/jma_client.py。21編 §5.3）のテスト。ネットワークは使わない。

見本は tests/fixtures/jma/ の実データ（2026-10-11 取得）。*_synthetic.xml だけは合成で、
対象市町村に警報が出ている場合・鳥海山に噴火警報が出ている場合を作ったもの。
"""
from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from app.clients import jma_client as jma
from app.core.settings import Settings
from app.schemas.weather import DayForecast, WarningItem, WeatherContext

FIX = Path(__file__).resolve().parent / "fixtures" / "jma"
DATA = "https://www.data.jma.go.jp/developer/xml/data/"


def _bytes(name: str) -> bytes:
    return (FIX / name).read_bytes()


def _forecast(pref: str) -> list:
    return json.loads(_bytes(f"forecast_{pref}.json"))


# ---------------------------------------------------------------------------
# 予報
# ---------------------------------------------------------------------------


def test_forecast_merges_three_day_area_and_weekly():
    days = jma.parse_forecast(_forecast("050000"), "050000")
    by = {d.date: d for d in days}
    # 夕方の発表: 今日（3日予報）＋ 明日から7日（週間予報）
    assert days[0].date == date(2026, 10, 11) and len(days) == 8
    assert [d.date for d in days] == sorted(by)
    # 3日予報の日は区域（沿岸 050010）の値。文の全角空白は詰める
    assert by[date(2026, 10, 13)].source_area == "050010"
    assert by[date(2026, 10, 13)].weather_text == "晴れ時々くもり"
    # 明日: 降水確率は6時間ごとの最大、最高気温は3日予報の9時の値（秋田）
    assert by[date(2026, 10, 12)].pop == 0
    assert by[date(2026, 10, 12)].temp_max == 24.0
    assert by[date(2026, 10, 12)].pop_periods == {"00–06": 0, "06–12": 0, "12–18": 0, "18–24": 0}
    assert by[date(2026, 10, 12)].temp_min is not None
    # 3日予報の3日目は降水確率が無いので週間予報で補う
    assert by[date(2026, 10, 13)].pop == 20
    # 4日目以降は週間予報（県単位）。文はコードから引く
    d14 = by[date(2026, 10, 14)]
    assert (d14.source_area, d14.weather_code, d14.weather_text, d14.pop, d14.temp_max) == (
        "050000", "203", "くもり時々雨", 70, 20.0,
    )


def test_forecast_yamagata_uses_shonai_and_sakata():
    days = jma.parse_forecast(_forecast("060000"), "060000")
    by = {d.date: d for d in days}
    assert by[date(2026, 10, 12)].source_area == "060030"
    assert by[date(2026, 10, 12)].weather_code == "101"
    assert by[date(2026, 10, 12)].temp_max == 24.0
    assert by[date(2026, 10, 12)].pop_periods == {"00–06": 0, "06–12": 0, "12–18": 0, "18–24": 0}
    assert by[date(2026, 10, 12)].temp_min is not None  # 酒田
    assert by[date(2026, 10, 14)].source_area == "060000"


def test_forecast_tolerates_missing_parts():
    data = _forecast("050000")
    assert jma.parse_forecast(data[:1], "050000")  # 週間予報なし
    assert len(jma.parse_forecast([{}, data[1]], "050000")) == 7  # 3日予報なし（週間の7日分）
    assert jma.parse_forecast([], "050000") == []


def _day(code: str, pop: int | None) -> DayForecast:
    return DayForecast(date=date(2026, 10, 14), weather_code=code, weather_text="", pop=pop,
                       source_area="050000")


@pytest.mark.parametrize(
    ("code", "pop", "rainy"),
    [
        ("300", None, True), ("313", 30, True), ("400", 10, True),  # 雨・雪は降水確率によらず
        ("203", 50, True), ("200", 49, False), ("202", None, False),  # 曇りは50%以上
        ("103", 80, False), ("100", 0, False),  # 晴れは対象外（§5.3）
    ],
)
def test_is_rainy(code, pop, rainy):
    assert jma.is_rainy(_day(code, pop)) is rainy


def test_rain_threshold_splits_cloudy_days_by_rain_in_the_text():
    """50%: 取得した予報で、曇り（200）は40%、曇り一時雨（202）は50%、曇り時々雨（203）は70%（docs/21 §19）。"""
    assert jma.RAIN_POP_CLOUDY == 50
    import json
    from pathlib import Path

    fx = Path(__file__).parent / "fixtures" / "jma"
    for pref in ("050000", "060000"):
        days = jma.parse_forecast(json.loads((fx / f"forecast_{pref}.json").read_text()), pref)
        cloudy = [d for d in days if d.weather_code.startswith("2")]
        assert cloudy
        for d in cloudy:
            assert jma.is_rainy(d) is ("雨" in d.weather_text), (d.date, d.weather_text, d.pop)


def test_is_rainy_none_and_forecast_for():
    assert jma.is_rainy(None) is False
    ctx = WeatherContext(
        forecasts={"050000": jma.parse_forecast(_forecast("050000"), "050000")},
        fetched_at="2026-10-11T19:00:00+09:00",
    )
    assert jma.forecast_for(ctx, "050000", date(2026, 10, 14)).weather_code == "203"
    assert jma.is_rainy(jma.forecast_for(ctx, "050000", date(2026, 10, 14)))
    assert jma.forecast_for(ctx, "050000", date(2026, 10, 18)).source_area == "050000"
    assert jma.forecast_for(ctx, "050000", date(2026, 10, 25)) is None  # 予報の範囲外
    assert jma.forecast_for(ctx, "060000", date(2026, 10, 14)) is None  # 取得できていない県


# ---------------------------------------------------------------------------
# 警報・注意報
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("大雨警報", ("大雨", "warning")),
        ("大雨特別警報", ("大雨", "special")),
        ("暴風雪警報", ("暴風雪", "warning")),
        ("強風注意報", ("強風", "advisory")),
        ("濃霧注意報", ("濃霧", "advisory")),
        ("なだれ注意報", ("なだれ", "advisory")),
        # 2026-05-29 からの新しい名前（レベル付き・危険警報）
        ("レベル４土砂災害危険警報", ("土砂災害", "warning")),
        ("レベル5大雨特別警報", ("大雨", "special")),
        ("レベル3大雨警報", ("大雨", "warning")),
        ("レベル2高潮注意報", ("高潮", "advisory")),
        ("レベル4氾濫危険警報", ("氾濫", "warning")),
        ("解除", None),
    ],
)
def test_classify_warning(name, expected):
    assert jma.classify_warning(name) == expected


def test_real_akita_xml_all_cleared():
    """実データ: 秋田の濃霧注意報の解除。対象市町村には何も出ていない。"""
    assert jma.parse_warnings_xml(_bytes("vpww54_050000.xml"), list(jma.TARGET_MUNICIPALITIES)) == []
    assert jma.parse_warnings_xml(_bytes("vpww54_050000.xml")) == []  # 全市町村でも解除のみ
    assert jma.parse_warnings_xml(_bytes("vpww54_060000.xml")) == []


def test_real_akita_xml_continuing_fog():
    """実データ: 秋田の濃霧注意報が継続中。にかほ・由利本荘は「発表なし」、秋田市は注意報。"""
    xml = _bytes("vpww54_050000_fog.xml")
    assert jma.parse_warnings_xml(xml, ["にかほ市", "由利本荘市"]) == []
    akita = jma.parse_warnings_xml(xml, ["秋田市"])
    assert [(w.kind, w.level, w.name) for w in akita] == [("濃霧", "advisory", "濃霧注意報")]
    assert akita[0].issued_at.isoformat() == "2026-10-11T04:57:00+09:00"


def test_real_xml_with_warning_from_another_office():
    """実データ（東京・小笠原）: 警報と注意報が混在する市町村。"""
    items = jma.parse_warnings_xml(_bytes("vpww54_130000_wave_warning.xml"), ["小笠原村"])
    assert {(w.kind, w.level) for w in items} == {("波浪", "warning"), ("強風", "advisory")}


def test_r06_hazard_specific_xml_has_same_structure():
    """実データ（R06 その他注意報 VPWW61）も同じ解析で読める（解除のみなので空）。"""
    assert jma.parse_warnings_xml(_bytes("vpww61_050000.xml")) == []


def test_synthetic_target_municipalities():
    items = jma.parse_warnings_xml(
        _bytes("warnings_synthetic_akita.xml"), list(jma.TARGET_MUNICIPALITIES)
    )
    got = {(w.municipality, w.kind, w.level) for w in items}
    assert got == {
        ("にかほ市", "土砂災害", "warning"),
        ("にかほ市", "大雨", "warning"),
        ("にかほ市", "雷", "advisory"),
        ("由利本荘市", "暴風雪", "special"),
        ("由利本荘市", "波浪", "advisory"),  # 警報から注意報への切り替えは注意報として残る
    }  # 解除の濃霧注意報と、対象外の秋田市は入らない
    ctx = WeatherContext(warnings=items, fetched_at="2026-10-11T19:00:00+09:00")
    assert {w.kind for w in jma.warnings_for(ctx, "由利本荘市")} == {"暴風雪", "波浪"}
    assert jma.warnings_for(ctx, "遊佐町") == []


def test_feed_picks_latest_h27_per_office():
    entries = jma.parse_feed(_bytes("extra.xml"))
    akita = jma.pick_warning_entry(entries, "秋田地方気象台")
    yamagata = jma.pick_warning_entry(entries, "山形地方気象台")
    assert akita["url"].endswith("20261011005418_0_VPWW54_050000.xml")
    assert yamagata["url"].endswith("20261011010625_0_VPWW54_060000.xml")
    assert jma.pick_warning_entry(entries, "存在しない気象台") is None


# ---------------------------------------------------------------------------
# 火山
# ---------------------------------------------------------------------------


def test_volcano_normal_times_level1():
    """実データ: 鳥海山の配信が無い → レベル1・警報なし。"""
    st = jma.parse_volcano(jma.parse_feed(_bytes("eqvol_l.xml")))
    assert (st.level, st.has_warning, st.headline) == (1, False, None)


def test_volcano_parser_on_real_other_volcanoes():
    entries = jma.parse_feed(_bytes("eqvol_l.xml"))
    sakura = jma.parse_volcano(entries, "桜島")
    assert (sakura.level, sakura.has_warning) == (3, True)
    cleared = jma.parse_volcano(entries, "ベヨネース列岩")  # 警報解除
    assert (cleared.level, cleared.has_warning) == (1, False)


def test_volcano_synthetic_chokai_warning():
    st = jma.parse_volcano(jma.parse_feed(_bytes("eqvol_chokai_synthetic.xml")))
    assert (st.level, st.has_warning) == (2, True)
    assert "鳥海山" in st.headline
    assert st.issued_at.isoformat() == "2026-10-11T08:00:00+09:00"


# ---------------------------------------------------------------------------
# 取得・キャッシュ・失敗の扱い（httpx.MockTransport）
# ---------------------------------------------------------------------------

ROUTES = {
    jma.FORECAST_URL.format(pref="050000"): "forecast_050000.json",
    jma.FORECAST_URL.format(pref="060000"): "forecast_060000.json",
    jma.EXTRA_FEED_URL: "extra.xml",
    jma.EQVOL_FEED_URL: "eqvol_l.xml",
    DATA + "20261011005418_0_VPWW54_050000.xml": "warnings_synthetic_akita.xml",
    DATA + "20261011010625_0_VPWW54_060000.xml": "vpww54_060000.xml",
}


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def clock():
    jma.clear_cache()
    c = Clock()
    jma.set_clock(c)
    yield c
    jma.set_clock(None)
    jma.clear_cache()


def _client(routes=ROUTES, calls=None, fail=()):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if calls is not None:
            calls.append(url)
        if any(f in url for f in fail):
            return httpx.Response(503)
        name = routes.get(url)
        return httpx.Response(200, content=_bytes(name)) if name else httpx.Response(404)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _settings(**kw) -> Settings:
    return Settings(**{"jma_timeout_s": 1.0, **kw})


@pytest.mark.asyncio
async def test_fetch_weather_context_all_ok(clock):
    async with _client() as c:
        ctx = await jma.fetch_weather_context(c, _settings())
    assert (ctx.forecast_ok, ctx.warnings_ok, ctx.volcano_ok) == (True, True, True)
    assert ctx.errors == []
    assert set(ctx.forecasts) == {"050000", "060000"}
    assert len(ctx.forecasts["060000"]) == 8
    assert ctx.forecast_issued["050000"].isoformat() == "2026-10-11T17:00:00+09:00"
    assert {(w.municipality, w.kind) for w in ctx.warnings} >= {("にかほ市", "大雨")}
    assert all(w.municipality in jma.TARGET_MUNICIPALITIES for w in ctx.warnings)
    assert (ctx.volcano.level, ctx.volcano.has_warning) == (1, False)


@pytest.mark.asyncio
async def test_each_part_fails_independently(clock):
    async with _client(fail=("forecast/060000", "eqvol_l")) as c:
        ctx = await jma.fetch_weather_context(c, _settings())
    assert ctx.forecast_ok is False and "050000" in ctx.forecasts  # 秋田は取れている
    assert ctx.warnings_ok is True
    assert ctx.volcano_ok is False and ctx.volcano.level is None  # 不明
    assert any("forecast 060000" in e for e in ctx.errors)
    assert any(e.startswith("volcano") for e in ctx.errors)


@pytest.mark.asyncio
async def test_warnings_fall_back_to_long_feed(clock):
    routes = {**ROUTES, jma.EXTRA_FEED_URL: "eqvol_l.xml", jma.EXTRA_LONG_FEED_URL: "extra.xml"}
    calls: list[str] = []
    async with _client(routes, calls) as c:
        ctx = await jma.fetch_weather_context(c, _settings())
    assert jma.EXTRA_LONG_FEED_URL in calls
    assert ctx.warnings_ok is True and ctx.warnings


@pytest.mark.asyncio
async def test_warnings_missing_office_is_unknown(clock):
    routes = {**ROUTES, jma.EXTRA_FEED_URL: "eqvol_l.xml", jma.EXTRA_LONG_FEED_URL: "eqvol_l.xml"}
    async with _client(routes) as c:
        ctx = await jma.fetch_weather_context(c, _settings())
    assert ctx.warnings_ok is False
    assert any("秋田地方気象台" in e for e in ctx.errors)


@pytest.mark.asyncio
async def test_timeout_is_recorded_not_raised(clock):
    async def slow(request: httpx.Request) -> httpx.Response:
        if "eqvol" in str(request.url):
            await asyncio.sleep(5)
        return httpx.Response(200, content=_bytes(ROUTES.get(str(request.url), "extra.xml")))

    async with httpx.AsyncClient(transport=httpx.MockTransport(slow)) as c:
        ctx = await jma.fetch_weather_context(c, _settings(jma_timeout_s=0.05))
    assert ctx.volcano_ok is False
    assert ctx.forecast_ok is True
    assert any(e.startswith("volcano") for e in ctx.errors)


@pytest.mark.asyncio
async def test_cache_ttl_per_part(clock):
    calls: list[str] = []
    async with _client(calls=calls) as c:
        await jma.fetch_weather_context(c, _settings())
        n = len(calls)
        await jma.fetch_weather_context(c, _settings())
        assert len(calls) == n  # 全部キャッシュから

        clock.t += 301  # 警報（300秒）だけ切れる
        calls.clear()
        await jma.fetch_weather_context(c, _settings())
        assert calls and all("forecast" not in u and "eqvol" not in u for u in calls)

        clock.t += 300  # 計601秒: 予報・火山も切れる
        calls.clear()
        await jma.fetch_weather_context(c, _settings())
        assert any("forecast" in u for u in calls) and any("eqvol" in u for u in calls)


@pytest.mark.asyncio
async def test_failures_are_cached_briefly(clock):
    calls: list[str] = []
    async with _client(calls=calls, fail=("eqvol_l",)) as c:
        await jma.fetch_weather_context(c, _settings())
        calls.clear()
        clock.t += 30
        await jma.fetch_weather_context(c, _settings())
        assert not any("eqvol" in u for u in calls)
        clock.t += 31  # 失敗は60秒で再取得
        await jma.fetch_weather_context(c, _settings())
        assert any("eqvol" in u for u in calls)


@pytest.mark.asyncio
async def test_disabled_returns_unknown_without_network(clock):
    calls: list[str] = []
    async with _client(calls=calls) as c:
        ctx = await jma.fetch_weather_context(c, _settings(jma_enabled=False))
    assert calls == []
    assert (ctx.forecast_ok, ctx.warnings_ok, ctx.volcano_ok) == (False, False, False)
    assert ctx.volcano.level is None


def test_settings_defaults():
    s = Settings()
    assert s.jma_enabled is True
    assert s.jma_timeout_s == 5.0


def test_warning_item_schema_rejects_unknown_level():
    with pytest.raises(ValueError):
        WarningItem(municipality="にかほ市", kind="大雨", level="danger", name="x")


def test_weather_table_covers_every_jma_code():
    """気象庁の天気予報ページの全 118 コードを持つ。抜けるとフォールバックで別の天気になる（206 は「くもり一時雨か雪」）。"""
    from app.clients.jma_client import _WEATHER_TEXT, weather_text_for
    assert len(_WEATHER_TEXT) >= 118
    assert weather_text_for('206') == 'くもり一時雨か雪'
    assert weather_text_for('308') == '雨で暴風を伴う'  # 大雨は 306
    assert weather_text_for('306') == '大雨'
    assert weather_text_for('406') == '風雪強い'  # 大雪は 405
    assert weather_text_for('405') == '大雪'
    for code, text in _WEATHER_TEXT.items():
        assert text and '晴' not in text.replace('晴れ', '') and '曇' not in text, code
