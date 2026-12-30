"""質問の答えの下に置くカード（天気と、本文に出た体験）。

カードは本文の補助。作れない・データが欠けるときは何も返さない。値は気象庁の予報とナレッジから写すだけで、文は生成しない。
"""

from __future__ import annotations

import logging
import re
from datetime import date as Date
from datetime import timedelta

logger = logging.getLogger(__name__)

MAX_WEATHER_CARDS = 3
MAX_ACTIVITY_CARDS = 2
# 計画に使えない状態の体験はカードにしない（「プランに入れる」が成り立たない）
_NO_CARD_STATUS = {"suspended"}


def weather_card(day: str, area: str, forecast: dict, issued, warnings: list[str]) -> dict | None:
    """get_forecast の ok の1件 → 天気カード。天気の語が無ければ作らない。"""
    text = (forecast.get("weather_text") or "").strip()
    if not text:
        return None
    pops = []
    for band, pop in sorted((forecast.get("pop_periods") or {}).items()):
        m = re.match(r"(\d{1,2})\D+(\d{1,2})$", band)
        if m and isinstance(pop, int):
            pops.append({"from": int(m[1]), "to": int(m[2]), "pop": pop})
    return {
        "kind": "weather",
        "date": day,
        "area": area,
        "weather": text,
        "weather_code": forecast.get("weather_code"),
        "pops": pops[-4:],
        "pop": forecast.get("pop"),
        "temp_max": forecast.get("temp_max"),
        "temp_min": forecast.get("temp_min"),
        "warnings": warnings[:3],
        "issued_at": issued.isoformat() if issued else None,
    }


def add_weather_cards(turn, cards: list[dict]) -> None:
    """ターンに天気カードを積む。同じ日・地域は1枚、合わせて MAX_WEATHER_CARDS 枚まで。"""
    store = getattr(turn, "cards", None)
    if store is None:
        return
    for card in cards:
        if card is None or sum(c["kind"] == "weather" for c in store) >= MAX_WEATHER_CARDS:
            continue
        if any(c["kind"] == "weather" and c["date"] == card["date"] and c["area"] == card["area"] for c in store):
            continue
        store.append(card)


def _overlaps(w: dict, first: Date, last: Date) -> bool:
    """窓が first〜last に掛かるか。日付つきの窓は実際の日付で、例年の窓（月日だけ）は月日で見る。"""
    start, end = str(w.get("start", "")), str(w.get("end", ""))
    if len(start) == 10 and len(end) == 10:
        return Date.fromisoformat(start) <= last and first <= Date.fromisoformat(end)
    try:
        (sm, sd), (em, ed) = (int(start[:2]), int(start[3:])), (int(end[:2]), int(end[3:]))
    except ValueError:
        return False
    days = [first + timedelta(n) for n in range((last - first).days + 1)]
    return any(
        ((sm, sd) <= (d.month, d.day) <= (em, ed))
        if (sm, sd) <= (em, ed)
        else ((d.month, d.day) >= (sm, sd) or (d.month, d.day) <= (em, ed))
        for d in days
    )


def _season(act, lang: str, during: tuple[Date, Date] | None = None) -> str | None:
    """体験の期間（例年の窓・年度の窓）。通年（350日以上）は書かない。

    during（聞かれた期間）があれば、それに掛かる窓だけ。日付つきの窓があればそれを使い、例年の窓は使わない。
    """
    windows = act.raw.get("open_windows") or []
    if during is not None:
        dated = [w for w in windows if len(str(w.get("start", ""))) == 10 and _overlaps(w, *during)]
        windows = (
            dated or [w for w in windows if len(str(w.get("start", ""))) != 10 and _overlaps(w, *during)] or windows
        )
    out = []
    for w in windows:
        s, e = str(w.get("start", ""))[-5:], str(w.get("end", ""))[-5:]
        if not (re.fullmatch(r"\d\d-\d\d", s) and re.fullmatch(r"\d\d-\d\d", e)):
            continue
        sm, sd, em, ed = int(s[:2]), int(s[3:]), int(e[:2]), int(e[3:])
        try:
            length = (Date(2001, em, ed) - Date(2001, sm, sd)).days % 365 + 1
        # 存在しない日付の期間は数えずに飛ばす
        except ValueError:
            continue
        if length >= 350:
            return None
        if lang == "en":
            months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
            label = f"{months[sm - 1]} {sd}" + ("" if (sm, sd) == (em, ed) else f" – {months[em - 1]} {ed}")
        else:
            label = f"{sm}月{sd}日" + ("" if (sm, sd) == (em, ed) else f"〜{em}月{ed}日")
        if label not in out:
            out.append(label)
    return (", " if lang == "en" else "・").join(out[:2]) or None


def _line(act, data, lang: str) -> str | None:
    """ひとこと：体験の1行（experience_tags の lines）。無ければ要約の最初の1文。"""
    text = (data.experience_lines.get(act.id) or {}).get(lang) or (act.raw.get("summary") or {}).get(lang) or ""
    m = re.match(r"[^。!?！？]+?(?:[。!?！？]|\.(?=\s|$))|[^。!?！？]+$", text.strip())
    return m[0].strip() if m else None


def activity_card(act, data, lang: str, during: tuple[Date, Date] | None = None) -> dict:
    from app.usecases.planning.core.plan_context import tag_label
    from app.usecases.planning.core.turn_args import EditSpec
    from app.usecases.planning.write.render import MAPS_URL, source_links
    from app.usecases.planning.write.render_reason import duration_label

    site = data.sites.get(act.first_site) if act.site_ids else None
    area = None
    if site is not None:
        area = data.areas.get(site.area) if lang == "ja" else site.display_name("en")
    return {
        "kind": "activity",
        "activity_id": act.id,
        "title": act.name(lang),
        "line": _line(act, data, lang),
        "season": _season(act, lang, during),
        "area": area or None,
        "duration_label": duration_label(act, lang) or None,
        "interest_label": tag_label(data, act.primary_tag, lang) or None,
        "point": {"lat": site.lat, "lon": site.lon, "label": site.display_name(lang)} if site else None,
        "maps_url": MAPS_URL.format(lat=site.lat, lon=site.lon) if site else None,
        "links": [link.model_dump() for link in source_links(act)],
        "action": {"kind": "edit", "value": EditSpec(op="add", target=act.id).dumps()},
    }


def _in_season(act, day: Date, last: Date | None = None, *, known: bool = False) -> bool:
    """訪問日（未定なら今日）に営業期間の中か。day〜last（月の質問）なら、その間の1日でも中ならよい。

    プランの候補側の判定（season_check）と期限（valid_until）をそのまま使う。known=True は、期間が資料で
    確かめられた体験だけ（期間が読めない "unknown" は、カードでは外さないが、見どころの一覧には入れない）。
    """
    from app.usecases.planning.core.gates import season_check

    days = [day + timedelta(n) for n in range(((last or day) - day).days + 1)]
    return any(
        (not act.valid_until or act.valid_until >= d.isoformat())
        and (season_check(act, d)[0] in ("ok", "edge", "typical_short") if known else _may_run(act, d))
        for d in days
    )


def _may_run(act, d: Date) -> bool:
    """期間外と分かっていない日か。日付つきの窓（8月29日だけの催し）が別の年を指す日は「不明」になるが、
    その催しの月日と離れた日（冬の質問に夏の催し）は期間外として扱う。"""
    from app.usecases.planning.core.gates import season_check

    status = season_check(act, d)[0]
    if status != "unknown":
        return status != "out"
    spans = [
        (str(w["start"])[-5:], str(w["end"])[-5:])
        for w in act.raw.get("open_windows") or []
        if len(str(w.get("start", ""))) == 10
    ]
    md = d.strftime("%m-%d")
    return not spans or any(s <= md <= e if s <= e else md >= s or md <= e for s, e in spans)


def activity_cards(
    text: str, shown, lang: str, data, day: Date | None = None, last: Date | None = None, plan_day: Date | None = None
) -> list[dict]:
    """本文に名指しされた体験（体験名・別名・場所名）。表示中のプランの体験と、訪問日に期間外の体験は除く。

    plan_day（プランの訪問日）があり、その日に入れられない体験は、カードは出すが「プランに入れる」を付けない。
    """
    from app.usecases.planning.read.edit_parse import mentioned_activities

    placed = {s.activity_id for s in (shown.slots if shown is not None else []) if s.activity_id}
    out, sites = [], set()
    for aid in mentioned_activities(text or "", data):
        act = data.activities.get(aid)
        if act is None or aid in placed or act.status in _NO_CARD_STATUS:
            continue
        if day is not None and not _in_season(
            act, day, last
        ):  # 12月に7〜8月だけの海水浴場を「プランに入れる」付きで出さない
            continue
        site = act.first_site if act.site_ids else aid
        if site in sites:  # 同じ場所の体験は1枚（場所のカード）
            continue
        sites.add(site)
        card = activity_card(act, data, lang, (day, last or day) if day is not None else None)
        if plan_day is not None and not _in_season(act, plan_day):
            card["action"] = None
        out.append(card)
        if len(out) >= MAX_ACTIVITY_CARDS:
            break
    return out


def _plan_day(turn, shown) -> Date | None:
    """プランの訪問日（表示中のプラン、無ければ会話で決めた日）。決まっていなければ None。"""
    raw = getattr(shown, "date", None)
    if raw:
        try:
            return Date.fromisoformat(str(raw))
        # 日付として読めなければ、会話で決めた日へ進む
        except ValueError:
            pass
    state = getattr(turn, "plan_state", None)
    return state.conditions.visit_date.value if state is not None else None


def _card_days(turn, shown) -> tuple[Date, Date]:
    """カードの季節判定の日（最初・最後）：発話の日付・月、表示中のプランの訪問日、会話の訪問日、無ければ今日。"""
    from datetime import datetime

    from app.usecases.planning.core.dates import JST, question_period

    today = (getattr(turn, "now", None) or datetime.now(JST)).astimezone(JST).date()
    text = getattr(turn, "user_text", "") or ""
    # 発話の日付・月が先（「来年の8月3日に行く予定です。象潟海水浴場は？」「10月の見どころは？」は、プランの日が冬でもその日・月で見る）
    from app.usecases.planning.read.date_proposals import resolve_date

    day = resolve_date(None, text, today)
    if day is not None:
        return day, day
    period = question_period(text, today)
    if period:
        return period.start, period.end
    visit = _plan_day(turn, shown)  # 発話に日が無ければ、表示中のプラン・会話で決めた訪問日（プランの前でも）
    return (visit, visit) if visit is not None else (today, today)


# プランそのものへの質問（帰着の時刻・全部の費用・移動の合計）。体験の名前を挙げていなければ、知識のカードは付けない
_ASKS_ABOUT_THE_PLAN = re.compile(
    r"プランを(?:もう一度|もう1度)?(?:見せて|教えて|見たい|表示して)|\b(?:show|display)\s+(?:me\s+)?(?:the\s+|my\s+)?(?:current\s+)?plan\b"
    r"|何時(?:に|ごろ|頃)?(?:帰|着|終|出)|帰(?:れる|り|着|宅)|全部で|合計|総額|いくら(?:かかる|になる)|費用|予算"
    r"|\bwhat time\b.*\b(?:back|home|return|finish|end|leave)\b|\bwhen\b.*\b(?:back|home|finish|done)\b|\bhow much\b.*\b(?:total|all|altogether)\b|\btotal (?:cost|price)\b",
    re.I,
)


def _asks_about_the_plan(text: str, shown, data) -> bool:
    from app.usecases.planning.read.edit_parse import mentioned_activities

    return (
        shown is not None
        and getattr(shown, "status", "") == "ok"
        and bool(_ASKS_ABOUT_THE_PLAN.search(text))
        and not mentioned_activities(text, data)
    )


def turn_cards(turn, text: str, shown, lang: str, *, planned: bool, settings=None) -> list[dict]:
    """ターンの終わりのカード。天気は get_forecast の値、体験はプランを組まなかった（質問の）ターンだけ。"""
    cards = list(getattr(turn, "cards", None) or [])
    if planned or cards:
        return cards  # 天気の答えに体験を重ねない（1枚を静かに）
    try:
        from app.catalog.activity_store import get_planning_data

        if _asks_about_the_plan(getattr(turn, "user_text", "") or "", shown, get_planning_data(settings)):
            return []  # プランの時刻・費用への答えに、プランに無い体験のカードを付けない
        return activity_cards(
            text, shown, lang, get_planning_data(settings), *_card_days(turn, shown), plan_day=_plan_day(turn, shown)
        )
    except Exception:  # カードが作れなければ文だけ
        logger.exception("answer cards: activity cards failed")
        return []


MAX_SEASON_ROWS = 8
# 一覧の各体験の屋内・屋外（データの indoor_outdoor）。LLM が屋外を「屋内」と言わないための材料
_SETTING = {
    "ja": {"indoor": "屋内", "outdoor": "屋外", "mixed": "屋内外"},
    "en": {"indoor": "indoors", "outdoor": "outdoors", "mixed": "indoors and outdoors"},
}
# 「何ができる・何が見られる」の問い（「7月の乗合タクシーの料金は？」のような諸元の問いには一覧を付けない）
_ASKS_WHAT_TO_DO = re.compile(
    r"見どころ|見所|おすすめ|オススメ|できる|できます|楽しめ|見られ|見れ|体験|何が|何を|何か|過ごし|行くなら|行くと"
    r"|highlights?|\bgood\b|things to do|to do\b|what (?:can|should|is there)|to see|worth|special|\bbest\b|recommend|enjoy",
    re.I,
)


def season_hint(text: str, today: Date, data, lang: str) -> dict | None:
    """「10月の見どころは？」に渡す、その時期に実施できる体験（資料の期間つき）。月・期間が読めない問いと、体験名を挙げた問いは None。

    季節の判定は計画と同じ（season_check・valid_until）。見ごろのタグがある体験、期間の限られた体験を先に並べる。
    """
    from app.usecases.planning.core.dates import question_period
    from app.usecases.planning.core.scoring import SEASON_RANGES, days_to_range
    from app.usecases.planning.read.edit_parse import mentioned_activities

    period = question_period(text, today)
    if period is None or not _ASKS_WHAT_TO_DO.search(text) or mentioned_activities(text, data):
        return None
    days = [period.start + timedelta(n) for n in range((period.end - period.start).days + 1)]
    rows = []
    for act in data.activities.values():
        if (
            act.status in _NO_CARD_STATUS
            or act.confidence != "confirmed"
            or not _in_season(act, period.start, period.end, known=True)
        ):
            continue
        peak = any(
            days_to_range(d, *SEASON_RANGES[t]) == 0 for t in act.season_tags if t in SEASON_RANGES for d in days
        )
        window = _season(act, lang, (period.start, period.end))
        rows.append(
            (
                not peak,
                window is None,
                act.id,
                {
                    "name": act.name(lang),
                    "period": window or ("all year" if lang == "en" else "通年"),
                    "setting": _SETTING[lang].get(act.indoor_outdoor, ""),
                },
            )
        )
    rows.sort(key=lambda r: r[:3])
    return {
        "when": period.label,
        "experiences": [r[3] for r in rows[:MAX_SEASON_ROWS]],
        "more": max(0, len(rows) - MAX_SEASON_ROWS),
        "note": (
            "Typical periods and indoors/outdoors (setting) from the materials. Do not list others. Call only 'indoors' ones indoor."
            if lang == "en"
            else "資料の例年の期間と屋内外（setting）。ここに無い体験は挙げない。屋内と言えるのは setting が屋内のものだけ"
        ),
    }
