"""画面の「考えたこと」（meta.thought）に出す短い要約を、記録にある材料だけで作る（LLM・入出力なし）。"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable

from app.catalog.activity_store import PlanningData
from app.schemas.plan import PlanPayload, PlanTraceRow
from app.usecases.i18n import t
from app.usecases.planning.apply import preferences
from app.usecases.planning.core import plan_view
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.gates import evening_ok
from app.usecases.planning.core.origin import same_point, state_origin_label
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import rain_basis

_JAPANESE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# 考えの文を足す関数：（日本語の言い方の候補, 英語の言い方の候補）
_Add = Callable[[list[str], list[str]], None]


def _writer(payload, lang, avoid):
    raw = (
        (str(payload.date), payload.area.id if payload.area else "", [s.activity_id for s in payload.slots])
        if payload
        else ()
    )
    seed = int.from_bytes(hashlib.sha256(json.dumps(raw).encode()).digest()[:4], "big")
    rows = []

    def add(ja, en):
        choices = en if lang == "en" else ja
        for offset in range(len(choices)):
            sentence = choices[(seed + offset) % len(choices)]
            if lang == "en" and _JAPANESE.search(sentence):
                continue
            if not avoid or sentence not in avoid:
                rows.append(sentence)
                return
        # 同じ事実しかない場合にも、直前と同じ文は繰り返さない。

    return rows, add


def _why_ja(why, past=False):
    """理由の節を「〜なので／〜だったので」につなぐ（「予約が必要です」→「予約が必要なので」）。"""
    if why.endswith("です"):
        return why.removesuffix("です") + ("だったので" if past else "なので")
    return why + "ので"


def _why_en(why):
    # 文頭の大文字（"Rain is forecast…"）を節の中では小文字に。体験名で始まる理由（"Horse Riding…"）はそのまま
    first = why.split(" ", 1)[0]
    return (
        why[:1].lower() + why[1:]
        if first in ("Rain", "There", "Around", "Last", "Walking", "Whether", "Since")
        else why
    )


def _day(p, lang):
    if not p.date:
        return "the visit" if lang == "en" else "訪問日"
    d = p.date
    return f"{_MONTHS[d.month - 1]} {d.day}" if lang == "en" else f"{d.month}月{d.day}日"


def _forecast_category(p):
    """予報の語（晴れ・くもり・雨・雪）。チャットの受け止め・シートの forecastLabel と同じ元（weather.text の先頭）。"""
    match = re.match(r"\s*(晴れ?|くもり|曇り?|雨|雪)", p.weather.text or "")
    if not match:
        return None
    word = match[1]
    return "晴れ" if word.startswith("晴") else "くもり" if word.startswith("曇") else word


def _weather(p, lang, add):
    day = _day(p, lang)
    category = _forecast_category(p) if p.weather.available else None
    if p.mode == "rain" and rain_basis(p) == "likely":
        add(
            [
                f"{day}は降水確率が高く雨になりそうだったので、屋内と短い散策を優先しました。",
                f"雨になりそうなので、{day}は屋内と短い散策を軸に組みました。",
            ],
            [
                f"I prioritized indoor visits and short walks because rain looked likely for {day}.",
                f"With rain looking likely on {day}, I built the day around indoor visits and short walks.",
            ],
        )
    elif p.mode == "rain" and rain_basis(p) == "snow":
        add(
            [
                f"{day}は雪の予報だったので、屋内と短い散策を優先しました。",
                f"雪の予報に合わせ、{day}は屋内と短い散策を軸に組みました。",
            ],
            [
                f"I prioritized indoor visits and short walks because snow was forecast for {day}.",
                f"With snow forecast for {day}, I built the day around indoor visits and short walks.",
            ],
        )
    elif p.mode == "rain" and rain_basis(p) == "asked":
        add(
            [
                f"ご希望に合わせて、{day}は屋内と短い散策を優先しました。",
                f"ご希望どおり、{day}は屋内と短い散策を軸に組みました。",
            ],
            [
                f"As you asked, I prioritized indoor visits and short walks for {day}.",
                f"As you asked, I built {day} around indoor visits and short walks.",
            ],
        )
    elif p.mode == "rain":
        add(
            [
                f"{day}は雨の予報だったので、屋内と短い散策を優先しました。",
                f"雨の予報に合わせ、{day}は屋内と短い散策を軸に組みました。",
            ],
            [
                f"I prioritized indoor visits and short walks because rain was forecast for {day}.",
                f"With rain forecast for {day}, I built the day around indoor visits and short walks.",
            ],
        )
    elif p.weather.available and category in ("晴れ", "くもり", "雪"):
        word_en = {"晴れ": "clear skies", "くもり": "cloudy skies", "雪": "snow"}[category]
        add(
            [
                f"{day}は{category}の予報なので、その天気に合わせて行程を考えました。",
                f"{category}の予報に合わせ、{day}の行程を考えました。",
            ],
            [
                f"I planned the itinerary around the forecast of {word_en} for {day}.",
                f"With {word_en} forecast for {day}, I considered the itinerary for those conditions.",
            ],
        )
    elif p.weather.available:
        add(
            [f"{day}の予報に合わせて行程を考えました。", f"予報を見ながら、{day}の行程を考えました。"],
            [
                f"I planned the itinerary around the forecast for {day}.",
                f"I considered the itinerary with the forecast for {day} in mind.",
            ],
        )
    else:
        add(
            [
                f"{day}の予報はまだ出ていないので、晴れの前提で組みました。",
                f"まだ予報がないため、{day}は晴れを前提に考えました。",
            ],
            [
                f"Without a forecast for {day} yet, I planned on the assumption of fair weather.",
                f"I assumed fair weather when planning {day}, since no forecast was available yet.",
            ],
        )


def _edit_applied(
    p: PlanPayload, previous: PlanPayload | None, data: PlanningData, lang: str, add: _Add, button: bool
) -> None:
    """直しが通ったときの考えの文を足す（変えた体験・帰着時刻）。"""
    h = p.plan_state.history[-1]
    op = (h.target or "").partition(":")[0]
    intent = {
        "add": ("体験を入れる", "include the experience"),
        "add_one": ("寄り道を増やす", "add a stop"),
        "remove": ("体験を外す", "remove the experience"),
        "move": ("時間帯を変える", "change the timing"),
        "extend": ("日の終わりを延ばす", "extend the day"),
        "shorten": ("早く帰る", "finish earlier"),
        "replace": ("体験を入れ替える", "change the experiences"),
        "keep": ("希望の体験を残す", "keep the requested experiences"),
    }.get(op, ("希望に合わせる", "follow the request"))
    if previous:
        # change_note と同じ文は使わず、差分を目的に続ける。
        before, after = plan_view.activities(previous), plan_view.activities(p)
        added = [x for a, x in after.items() if a not in before]
        moved = [x for a, x in after.items() if a in before and x.start != before[a].start]
        removed = [x for a, x in before.items() if a not in after]
        changes = [f"{plan_view.title(x, data, lang)}を{plan_view.period(x, lang)}に配置" for x in moved + added]
        changes += [f"{plan_view.title(x, data, lang)}を行程から除外" for x in removed]
        en_changes = [
            f"placed {plan_view.title(x, data, lang)} in the {plan_view.period(x, lang)}" for x in moved + added
        ]
        en_changes += [f"left {plan_view.title(x, data, lang)} out of the itinerary" for x in removed]
        if changes:
            ja, en = "し、".join(changes), " and ".join(en_changes)
            if button:  # ボタンの操作には希望の文が無い。「◯◯という希望を受けて」と言わない
                add(
                    [f"選んだ操作に合わせて、{ja}しました。", f"{ja}しました。"],
                    [f"Following the option you chose, I {en}.", f"I {en}."],
                )
            else:
                add(
                    [f"{intent[0]}ため、{ja}しました。", f"{intent[0]}という希望を受けて、{ja}しました。"],
                    [f"To {intent[1]}, I {en}.", f"I {en} to {intent[1]}."],
                )
    if previous is None or not (changes if previous else []):
        add(
            ["希望を反映するため、行程を組み直しました。", "依頼に合わせて、成立する行程を選び直しました。"],
            [
                "I rebuilt the itinerary to accommodate the request.",
                "I selected a feasible itinerary in response to the request.",
            ],
        )
    if p.return_leg:
        tm = p.return_leg.time
        add(
            [f"この組み方で帰着は{tm}になりました。", f"帰着は{tm}になる組み方を選びました。"],
            [f"The resulting return time was {tm}.", f"I arranged a return at {tm}."],
        )
    if p.status == "ok" and not p.return_leg:
        add(
            ["この条件で成立する行程を選びました。", "希望を反映できる組み方を残しました。"],
            [
                "I selected an itinerary that worked within these conditions.",
                "I kept the arrangement that accommodated the request.",
            ],
        )


def _edit_offered(detail, add: _Add) -> None:
    """直しの代わりに案を出したときの考えの文を足す。"""
    # 「このままで」は案ではないので数えない。案は「延ばす」案・「◯◯に替える」案の形で言う
    options = [o for o in detail.get("options", []) if o not in ("このままで", "Keep as is")]
    names = "」と「".join(options)
    # 実際に残った案の種類だけを言う（試していない案は作らない）。
    if detail.get("reason") == "already":
        add(
            [
                (
                    f"すでに行程にある体験だったので、「{names}」の案を試して残しました。"
                    if names
                    else "すでに行程にある体験でした。"
                ),
                (
                    f"今の行程にある体験だったため、「{names}」を案にしました。"
                    if names
                    else "今の行程にある体験だと確かめました。"
                ),
            ],
            [
                "I found that the experience was already included and kept the available choices.",
                "Since the experience was already in the itinerary, I prepared the available choices.",
            ],
        )
    else:
        add(
            [
                f"今の条件では入らなかったので、試し組みで成り立った「{names}」の案だけを残しました。",
                f"そのままでは入らないため、組み直して確かめた「{names}」を案にしました。",
            ],
            [
                "I tried the request within the current conditions and kept only the feasible alternatives.",
                "Since the request did not fit as it stood, I retained the alternatives that worked.",
            ],
        )
    add(
        ["次にどの案にするかを伺う形にしました。", "案を選んでいただけるようにしました。"],
        ["I then prepared a choice of alternatives.", "I left the next choice for you to make."],
    )


def _edit_failed(detail, add: _Add) -> None:
    """直しが入らなかったときの考えの文を足す。"""
    reason = {
        "time_window": ("時間", "the available time"),
        "season": ("季節", "the season"),
        "rain": ("雨", "rain"),
        "closed": ("休業・営業時間", "opening hours"),
        "travel": ("移動", "travel time"),
        "not_found": ("体験を特定できないこと", "the unidentified experience"),
        "already": ("すでに含まれていること", "the experience already being included"),
    }.get(detail.get("reason"), ("今の条件", "the current conditions"))
    add(
        [
            f"試しましたが、{reason[0]}の都合で入りませんでした。",
            f"{reason[0]}の制約があり、試した組み方では入りませんでした。",
        ],
        [
            f"I tried, but the request did not fit because of {reason[1]}.",
            f"I could not fit the request within the constraints of {reason[1]}.",
        ],
    )
    add(
        ["成立する変更は残せませんでした。", "今の行程を保つことにしました。"],
        ["I could not retain a feasible change.", "I kept the existing itinerary."],
    )


def _edit(p, previous, data, lang, add, button=False):
    h = p.plan_state.history[-1]
    try:
        detail = json.loads(h.change or "{}")
    except ValueError:
        detail = {}
    status = detail.get("status", h.reason)
    if status == "applied":
        _edit_applied(p, previous, data, lang, add, button)
    elif status == "offered":
        _edit_offered(detail, add)
    else:
        _edit_failed(detail, add)


def _ok_opening(p: PlanPayload, previous: PlanPayload | None, data: PlanningData, lang: str, add: _Add) -> None:
    """体験を入れたプランの考えの前半：問いの理由・天気・帰りの行き先・季節外で外した体験。"""
    if p.first_ok or previous is None or previous.status != "ok":
        from app.usecases.planning.write.situational import answered_topics

        for why, topic in answered_topics(p.plan_state)[:2]:
            add([f"{_why_ja(why, past=True)}、{topic}を伺いました。"], [f"Since {_why_en(why)}, I asked {topic}."])
    _weather(p, lang, add)
    if p.return_leg and p.plan_state.destination and not same_point(p.plan_state.destination, p.plan_state.origin):
        label = p.return_leg.label
        add(
            [f"帰りは{label}までにして、終わりの時刻を合わせました。"],
            [f"I set the return destination to {label} and adjusted the finishing time."],
        )
    excluded = [plan_view.title(x, data, lang) for x in p.excluded if "SEASON" in x.reason.rule_id][:2]
    if excluded:
        names = (", " if lang == "en" else "と").join(excluded)
        add(
            [f"この時期は{names}が季節外なので外しました。", f"{names}は季節が合わないため、候補から外しました。"],
            [
                f"I left out {names} because " + ("they were" if len(excluded) > 1 else "it was") + " out of season.",
                f"Because of the season, I excluded {names}.",
            ],
        )


def _ok_focus(p: PlanPayload, data: PlanningData, lang: str, add: _Add) -> None:
    """中心の体験・希望・テーマ・夕方に回した体験。"""
    # engine は体験カードで選んだ体験を plan_state.pinned に移して focus を空にする。ピン留め（履歴の pin）で固定した体験は含めない
    chosen = set(p.plan_state.pinned.values()) - {h.target for h in p.plan_state.history if h.kind == "pin"}
    focus = next(
        (s for s in p.slots if s.activity_id and (s.activity_id == p.plan_state.focus or s.activity_id in chosen)), None
    )
    values = (" and " if lang == "en" else "・").join(t(f"value.wish.{v}", lang) for v in p.plan_state.chosen_values)
    center = plan_view.title(focus, data, lang) if focus else None
    theme_text = p.theme.text if (p.theme and not focus) else None
    if values and not center:
        add(
            [f"{values}という希望を大事にして組みました。", f"{values}とのことだったので、その希望を軸にしました。"],
            [
                f"I planned the day around your wish to {values}.",
                f"I used your wish to {values} to guide the itinerary.",
            ],
        )
    if center:
        add(
            [
                f"{values}という希望から、{center}を中心にしました。" if values else f"{center}を中心に組みました。",
                f"{center}を軸に、希望に合う行程を考えました。",
            ],
            [
                f"I built the day around {center}" + (f" to {values}." if values else "."),
                f"I used {center} as the focus of the itinerary.",
            ],
        )
    elif theme_text:
        add(
            [f"テーマは「{theme_text}」です。", f"「{theme_text}」を軸に行程を考えました。"],
            [f'The theme I chose is "{theme_text}".', f'I shaped the itinerary around the theme "{theme_text}".'],
        )
    if p.date:
        from datetime import datetime

        ctx = PlanContext.build(data, p.plan_state, datetime.combine(p.date, datetime.min.time(), JST), None)
        evening = next(
            (
                s
                for s in p.slots
                if s.after_sunset
                and s.activity_id in data.activities
                and evening_ok(
                    data.activities[s.activity_id], ctx, plan_view.minutes(s.start), plan_view.minutes(s.end)
                )
            ),
            None,
        )
        if evening:
            name = plan_view.title(evening, data, lang)
            add(
                [
                    f"{name}は夜も営業しているので夕方に回しました。",
                    f"夕方にも営業している{name}を、遅い時間に配置しました。",
                ],
                [
                    f"I placed {name} later because its opening hours covered the evening visit.",
                    f"Since its opening hours allowed it, I scheduled {name} in the evening.",
                ],
            )


def _ok_details(p: PlanPayload, data: PlanningData, lang: str, add: _Add, rows: list[str]) -> None:
    """お昼・出発地からの移動と、文が足りないときの補い。rows は今までに足した文。"""
    lunch = next((s.lunch for s in p.slots if s.lunch), None)
    if lunch and (lunch.packed or lunch.name):
        name = lunch.name
        add(
            ["お昼は持参の前提にしました。", "昼食を持参する形で組みました。"]
            if lunch.packed
            else [f"お昼は{name}にしました。", f"昼食には{name}を選びました。"],
            ["I planned for a packed lunch.", "I assumed you would bring lunch."]
            if lunch.packed
            else [f"I chose {name} for lunch.", f"For lunch, I selected {name}."],
        )
    if p.departure and p.departure.travel_minutes is not None:
        d = p.departure
        car = "車で" if p.plan_state.conditions.has_car.value else ""
        add(
            [
                f"{d.label}からの移動は{car}約{d.travel_minutes}分と見込みました。",
                f"{d.label}からの移動を{car}約{d.travel_minutes}分として組みました。",
            ],
            [
                f"I allowed about {d.travel_minutes} minutes from {d.label}" + (" by car." if car else "."),
                f"I planned around a journey of about {d.travel_minutes} minutes from {d.label}"
                + (" by car." if car else "."),
            ],
        )
    if len(rows) < 2:
        names = (", " if lang == "en" else "と").join(plan_view.title(s, data, lang) for s in p.slots if s.activity_id)
        if names:
            add(
                [f"体験には{names}を選びました。", f"{names}を行程に入れました。"],
                [f"I selected {names} for the itinerary.", f"I included {names} in the day."],
            )
    if len(rows) < 2:
        add(
            ["指定された条件で行程を組みました。", "いただいた条件に沿って行程をまとめました。"],
            [
                "I assembled the itinerary within the supplied conditions.",
                "I put together the itinerary using the conditions provided.",
            ],
        )


_ASK_REASONS = {
    "party": (
        "一緒に行く人数に合う体験を選ぶため、人数を伺います。",
        "I am asking your party size to choose suitable experiences.",
    ),
    "has_car": (
        "移動できる範囲を確かめるため、車を使うか伺います。",
        "I am asking whether you will use a car to work out how far you can travel.",
    ),
    "visit_date": (
        "その日に行ける場所と季節を確かめるため、訪問日を伺います。",
        "I am asking your visit date to check the season and which places are available.",
    ),
    "start_time": (
        "無理なく回れる行程にするため、出発の時刻を伺います。",
        "I am asking your start time to allow enough time for the itinerary.",
    ),
    "start_past": (
        "伺った出発時刻は過ぎているため、今から出発するか時刻を選び直すか伺います。",
        "Your stated start time has passed, so I am asking whether to start now or choose times again.",
    ),
    "stay": (
        "時間内に回れる場所を選ぶため、過ごす時間を伺います。",
        "I am asking how long you will stay to choose places that fit the available time.",
    ),
    "origin": (
        "最初の場所までの移動時間を考えるため、出発地を伺います。",
        "I am asking where you will set off to allow time to reach the first stop.",
    ),
    "effort": (
        "無理のない散策を選ぶため、歩く量の希望を伺います。",
        "I am asking how much walking you prefer to choose comfortable walks.",
    ),
    "youngest": (
        "お子さんも参加できる体験を選ぶため、年齢を伺います。",
        "I am asking the children’s ages to choose experiences they can join.",
    ),
    "lunch": ("お昼も行程に収めるため、昼食の希望を伺います。", "I am asking about lunch to fit it into the day."),
    "experience": (
        "行程の中心を決めるため、気になる体験を伺います。",
        "I am asking which experience interests you to choose the focus of the day.",
    ),
}


def _need_facts(p: PlanPayload, previous: PlanPayload | None, data: PlanningData, lang: str, add: _Add) -> None:
    """伺った条件（人数・車・日付・出発時刻・出発地）を受け止める文。"""
    c = p.plan_state.conditions
    before = previous.plan_state.conditions if previous else None
    facts_ja, facts_en = [], []
    for name in ("party_size", "has_car", "visit_date", "start_time"):
        value = getattr(c, name)
        if value.status in ("default", "unknown") or value.value is None:
            continue
        if before and getattr(before, name) == value:
            continue
        if name == "party_size":
            facts_ja.append(f"{value.value}人")
            facts_en.append(f"a party of {value.value}")
        elif name == "has_car":
            facts_ja.append("車あり" if value.value else "車なし")
            facts_en.append("traveling by car" if value.value else "traveling without a car")
        elif name == "visit_date":
            facts_ja.append(f"{value.value.month}月{value.value.day}日")
            facts_en.append(f"{_MONTHS[value.value.month - 1]} {value.value.day}")
        else:
            tm = f"{value.value // 60:02d}:{value.value % 60:02d}"
            facts_ja.append(f"{tm}出発")
            facts_en.append(f"setting off at {tm}")
    origin = p.plan_state.origin
    if origin and origin.status == "confirmed" and (not previous or previous.plan_state.origin != origin):
        label = state_origin_label(origin, data, lang)
        facts_ja.append(f"{label}から出発")
        facts_en.append(f"setting off from {label}")
    if facts_ja:
        ja, en = "・".join(facts_ja), ", ".join(facts_en)
        add(
            [f"{ja}と伺ったので、その条件で行ける場所を考えています。", f"{ja}という条件に合う行き先を考えています。"],
            [
                f"You told me {en}, so I am considering places that fit.",
                f"I am considering places that work with {en}.",
            ],
        )


def _checked_weather_words(p: PlanPayload) -> tuple[str, str]:
    """天気を確かめたと言うときの（日本語, 英語）。利用者が雨の日を指定したときは「予報」と言わない。"""
    if p.mode != "rain":
        return "晴れの予報", "fair weather"
    if rain_basis(p) == "asked":
        return "ご希望の雨の日", "a rainy day, as you asked"
    return "雨の予報", "rain"


def _need_input(
    p: PlanPayload,
    previous: PlanPayload | None,
    trace: list[PlanTraceRow],
    data: PlanningData,
    lang: str,
    add: _Add,
    rows: list[str],
) -> None:
    """問い・日付・時刻・体験が必要な返答の考え。"""
    chosen = next((c for c in p.question_candidates if p.question and c.id == p.question.candidate_id), None)
    if p.date and any(r.key == "weather" for r in trace) and not chosen:
        day = _day(p, lang)
        if p.weather.available:
            forecast, en = _checked_weather_words(p)
            add(
                [f"{day}の天気を確かめました（{forecast}）。", f"{day}について天気を確認しました（{forecast}）。"],
                [f"I checked the weather for {day}: {en}.", f"My weather check for {day} showed {en}."],
            )
        else:
            # 問いのターンの payload は予報の要約を持たない。「予報はまだありません」と言わない（雨の問いと食い違った）
            add(
                [f"{day}の天気と季節を確かめました。", f"{day}について天気と季節を確認しました。"],
                [f"I checked the weather and season for {day}.", f"I looked at the weather and season for {day}."],
            )
    _need_facts(p, previous, data, lang, add)
    key = p.question.key if p.question else "visit_date" if p.status == "need_date" else "start_time"
    if chosen:
        add(
            [f"{_why_ja(chosen.why)}、{chosen.topic}を伺います。"],
            [f"Since {_why_en(chosen.why)}, I am asking {chosen.topic}."],
        )
    else:
        ja, en = _ASK_REASONS.get(
            key,
            (
                "希望に合う体験を選ぶため、楽しみたいことを伺います。",
                "I am asking what you would enjoy to choose experiences that match your interests.",
            ),
        )
        add([ja, ja.replace("伺います", "お聞きします")], [en, en.replace("I am asking", "I would like to know")])
    if len(rows) < 2:
        add(
            ["まだ行程を決めるための条件がそろっていません。", "行き先を決めるには、もう少し条件が必要です。"],
            [
                "I still need more details to choose the itinerary.",
                "I need a few more details to choose the places for your day.",
            ],
        )


def plan_thought(
    payload: PlanPayload,
    previous: PlanPayload | None,
    trace: list[PlanTraceRow],
    data,
    lang: str = "ja",
    *,
    avoid: str | None = None,
    user_text: str | None = None,
    button: bool = False,
) -> str | None:
    if not trace or payload.suggest_new_conversation:
        return None
    p = payload
    rows, add = _writer(p, lang, avoid)
    if preferences.is_edit_turn(p):
        _edit(p, previous, data, lang, add, button)
    elif p.status == "ok":
        _ok_opening(p, previous, data, lang, add)
        _ok_focus(p, data, lang, add)
        _ok_details(p, data, lang, add, rows)
    elif p.status in ("need_question", "need_date", "need_time", "need_experience"):
        _need_input(p, previous, trace, data, lang, add, rows)
    return (" " if lang == "en" else "").join(rows[:4]) or None


def chat_thought(
    tools: list[dict],
    payload: PlanPayload | None,
    previous: PlanPayload | None,
    data,
    lang: str = "ja",
    *,
    avoid: str | None = None,
    user_text: str | None = None,
) -> str | None:
    if payload and any(x.get("tool") in ("plan_day", "edit_plan") for x in tools):
        return plan_thought(
            payload,
            previous,
            [PlanTraceRow(key=x["planKey"]) for x in tools if x.get("planKey")] or [PlanTraceRow(key="plan")],
            data,
            lang,
            avoid=avoid,
            user_text=user_text,
        )
    searches = [x for x in tools if x.get("tool") in ("search_knowledge", "grep_knowledge")]
    if not searches:
        return None
    rows, add = _writer(payload, lang, avoid)
    first = searches[0]
    queries = first.get("queries") or []
    terms = "」「".join(queries)
    add(
        [
            f"「{terms}」で鳥海の資料を探しました。" if terms else "鳥海の資料を探しました。",
            f"鳥海の資料を「{terms}」で調べました。" if terms else "鳥海の資料を調べました。",
        ],
        ["I searched Chokai's information.", "I looked through Chokai's information."],
    )
    retry = next(
        (
            x
            for x in searches[1:]
            if x.get("tool") == "search_knowledge" and x.get("queries") and x.get("queries") != queries
        ),
        None,
    )
    if first.get("hit_count", 0) == 0 and retry:
        terms = "」「".join(retry["queries"])
        add(
            [
                f"最初の言葉では見つからなかったので、「{terms}」で探し直しました。",
                f"最初の検索に結果がなく、「{terms}」に言葉を替えて調べました。",
            ],
            [
                "When the first search found nothing, I tried different terms.",
                "I retried with different terms after the first search returned no matches.",
            ],
        )
    if any(x.get("tool") == "grep_knowledge" for x in searches):
        add(
            ["原文でも確かめました。", "資料の原文も確認しました。"],
            ["I also checked the original text.", "I checked the source text as well."],
        )
    found = any(x.get("hit_count", 0) > 0 for x in searches)
    add(
        ["見つかった内容をもとに答えました。", "資料で確認できた内容から答えをまとめました。"]
        if found
        else [
            "資料には見つからなかったので、確かなことだけを答えました。",
            "資料で確認できなかったため、確実に言えることに絞って答えました。",
        ],
        ["I based my answer on what I found.", "I used the information I found to answer."]
        if found
        else [
            "I found no matches in the information, so I limited my answer to what was certain.",
            "With no matches found, I answered only what I could be certain of.",
        ],
    )
    return (" " if lang == "en" else "").join(rows[:4]) or None


def chat_turn_thought(tools, payload, previous, settings, lang="ja", *, avoid=None, user_text=None):
    """routers から呼ぶ入口（routers は crud を直接 import しない。test_layering）。"""
    from app.catalog.activity_store import get_planning_data

    return chat_thought(tools, payload, previous, get_planning_data(settings), lang, avoid=avoid, user_text=user_text)
