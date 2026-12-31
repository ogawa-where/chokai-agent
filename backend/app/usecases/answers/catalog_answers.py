"""資料にある体験・食事の候補を、聞き取りを始めず短く紹介する。"""

import re
from datetime import date, datetime

from app.usecases.dialogue.question_intent import (
    conditional_consultation,
    current_visit_question,
    explicit_plan_request,
    question_not_plan,
    topic,
)
from app.usecases.i18n import msg_text
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.gates import blueline_closed, closed_msg, road1_applies, season_check
from app.usecases.planning.core.plan_context import PlanContext


def available(activity, day):
    return (
        activity.status == "active"
        and activity.confidence == "confirmed"
        and (not activity.valid_until or activity.valid_until >= day.isoformat())
        and season_check(activity, day)[0] == "ok"
        and not closed_msg(activity, day)
    )


def catalog_answer(turn, data):
    text = turn.user_text
    en = turn.lang == "en"
    if explicit_plan_request(text) or (
        conditional_consultation(text) and not re.search(r"場所|ところ|どこ|\b(?:where|options|places)\b", text, re.I)
    ):
        return None
    direct = access_answer(turn, data)
    if direct:
        return direct
    from app.usecases.planning.core.origin import OUTSIDE_PLACES

    if any(name in text for names in OUTSIDE_PLACES for name in names if not name.isascii()):
        return None
    children = children_answer(turn, data)
    if children:
        return children
    seasonal = seasonal_food_answer(turn, data)
    if seasonal:
        return seasonal
    lunch = lunch_answer(turn, data)
    if lunch:
        return lunch
    from app.usecases.dialogue.question_intent import place_category

    category = place_category(text)
    if category:
        day = (turn.now or datetime.now(JST)).astimezone(JST).date()
        candidates = sorted(
            (
                a
                for a in data.activities.values()
                if a.primary_tag == category
                and (
                    available(a, day) or (category == "onsen" and a.status == "active" and a.confidence == "confirmed")
                )
            ),
            key=lambda a: a.id,
        )
        rows = [
            "・" + a.name(turn.lang) + ("（この日は休業・利用条件の確認が必要です）" if not available(a, day) else "")
            for a in candidates[:4]
        ]
        return (
            ("資料にある候補です。\n" + "\n".join(rows) + "\n営業・実施状況は各施設にご確認ください。")
            if rows
            else "該当する候補は資料では確認できませんでした。"
        )
    rain = topic(text, "rain") and bool(
        re.search(
            r"場所|ところ|施設|体験|過ご|楽し|どこ|おすすめ|天気が悪い日は|雨の日は|what|where|recommend|options",
            text,
            re.I,
        )
    )
    if not rain:
        return None
    day = (turn.now or datetime.now(JST)).astimezone(JST).date()
    candidates = [
        a
        for a in data.activities.values()
        if a.indoor_outdoor == "indoor" and a.weather <= 1 and available(a, day) and "泊まる" not in a.title
    ]
    candidates.sort(key=lambda a: (not a.self_guided, a.id))
    rows = []
    for a in candidates[:5]:
        booking = a.raw.get("booking") or {}
        note = (" (advance booking required)" if en else "（事前予約）") if booking.get("required") else ""
        rows.append(f"・{a.name('en') if en else a.title}{note}")
    if en:
        return (
            "Indoor options for a rainy day:\n"
            + "\n".join(rows)
            + "\nPlease check opening and availability with each facility."
            if rows
            else "I could not confirm rainy-day options for the current season in the materials."
        )
    if not rows:
        return "今日の季節に合う雨の日の候補は、手元の資料では確認できませんでした。"
    return "雨の日は屋内の候補があります。\n" + "\n".join(rows) + "\n開館・実施状況は各施設にご確認ください。"


def lunch_answer(turn, data):
    text = turn.user_text
    if not re.search(
        r"(?:お昼|昼食|ランチ).*?(?:どこ|場所|おすすめ|何)|(?:lunch).*?(?:where|options|recommend)|(?:where|options|recommend).*?lunch",
        text,
        re.I,
    ):
        return None
    # 表示中の英語のプランは、これまでどおり検索・編集の経路へ回す
    # 聞き取りの間は、昼食の希望を嗜好の解析へ渡す
    if re.search(r"\blunch\b", text, re.I) and (
        turn.plan_payload or not re.search(r"\b(?:where|options|recommend)\b", text, re.I)
    ):
        return None
    if re.search(r"組んで|替えて|変えて|外して|\b(?:pick|choose|select)\b", text, re.I):
        return None
    from app.usecases.planning.core.lunch import MUNICIPALITIES_EN, spot_open

    day = (
        turn.plan_payload.date
        if turn.plan_payload and turn.plan_payload.date
        else (turn.now or datetime.now(JST)).astimezone(JST).date()
    )
    # 道路の閉鎖判定も既存の昼食チェックに委ねる。
    from app.usecases.planning.core.plan_context import PlanContext

    state = turn.current_state().model_copy(deep=True)
    state.conditions.visit_date.value = day
    ctx = PlanContext.build(data, state, turn.now or datetime.now(JST), turn.weather)
    spots = [s for s in data.lunch_spots.values() if spot_open(s, ctx, 720, 780)[0]]
    shown = turn.plan_payload
    selected = next((slot.lunch.spot_id for slot in shown.slots if slot.lunch), None) if shown else None
    anchor = data.lunch_spots.get(selected)

    def key(spot):
        site = data.sites[spot.site_id]
        near = (
            0
            if anchor is None
            else (site.lat - data.sites[anchor.site_id].lat) ** 2 + (site.lon - data.sites[anchor.site_id].lon) ** 2
        )
        return (spot.id != selected, near, spot.id)

    spots.sort(key=key)
    regions = [
        ("にかほ市", ["にかほ", "象潟", "金浦", "仁賀保", "nikaho", "kisakata"]),
        ("遊佐町", ["遊佐", "吹浦", "yuza", "fukura"]),
        ("酒田市", ["酒田", "湯ノ台", "sakata", "yunodai"]),
        ("由利本荘市", ["由利本荘", "矢島", "法体", "yurihonjo", "yashima"]),
    ]
    requested = next((label for label, words in regions if any(w in text.lower() for w in words)), None)
    if requested:
        spots = [s for s in spots if data.sites[s.site_id].municipality == requested]
    rows = []
    for spot in spots[:4]:
        site = data.sites[spot.site_id]
        prefix = ("Current plan lunch: " if turn.lang == "en" else "今のプランのお昼：") if spot.id == selected else ""
        lang = turn.lang
        landmark = site.display_name(lang)
        municipality = (
            MUNICIPALITIES_EN.get(site.municipality, site.municipality) if lang == "en" else site.municipality
        )
        rows.append(f"・{municipality}：{prefix}{spot.name[lang]}（{landmark}）— {spot.food[lang]}")
    if not rows:
        return (
            "No lunch options for that area could be confirmed in the materials."
            if turn.lang == "en"
            else "その地域の昼食候補は、手元の資料では確認できませんでした。"
        )
    no_lunch = bool(
        shown
        and getattr(shown, "status", None) == "ok"
        and getattr(shown, "slots", None)
        and not any(slot.kind.startswith("lunch") for slot in shown.slots)
    )
    lead = (
        (
            "The current plan has no lunch slot (it was taken out). "
            if turn.lang == "en"
            else "今のプランにはお昼の枠が入っていません（外した状態です）。"
        )
        if no_lunch
        else ""
    )
    return (
        lead
        + ("Lunch options:\n" if turn.lang == "en" else "昼食の候補です。\n")
        + "\n".join(rows)
        + (
            "\nPlease check hours and reservations with each facility."
            if turn.lang == "en"
            else "\n営業時間・予約は各施設にご確認ください。"
        )
    )


# 展示・牧場見学を中心に、年齢制限のあるスポーツや酒蔵を混ぜない。
_CHILD_CANDIDATES = ("ACT-0903", "ACT-0811", "ACT-0701", "ACT-0809")


def children_answer(turn, data):
    text = turn.user_text
    if not re.search(r"子ども|子供|こども|親子", text) or not re.search(
        r"場所|ところ|楽しめる|おすすめ|ある[？?]", text
    ):
        return None
    if re.search(r"プラン|組んで|計画|予約|料金|安全|危険", text):
        return None
    day = (turn.now or datetime.now(JST)).astimezone(JST).date()
    rows = []
    for aid in _CHILD_CANDIDATES:
        a = data.activities.get(aid)
        if a and available(a, day):
            rows.append("・" + a.title)
    if not rows:
        return "今日の季節に合う子ども連れの候補は、手元の資料では確認できませんでした。"
    return "展示や牧場見学なら、こんな候補があります。\n" + "\n".join(rows) + "\nこの中から1日のプランも組めます。"


def _outside_route_answer(text: str) -> str:
    """遠方からの行き方の問いに、現地側の玄関口を案内する。"""
    route = (
        "東京からは、新幹線で新潟へ出て羽越本線方面へ向かう鉄道ルートや、羽田から庄内空港・秋田空港を使うルートがあります。"
        if "東京" in text
        else "鉄道なら羽越本線の酒田・遊佐・象潟、空港なら庄内・秋田が現地側の玄関口です。"
    )
    return (
        route
        + "現地では酒田・遊佐・吹浦・象潟などの駅や空港から、レンタカーや公共交通を利用します。時刻・乗り継ぎは交通機関にご確認ください。"
        "\n日帰りプランの出発地は鳥海山周辺から選べます。"
    )


def _current_visit_answer(turn, data, text: str, day: date) -> str | None:
    """今の時期に行けるかの問いに、体験の利用可否で答える。体験が分からなければ None。"""
    from app.usecases.planning.read.edit_parse import mentioned_activities

    ids = mentioned_activities(text, data)
    if not ids:
        return None
    a = data.activities[ids[0]]
    state = turn.current_state().model_copy(deep=True)
    state.conditions.visit_date.value = day
    ctx = PlanContext.build(data, state, turn.now or datetime.now(JST), turn.weather)
    season, note = season_check(a, day)
    closed = closed_msg(a, day)
    road = road1_applies(a, ctx) and blueline_closed(ctx)
    if a.status != "active" or a.confidence != "confirmed" or (a.valid_until and a.valid_until < day.isoformat()):
        answer = f"{a.title}の現在の利用可否は、資料では確認できません。"
    elif road:
        answer = "資料の道路判定では冬期閉鎖に当たるため、車でのアクセスは候補にできません。"
    elif closed:
        answer = msg_text(*closed) + "。"
    elif season != "ok":
        answer = (note or "資料では通常の散策シーズン外です") + "。"
    else:
        answer = (
            f"資料によると、{a.title}は今の時期も行けます（冬期閉鎖の道路は通りません）。日帰りの候補にできますが、"
        )
    if turn.lang == "en":
        name = a.name("en")
        status = (
            "is a candidate under the seasonal and road checks"
            if available(a, day) and not road
            else "may be unavailable under the seasonal, opening or road restrictions"
        )
        return f"{name} {status}. Please check current road conditions and snow locally before leaving."
    return answer + "当日の積雪や通行は出発前に確認してください。"


def _accessibility_answer(turn, data, text: str, day: date) -> str:
    """車椅子で行ける候補を案内する。"""
    rows = []
    for a in data.activities.values():
        access = a.raw.get("accessibility") or {}
        if access.get("wheelchair") not in ("accessible", "partial") or not available(a, day):
            continue
        scope = "一部対応" if access["wheelchair"] == "partial" else "バリアフリー対応"
        rows.append(
            (
                f"・{a.name('en')}: "
                + ("partially wheelchair accessible" if access["wheelchair"] == "partial" else "wheelchair accessible")
            )
            if turn.lang == "en"
            else f"・{a.title}：{scope}。" + access.get("note", "")
        )
        if len(rows) == 4:
            break
    if turn.lang == "en":
        return (
            (
                "Wheelchair access documented for these options:\n"
                + "\n".join(rows)
                + "\nCheck usable sections and assistance with each facility."
            )
            if rows
            else "No wheelchair-accessible options could be confirmed for this season."
        )
    return (
        ("ベビーカー対応は資料では確認できないため、車椅子対応の候補をご案内します。\n" if "ベビーカー" in text else "")
        + "資料で対応が確認できる候補です。\n"
        + "\n".join(rows)
        + "\n利用できる区間や介助の要否は、各施設にご確認ください。"
        if rows
        else "今の季節に利用できる車椅子対応の候補は、資料では確認できませんでした。"
    )


def _pets_answer(turn, data, day: date) -> str:
    """ペット同伴の可否を案内する。"""
    allowed, prohibited = [], []
    for a in data.activities.values():
        if not available(a, day):
            continue
        policy = a.raw.get("pets")
        if policy in ("allowed", "leashed_only"):
            allowed.append(a.title + ("（リード必須）" if policy == "leashed_only" else ""))
        elif policy == "prohibited":
            prohibited.append(a.title)
    if turn.lang == "en":
        allowed = [
            a.name("en")
            for a in data.activities.values()
            if available(a, day) and a.raw.get("pets") in ("allowed", "leashed_only")
        ]
        prohibited = [
            a.name("en") for a in data.activities.values() if available(a, day) and a.raw.get("pets") == "prohibited"
        ]
        return (
            ("Pet options (check leash rules): " + ", ".join(allowed[:2]) + ". " if allowed else "")
            + ("Pets are prohibited at " + ", ".join(prohibited[:3]) + ". " if prohibited else "")
            + "Unlisted places are not confirmed; check with the facility before visiting."
        )
    lines = []
    if allowed:
        lines.append("犬連れの候補は、" + "、".join(allowed[:2]) + "です。")
    if prohibited:
        lines.append("、".join(prohibited[:3]) + "はペット同伴不可です。")
    return "".join(lines) + "記載のない場所は同伴できると確認できていません。利用前に施設へご確認ください。"


def access_answer(turn, data):
    """質問だけを受け、条件の更新や聞き取りには入らない。"""
    text = turn.user_text
    if explicit_plan_request(text) or (
        conditional_consultation(text) and not re.search(r"場所|ところ|どこ|\b(?:where|options|places)\b", text, re.I)
    ):
        return None
    day = (turn.now or datetime.now(JST)).astimezone(JST).date()
    from app.usecases.planning.core.origin import OUTSIDE_PLACES, resolve_place

    departure = re.search(r"([^。？?]+?)から", text)
    outside = departure and (
        any(name in departure[1] for names in OUTSIDE_PLACES for name in names)
        or resolve_place(departure[1], data) is None
    )
    if outside and re.search(r"から.*(?:どうやって|行くには|行き方|行く方法|アクセス|どう行く)", text):
        return _outside_route_answer(text)
    if current_visit_question(text):
        return _current_visit_answer(turn, data, text, day)
    if topic(text, "accessibility") and question_not_plan(text):
        return _accessibility_answer(turn, data, text, day)
    if topic(text, "pets") and question_not_plan(text):
        return _pets_answer(turn, data, day)
    return None


# 食の一覧を求めているか。「ご当地グルメが好き」「We love local food」のような好みの言い方は、一覧を返さずプランの相談に進める
_FOOD_INFO_ASK = re.compile(
    r"[?？]|教えて|知りたい|何|どんな|どこ|ありますか|おすすめ|紹介|\b(?:what|which|where|tell me|any|recommend|show me|list|know)\b",
    re.I,
)


def seasonal_food_answer(turn, data):
    if not re.search(
        r"ご当地グルメ|名物|郷土料理|local (?:food|cuisine|specialt)|regional (?:food|cuisine|specialt)",
        turn.user_text,
        re.I,
    ):
        return None
    if not _FOOD_INFO_ASK.search(turn.user_text):
        return None
    month = (turn.now or datetime.now(JST)).astimezone(JST).month
    lang = turn.lang
    rows = []
    prefectures = [p for p in ("秋田", "山形") if p in turn.user_text]
    certainty = {"固定": 0, "要検証": 1, "未確認": 2, "未検証": 3}
    for food in sorted(data.seasonal_foods, key=lambda food: certainty.get(food["status"], 0)):
        if month not in food["months"]:
            continue
        if prefectures:
            # 所在地不明の食材を県の名物として推測しない。
            place = food["places"]["ja"] + food["name"]["ja"]
            regions = {
                "秋田": ("秋田", "にかほ", "象潟", "金浦", "由利本荘"),
                "山形": ("山形", "庄内", "遊佐", "酒田", "鶴岡"),
            }
            if not any(word in place for p in prefectures for word in regions[p]):
                continue
        uncertain = food["status"] in {"未検証", "要検証", "未確認"}
        note = (" (season/details unconfirmed)" if lang == "en" else "（旬・詳細は未確認）") if uncertain else ""
        rows.append("・" + food["name"][lang] + note + " — " + food["places"][lang])
        if len(rows) == 4:
            break
    if not rows:
        return "指定された県の今月の名物は、手元の資料では確認できませんでした。"
    if lang == "en":
        return (
            f"Local foods for month {month} in the food calendar:\n"
            + "\n".join(rows)
            + "\nCheck availability locally. Seasonal foods do not imply permission to forage; park and forest restrictions apply."
        )
    return (
        f"{month}月の食の旬カレンダーから紹介します。\n"
        + "\n".join(rows)
        + "\n提供状況は現地で確認してください。山菜・きのこは旬でも採取禁止の場所があります。"
    )
