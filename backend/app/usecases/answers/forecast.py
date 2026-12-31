"""会話用の気象庁予報。日付は計画と同じ規則で解く。"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime

from app.clients import jma_client
from app.usecases.answers.answer_cards import add_weather_cards, weather_card
from app.usecases.planning.core.dates import JST, weekend_choices
from app.usecases.planning.read.date_proposals import resolve_date

logger = logging.getLogger(__name__)

WEATHER_QUESTION = re.compile(
    r"天気|予報|降水確率|雨|晴れ|気温|寒い|\b(?:weather|forecast|rain\w*|temperature|cold)\b", re.I
)
PLAN_REQUEST = re.compile(
    r"プラン|計画|企画|旅行|観光|楽しめる|回りたい|行きたい|おすすめ|お勧め|"
    r"\b(?:plan|trip|itinerary|recommend|visit|enjoy)\b",
    re.I,
)


def forecast_question(text: str) -> bool:
    # 「雨なら散策をやめた方がいい？」は予報の質問ではなく、行動・安全の相談。
    advice = re.search(
        r"(?:やめ|変え|中止).*(?:方|ほう)|\bshould (?:we|i) (?:skip|stop|change|cancel|avoid)\b", text, re.I
    )
    # 「日付を8月21日に変えて。雨でもいいよ、外歩きたい」は予報の質問ではなく、直しの頼み（雨の語があるだけで予報の問いにしない）
    wish = re.search(
        r"変えて|替えて|にして|したい|外して|入れて|足して|してください|してほしい|変更して|\b(?:change|make|switch|add|remove)\b",
        text,
        re.I,
    ) and not re.search(r"[?？]|ですか|ますか|でしょうか|かな[。.]?$|\b(?:will|is|are|does|do)\b", text, re.I)
    return bool(WEATHER_QUESTION.search(text) and not PLAN_REQUEST.search(text) and not advice and not wish)


_PREF_OFFICE = {"050000": "秋田地方気象台", "060000": "山形地方気象台"}


def _today_warnings(ctx, pref: str) -> list[str]:
    """いま出ている警報・注意報の名前（その県の対象の市町村）。今日の天気カードにだけ添える。"""
    munis = {m for m, office in jma_client.TARGET_MUNICIPALITIES.items() if office == _PREF_OFFICE.get(pref)}
    names: list[str] = []
    for w in getattr(ctx, "warnings", None) or []:
        if w.municipality in munis and w.name not in names:
            names.append(w.name)
    return names


def _forecast_prefs(requested: str, en: bool) -> list[tuple[str, str]]:
    """聞かれた地名から、予報を答える地域（県のコードと表示名）を選ぶ。地名が無ければ両方。"""
    prefs = []
    if re.search(r"象潟|にかほ|由利本荘|矢島|秋田|kisakata|nikaho|yurihonjo|yashima|akita", requested, re.I):
        prefs.append(("050000", "Akita coast" if en else "秋田県沿岸"))
    if re.search(r"遊佐|酒田|吹浦|庄内|y[uū]za|sakata|fukura|shonai", requested, re.I):
        prefs.append(("060000", "Shonai, Yamagata" if en else "山形県庄内"))
    prefs = prefs or [
        ("050000", "Akita coast" if en else "秋田県沿岸"),
        ("060000", "Shonai, Yamagata" if en else "山形県庄内"),
    ]
    return prefs


def _unavailable_forecast(label: str, forecasts: list, today: date, en: bool) -> dict:
    """その日の予報がまだ出ていないときの、地域ごとの結果を組む。"""
    horizon = max(0, (max(f.date for f in forecasts) - today).days)
    return {
        "area": label,
        "status": "unavailable",
        "message": f"The forecast for that date is not available (JMA forecasts extend {horizon} days ahead)."
        if en
        else f"その日の予報はまだ出ていません（気象庁の予報は{horizon}日先まで）。",
    }


async def forecast_result(when, area, turn, settings, *, _day=None):
    today = (turn.now or datetime.now(JST)).date()
    text = turn.user_text or when
    weekend = weekend_choices(text, today) if _day is None else []
    if weekend:
        if turn.weather is None:
            try:
                turn.weather = await jma_client.fetch_weather_context(settings=settings)
            except Exception as exc:  # noqa: BLE001 - 週末予報が取れなければ記録して続ける
                logger.warning("週末予報の取得に失敗: %s", type(exc).__name__)
        days = [await forecast_result(d.isoformat(), area, turn, settings, _day=d) for d in weekend]
        return {
            "days": days,
            "answer_instruction": "土曜・日曜の両方について、取得できた予報だけを発表時刻付きで短く答える。未発表の日も明示する。",
        }
    day = _day or resolve_date(when.lower(), text.lower(), today)
    if day is None and re.search(r"その日|当日|\b(?:that|same) day\b", text, re.I):
        shown = turn.plan_payload
        if shown is not None and shown.status == "ok":
            day = shown.date
    en = turn.lang == "en"
    if day is None:
        return {"status": "need_date", "message": "Which date?" if en else "いつの天気を知りたいですか？"}
    try:
        ctx = turn.weather if turn.weather is not None else await jma_client.fetch_weather_context(settings=settings)
    except Exception as exc:  # noqa: BLE001 - 取得不能時に予報値を補わない
        logger.warning("予報の取得に失敗: %s", type(exc).__name__)
        ctx = None
    requested = area or text
    prefs = _forecast_prefs(requested, en)
    results, cards = [], []
    for pref, label in prefs:
        forecasts = ctx.forecasts.get(pref, []) if ctx else []
        if not forecasts:
            results.append(
                {
                    "area": label,
                    "status": "error",
                    "message": "The forecast could not be retrieved right now."
                    if en
                    else "いま予報を取得できませんでした。",
                }
            )
            continue
        forecast = next((f for f in forecasts if f.date == day and day >= today), None)
        if forecast is None:
            results.append(_unavailable_forecast(label, forecasts, today, en))
            continue
        issued = ctx.forecast_issued.get(pref)
        source = "Japan Meteorological Agency weather forecast" if en else "気象庁の天気予報"
        if issued:
            issued = issued.astimezone(JST)
            source += (
                f" (issued {issued:%Y-%m-%d %H:%M} JST)"
                if en
                else f"（{issued.month}月{issued.day}日{issued.hour}時発表）"
            )
        results.append(
            {
                "area": label,
                "status": "ok",
                **forecast.model_dump(mode="json"),
                "issued_at": issued.isoformat() if issued else None,
                "source": source,
            }
        )
        cards.append(
            weather_card(
                day.isoformat(),
                label,
                forecast.model_dump(mode="json"),
                issued,
                _today_warnings(ctx, pref) if day == today else [],
            )
        )
    add_weather_cards(turn, cards)
    result = {
        "date": day.isoformat(),
        "areas": results,
        "answer_instruction": "Answer in 1–3 sentences in the question language, using only these forecast values; include issue time. Report pop_periods with JST time bands when present, otherwise daily pop. Never invent missing values.",
    }
    if re.search(r"山(?!形)|登山|summit|mountain|climb|hiking|(?:mt\.?|mount)\s*chokai", text, re.I):
        result["mountain_note"] = (
            "Weather near the summit of Mount Chokai differs from this ground-level forecast."
            if en
            else "鳥海山の山頂付近の天気は、この地上の予報とは異なります。"
        )
    return result
