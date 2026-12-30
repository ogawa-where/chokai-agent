"""表示中の行程についての条件・代案。資料にない設備は断言しない。"""

import re
from copy import deepcopy
from datetime import date as Date
from datetime import datetime
from typing import cast

from app.catalog.activity_store import LunchSpot, PlanningData
from app.core.settings import Settings
from app.schemas.plan import PlanAction, PlanPayload, Question, QuestionOption, ReturnLeg
from app.schemas.weather import WeatherContext
from app.usecases.planning.apply.preferences import push_edit
from app.usecases.planning.core import lunch
from app.usecases.planning.core.dates import JST, hm, sun_times
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.plan_view import activities, clock, minutes, title
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn
from app.usecases.planning.read.edit_parse import EditContext, resolve_reference
from app.usecases.planning.read.edit_request import PlanEditOp, from_spec
from app.usecases.planning.run import engine
from app.usecases.planning.run.edit_check import prepare
from app.usecases.planning.run.edit_state import near_sea, on_route
from app.usecases.planning.run.plan_edit import run_edit, run_plan_edit
from app.usecases.text import nfkc


def information_reply(text, shown, data, lang):
    if not shown or shown.status != "ok":
        return None
    en = lang == "en"
    if re.search(r"ベンチ|休める|休憩.*(?:入れ|足し)|\b(?:bench|sit.*rest|place to rest)\b", text, re.I):
        places = []
        for row in shown.slots:
            if row.lunch and row.lunch.spot_id in data.lunch_spots:
                spot = data.lunch_spots[row.lunch.spot_id]
                places.append(spot.name.get(lang, row.title) + ": " + spot.food.get(lang, ""))
            elif row.activity_id in data.activities:
                act = data.activities[row.activity_id]
                if act.indoor_outdoor == "indoor":
                    places.append(act.name(lang))
        if places:
            return (
                ("You can take a break at " if en else "今の行程では、")
                + " / ".join(places[:2])
                + (
                    ". Bench availability is not recorded in the data."
                    if en
                    else "で休憩できます。ベンチの有無は資料に記載がありません。"
                )
            )
        return (
            "No resting facility is documented at the current stops. Which stop would you like to replace with an indoor venue?"
            if en
            else "今の立ち寄り先には休憩設備の記載がありません。どの立ち寄りを屋内施設に替えますか？"
        )
    if re.search(r"お昼|昼食|ごはん|\b(?:lunch|meal)\b", text, re.I) and re.search(
        r"座って|店で|安い|やすい|子ども.*食べ|\b(?:sit|seated|cheap|children.*eat)\b", text, re.I
    ):
        shown_lunch = next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id in data.lunch_spots), None)
        if shown_lunch:
            spot = data.lunch_spots[shown_lunch.spot_id]
            name = spot.name.get(lang, shown_lunch.name)
            food = spot.food.get(lang, "")
            return (
                f"Lunch is at {name}: {food}. Seating, prices and child portions are only confirmed where stated in this description."
                if en
                else f"今のお昼は{name}です。資料の食事の記載は「{food}」です。席・値段・子ども向けの食事は、この記載で分かる範囲に限られます。"
            )
        return (
            "There is no restaurant lunch in this plan. Which lunch venue would you like?"
            if en
            else "今のプランには店でのお昼が入っていません。お昼の場所はどこにしますか？"
        )
    return None


def proposal_reply(turn, settings=None):
    """代わりを尋ねたときは試し組みを提示し、同意前の行程を保持する。"""
    from app.catalog.activity_store import get_planning_data

    shown = turn.latest or turn.plan_payload
    if (
        not shown
        or shown.status != "ok"
        or not re.search(r"代わりに(?:何|なに)|\bwhat.*instead\b|\balternative\b", turn.user_text, re.I)
    ):
        return None
    data = get_planning_data(settings)
    old = activities(shown)
    ctx = EditContext(
        shown_ids=list(old),
        shown_titles={a: s.title for a, s in old.items()},
        prev_assistant=turn.prev_assistant,
        prev_user=turn.prev_user,
    )
    target = resolve_reference("", ctx, data)
    result = shown.model_copy(deep=True)
    en = turn.lang == "en"
    if not target:
        reply = "Which stop would you like an alternative to?" if en else "どの体験の代わりを探しましょうか？"
    else:
        trial_turn = turn.model_copy(deep=True) if hasattr(turn, "model_copy") else __import__("copy").deepcopy(turn)
        op = PlanEditOp(
            op="replace" if target in old else "add", target=target if target in old else None, kind="other"
        )
        candidate = run_plan_edit([op], trial_turn, settings, user_text="替えて" if target in old else "追加して")
        added = set(activities(candidate)) - set(old)
        if candidate.status == "ok" and added:
            aid = next(a for a in activities(candidate) if a in added)  # 増えた体験のうち、プランの並びで先のもの
            name = title(activities(candidate)[aid], data, turn.lang)
            spec = EditSpec(
                op="replace" if target in old else "add",
                target=target if target in old else aid,
                with_id=aid if target in old else None,
            )
            check = __import__("copy").deepcopy(turn)
            check.user_text = ""
            replay = run_plan_edit([from_spec(spec)], check, settings, user_text="proposal")

            now = turn.now or datetime.now(JST)
            clicked = run_edit(
                spec, turn.current_state(), shown, now, turn.weather or WeatherContext(fetched_at=now), data, turn.lang
            ).payload
            if (
                replay.slots != clicked.slots
                or aid not in activities(replay)
                or (target in old and target in activities(replay))
            ):
                result.change_note = (
                    "No alternative fits the current conditions."
                    if en
                    else "今の条件に入る代わりの体験は見つかりませんでした。"
                )
                result.question = None
                return result
            reply = (
                f"{name} fits instead. Shall I use it?" if en else f"代わりなら{name}が今の時間に入ります。替えますか？"
            )
            result.question = Question(
                kind="edit",
                key="edit",
                text="",
                options=[
                    QuestionOption(
                        label="Replace" if en else "替える", action=PlanAction(kind="edit", value=spec.dumps())
                    ),
                    QuestionOption(
                        label="Keep as is" if en else "このままで", action=PlanAction(kind="skip_question", key="edit")
                    ),
                ],
            )
        else:
            reply = (
                "No alternative fits the current time and conditions."
                if en
                else "今の時間と条件に入る代わりの体験は見つかりませんでした。"
            )
    result.change_note = reply
    result.first_ok = False
    push_edit(result.plan_state, "alternative", "offered", {}, reply)
    return result


_ACCEPT_WORDS = {
    "それで",
    "それでいい",
    "それでいいです",
    "それでお願い",
    "それでお願いします",
    "それでおねがいします",
    "これでいい",
    "これでいいです",
    "いいね",
    "いいよ",
    "いいです",
    "決まり",
    "ok",
    "okay",
    "はい",
    "うん",
    "ええ",
    "お願い",
    "お願いします",
    "おねがい",
    "おねがいします",
    "そうして",
    "そうする",
    "そうしてください",
    "yes",
    "yes please",
    "yep",
    "yeah",
    "sure",
    "please",
    "do it",
    "go ahead",
    "sounds good",
    "that's fine",
    "that works",
    "perfect",
    "fine",
}
# 出した案が「延ばす」「足す」「替える」のとき、その動詞だけを繰り返す返事（「延ばしてください」「はい、入れてください」）。案が出ているときだけ受け入れとして読む
_OFFER_WORDS = {
    "延ばす",
    "延ばして",
    "延ばしてください",
    "伸ばして",
    "伸ばしてください",
    "入れて",
    "入れてください",
    "入れる",
    "足して",
    "足してください",
    "足す",
    "替えて",
    "替えてください",
    "替える",
    "extend",
    "extend it",
    "add it",
    "swap it",
    "replace it",
}
_FILLER_HEAD = re.compile(r"^(?:じゃあ|じゃ|では|なら|それなら|あ、|あー|うーん)[、,\s]*")
_FILLERS = re.compile(
    r"^(?:ふーん|ふうん|ふーむ|へえ|へぇ|へー|なるほど(?:ね|です)?|ほう|ほほう|ふむ|そっか|そうか|そうなんだ|そうなんですね|"
    r"hmm+|hm+|oh|ah|i see|interesting|huh)(?=[\s、,。.!！~〜…，．]|$)[\s、,。.!！~〜…，．]*",
    re.I,
)


_REACTION = re.compile(
    r"^(?:楽しそう|たのしそう|いいですね|いいね|良いですね|よさそう(?:です)?(?:ね)?|いい感じ(?:です)?(?:ね)?|素敵(?:です)?(?:ね)?|すてき(?:です)?(?:ね)?|すごい(?:です)?(?:ね)?|最高(?:です)?(?:ね)?|"
    r"ありがとう(?:ございます)?|わあ|おお|やった|"
    r"sounds?\s+(?:fun|good|great|nice)|nice|great|cool|wow|lovely|awesome|perfect|thanks(?:\s+a\s+lot)?|thank\s+you)"
    r"(?=[\s、,。.!！~〜…，．]|$)[\s、,。.!！~〜…，．]*(?:(?:でも|ただ|あと|それと)[\s、,]*|(?:and|but|also)(?=[\s、,])[\s、,]*)?",
    re.I,
)


def strip_reaction(text):
    """先頭の相づち・感想（楽しそう・いいですね・ありがとう・Sounds fun）を落として、続く頼みを読む。続きが無ければ元のまま。"""
    base = (text or "").strip()
    rest = _REACTION.sub("", nfkc(base), count=1)
    if rest and rest != nfkc(base) and re.search(r"\w", rest):
        return rest.strip()
    return text


def offer_acceptance(text):
    """出している案への受け入れの返事。受け入れの一言に加えて、案の動詞だけを繰り返す返事（「延ばしてください」）も含む。"""
    t = _FILLER_HEAD.sub("", nfkc(text).strip().casefold())
    pieces = [p for p in re.split(r"[\s、,。.!！?？~〜…]+", t) if p]
    return pure_acceptance(text) or (bool(pieces) and all(p in _ACCEPT_WORDS or p in _OFFER_WORDS for p in pieces))


def pure_acceptance(text):
    """発話が受け入れの一言だけ（＋句読点・つなぎ）のとき真。後ろに依頼・質問が続くなら偽。"""
    t = nfkc(text).strip().casefold()
    t = _FILLER_HEAD.sub("", t)
    pieces = [p for p in re.split(r"[\s、,。.!！?？~〜…]+", t) if p]
    if not pieces:
        return False
    # 「yes please」「do it」のような2語の定型は、続けて照合する
    joined = " ".join(pieces)
    if joined in _ACCEPT_WORDS:
        return True
    return all(p in _ACCEPT_WORDS for p in pieces)


def strip_filler(text):
    """先頭の相づち（ふーん・へえ・なるほど・hmm）を落として、続く問いを読む。続きが無ければ元のまま。"""
    base = (text or "").strip()
    rest = _FILLERS.sub("", base, count=1)
    if rest and rest != base and re.search(r"\w", rest):
        return rest.strip()
    return text


def acceptance_edit_spec(shown, text):
    """直前に案（替える・延ばす・足す）の選択肢が出ていて、受け入れだけを言ったとき、最初の案の操作を返す。"""
    q = getattr(shown, "question", None)
    if (
        not shown or shown.status != "ok" or not q or q.kind != "edit" or q.key == "wish" or not offer_acceptance(text)
    ):  # 「どれにしますか？」への「はい」は、どれとも決めていない
        return None
    for option in q.options[:1]:
        if option.action.kind == "edit" and option.action.value:
            try:
                return EditSpec.loads(option.action.value)
            except (ValueError, KeyError, TypeError):
                return None
    return None


_SUNSET_WORD = re.compile(r"夕日|夕陽|夕焼け|日の入り|日没|サンセット|\bsunsets?\b", re.I)
_SUNSET_WISH = re.compile(
    r"見れ|見られ|見たい|見に|眺め|入れ|行きたい|寄り|組み込|足し|追加|ある[？?]?$|\b(?:see|watch|view|catch|add|include|fit|spot|place)\b",
    re.I,
)
_SUNSET_TIME_Q = re.compile(r"何時|いつ|時刻|時間は|\b(?:what time|when|how late)\b", re.I)
_SUNSET_VIEW = re.compile(r"夕日|夕陽|夕焼け|日本海|水平線|海を望|海を一望|海に沈", re.I)


def sunset_request(text):
    t = nfkc(text)
    return bool(_SUNSET_WORD.search(t) and _SUNSET_WISH.search(t) and not _SUNSET_TIME_Q.search(t))


def sunset_candidates(data, old):
    """日の入りが見える体験：データの説明・題に夕日・日本海の眺めがあり、海辺（海の近く）にあるもの。"""
    found = []
    for act in data.activities.values():
        if act.id in old:
            continue
        blob = act.title + " " + str(act.raw.get("summary") or "") + " " + " ".join(act.raw.get("aliases") or [])
        if _SUNSET_VIEW.search(blob) and near_sea(act, data):
            found.append(act)
    return found


def _extend_offer_question(options: list, en: bool) -> Question:
    """日の入りに合わせて延ばす案（と「このままで」）の選択肢つきの問いを組む。"""
    return Question(
        kind="edit",
        key="edit",
        text="",
        free_text=True,
        options=[
            QuestionOption(label=label, action=PlanAction(kind="edit", value=spec.dumps())) for label, spec in options
        ]
        + [
            QuestionOption(
                label="Keep as is" if en else "このままで", action=PlanAction(kind="skip_question", key="edit")
            )
        ],
    )


def sunset_reply(turn, settings=None):
    """夕日を見たい依頼：その日の日の入りに合わせて、日の入りが見える体験を入れる案（延ばす・替える）にする。"""

    from app.catalog.activity_store import get_planning_data

    shown = turn.latest or turn.plan_payload
    if not shown or shown.status != "ok" or not sunset_request(turn.user_text):
        return None
    en = turn.lang == "en"
    data = get_planning_data(settings)
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    weather = turn.weather or WeatherContext(fetched_at=now)
    old = activities(shown)
    sunset = sun_times(shown.date).sunset
    state = turn.current_state()
    result = shown.model_copy(deep=True)
    result.first_ok = False
    result.addon_offer = None
    options = []
    reply = None
    for act in sunset_candidates(data, old):
        # 日の入りの前後に当たるよう、終わりを21:30（1290分）まで延ばして夕方の枠に入れてみる
        spec = EditSpec(op="add", target=act.id, when="evening")
        trial = prepare(spec, state, shown, data)
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        trial.day.edit_area = shown.area.id if shown.area else None
        candidate = engine.plan(trial, now, weather, data=data, lang=turn.lang)
        row = activities(candidate).get(act.id) if candidate.status == "ok" else None
        if row is None or not set(old) <= set(activities(candidate)) or not candidate.return_leg:
            continue
        if not (minutes(row.start) <= sunset <= minutes(row.end) + 15):
            continue
        # 帰着を10分単位に切り上げて終わりの時刻にし、その時刻で組み直して確かめる
        until = ((minutes(candidate.return_leg.time) + 9) // 10) * 10
        trial.day.evening_until = until
        trial.conditions.end_time.value = until
        verified = engine.plan(trial, now, weather, data=data, lang=turn.lang)
        vrow = activities(verified).get(act.id) if verified.status == "ok" else None
        if (
            vrow is None
            or not (minutes(vrow.start) <= sunset <= minutes(vrow.end) + 15)
            or not set(old) <= set(activities(verified))
        ):
            continue
        accept = EditSpec(
            op="extend",
            until=until,
            target=act.id,
            when="evening",
            keep=list(activities(verified)),
            counts=trial.day.counts,
        )
        from copy import deepcopy

        check_turn = deepcopy(turn)
        check_turn.user_text = ""
        replay = run_plan_edit([from_spec(accept)], check_turn, settings, user_text="proposal")
        clicked = run_edit(accept, state, shown, now, weather, data, turn.lang).payload
        if (
            clicked.slots != replay.slots
            or replay.slots != verified.slots
            or not replay.return_leg
            or minutes(replay.return_leg.time) > until
        ):
            continue
        name = title(vrow, data, turn.lang)
        reply = (
            f"Sunset that day is at {clock(sunset)}. {name} ({vrow.start}–{vrow.end}) lets you see it, but the day would run until {clock(until)}. Extend it?"
            if en
            else f"この日の日の入りは{clock(sunset)}です。日の入りに合わせて{name}（{vrow.start}〜{vrow.end}）を入れると、終わりが{clock(until)}ごろになります。延ばしますか？"
        )
        options.append(("Extend" if en else "延ばす", accept))
        break
    if reply is None:
        reply = (
            f"Sunset that day is at {clock(sunset)}, but no place where you can watch it fits this day and plan (opening hours and travel). The plan stays as it is."
            if en
            else f"この日の日の入りは{clock(sunset)}です。日の入りが見える場所は、今の営業時間や移動の条件では入れられませんでした。プランはそのままです。"
        )
    result.question = _extend_offer_question(options, en) if options else None
    result.change_note = reply
    push_edit(result.plan_state, "sunset", "offered" if options else "unchanged", {}, reply)
    return result


_DARK_QUESTION = re.compile(
    r"日の入り|日没|暗く|暗い|下山|日が暮れ|夕暮れ|ヘッドランプ|\b(?:sunset|dark|dusk|descend|descent|headlamp|head torch|nightfall)\b",
    re.I,
)


def sun_note(turn, lang="ja"):
    """日の入り・日没に触れる問いに、その日の日の入りの時刻（コードで計算した値）を答えの材料として渡す。"""

    text = nfkc(turn.user_text)
    if not _DARK_QUESTION.search(text):
        return None
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    day = None
    m = re.search(r"(\d{1,2})月(\d{1,2})日", text) or re.search(
        r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b", text, re.I
    )
    if m and len(m.groups()) == 2:
        try:
            day = Date(now.year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            day = None
    if day is None:
        shown = turn.plan_payload
        value = (shown.date if shown is not None else None) or turn.current_state().conditions.visit_date.value
        day = value if isinstance(value, Date) else now.date()
    sun = sun_times(day)
    if lang == "en":
        return (
            f"Computed sun times for {day.isoformat()} (Sakata, by the code; use these values, and do not say the sunset time is unavailable): "
            f"sunrise {hm(sun.sunrise)}, sunset {hm(sun.sunset)}, end of civil twilight {hm(sun.dusk)}. Inside the forest and in the mountains it gets dark earlier than this."
        )
    return (
        f"【その日の日の入り（コードで計算した値。この値を使い、日の入り時刻を「確認できない」とは言わない）】{day.month}月{day.day}日（酒田）："
        f"日の出 {hm(sun.sunrise)}、日の入り {hm(sun.sunset)}、市民薄明の終わり {hm(sun.dusk)}。山の中や森の中はこれより早く暗くなります。"
    )


_LUNCH = re.compile(r"お昼|昼食|ごはん|\b(?:lunch|meal)\b", re.I)
_CHILD = re.compile(r"子ども|子供|こども|\b(?:kids?|children|child)\b", re.I)


def _offer(shown, reply, choices, lang):
    result = shown.model_copy(deep=True)
    result.first_ok = False
    result.addon_offer = None
    result.change_note = reply
    result.question = (
        Question(
            kind="edit",
            key="edit",
            text="",
            free_text=True,
            options=[
                QuestionOption(label=label, action=PlanAction(kind="edit", value=spec.dumps()))
                for label, spec in choices
            ]
            + [
                QuestionOption(
                    label="Keep as is" if lang == "en" else "このままで",
                    action=PlanAction(kind="skip_question", key="edit"),
                )
            ],
        )
        if choices
        else None
    )
    return result


def _trial(
    turn: PlanTurn, settings: Settings | None, shown: PlanPayload, data: PlanningData, lang: str, spec: EditSpec
) -> PlanPayload:
    """編集の案を、依頼の実行経路とクリックの経路の両方で試す。2 つの結果が一致したときだけ案を採り、違えば今のプランのまま。"""
    t = deepcopy(turn)
    t.user_text = ""
    result = run_plan_edit([from_spec(spec)], t, settings, user_text="proposal")

    now = turn.now or datetime.now(JST)
    clicked = run_edit(
        spec, turn.current_state(), shown, now, turn.weather or WeatherContext(fetched_at=now), data, lang
    ).payload
    return (
        result
        if result.slots == clicked.slots and result.return_leg == clicked.return_leg
        else shown.model_copy(deep=True)
    )


def _lunch_evidence(spot: LunchSpot, child: bool, other_than: str | None, lang: str, en: bool) -> str:
    """昼食先の食事の説明を答える。希望（子ども・安い）に合う記述が無ければ、資料で確認できないと言う。"""
    food = spot.food.get(lang, "")
    if other_than:
        return food
    relevant = re.search(
        r"子ども|子供|お子様|座敷|\b(?:kids?|children|child|tatami)\b"
        if child
        else r"安い|円|\b(?:cheap|yen|affordable)\b",
        food,
        re.I,
    )
    return (
        food
        if relevant
        else (
            "The materials do not confirm child-friendly meals or seating."
            if child and en
            else "子ども向けの食事や席は資料では確認できません。"
            if child
            else "Prices are not confirmed in the materials."
            if en
            else "値段は資料では確認できません。"
        )
    )


def _lunch_spots_by_fit(data: PlanningData, child: bool, lang: str) -> list[LunchSpot]:
    """昼食先を、希望（子ども・安い）に合う記述のあるものから順に並べる。"""
    spots = sorted(
        data.lunch_spots.values(),
        key=lambda s: (
            not bool(
                re.search(
                    r"子ども|子供|お子様|座敷|kids?|children|child|tatami"
                    if child
                    else r"安い|円|cheap|yen|affordable",
                    s.food.get(lang, ""),
                    re.I,
                )
            ),
            s.id,
        ),
    )
    return spots


def lunch_options(
    turn: PlanTurn,
    shown: PlanPayload,
    data: PlanningData,
    old: dict,
    text: str,
    lang: str,
    en: bool,
    settings: Settings | None,
    other_than: str | None = None,
) -> PlanPayload:
    """お昼の希望（子ども・安い・座れる）に、行程に入る店を最大 3 つ並べる。入る店がなければお弁当を勧める。
    other_than があれば、その昼食先を除いた「ほかの店」の候補（資料の食事の説明を添える）。"""
    child = bool(_CHILD.search(text))

    choices, details = [], []
    spots = _lunch_spots_by_fit(data, child, lang)
    for spot in spots:
        if spot.named_only or spot.id == other_than:
            continue
        spec = EditSpec(op="lunch", target=spot.id)
        candidate = _trial(turn, settings, shown, data, lang, spec)
        row = next((r for r in candidate.slots if r.lunch and r.lunch.spot_id == spot.id), None)
        if not row or candidate.status != "ok" or not set(old) <= set(activities(candidate)):
            continue

        now = turn.now or datetime.now(JST)
        ctx = PlanContext.build(data, candidate.plan_state, now, turn.weather or WeatherContext(fetched_at=now))
        if (
            not on_route(candidate, spot, ctx)
            or not lunch.spot_open(spot, ctx, minutes(row.start), minutes(row.end))[0]
        ):
            continue
        name = spot.name.get(lang, spot.id)
        choices.append((f"Lunch at {name}" if en else f"{name}でお昼にする", spec))
        details.append(f"{name}: {_lunch_evidence(spot, child, other_than, lang, en)}")
        if len(choices) == 3:
            break
    if choices:
        reply = (
            "Other lunch places that fit the plan: "
            if other_than and en
            else "Reachable lunch options: "
            if en
            else "今の行程に入る、ほかのお昼の候補です。"
            if other_than
            else "今の行程に入るお昼の候補です。"
        ) + " / ".join(details)
    elif other_than:
        return _offer(
            shown,
            (
                "No other restaurant lunch fits the travel and opening hours while keeping these stops. Lunch stays as it is."
                if en
                else "今の立ち寄りを残すと、移動と営業時間に合うほかのお昼の店はありません。お昼は今のままです。"
            ),
            [],
            lang,
        )
    else:
        reply = (
            "No restaurant lunch fits the travel and opening hours while keeping these stops. You can bring a packed lunch."
            if en
            else "今の立ち寄りを残すと、移動と営業時間に合うお昼の店がありません。お弁当を持っていく形にできます。"
        )
        choices = [("Bring a packed lunch" if en else "お弁当を持っていく", EditSpec(op="lunch", target="packed"))]
    return _offer(shown, reply, choices, lang)


def _rain_child_offer(
    turn: PlanTurn, shown: PlanPayload, data: PlanningData, old: dict, lang: str, en: bool, settings: Settings | None
) -> PlanPayload:
    """雨で子ども連れのとき、屋内で子ども向けと資料で分かる体験への入れ替えを、2 つの経路で成立したものだけ案にする。"""
    t = deepcopy(turn)
    t.plan_state = turn.current_state().model_copy(deep=True)
    t.plan_state.weather_mode = "rain"
    for act in data.activities.values():
        age = act.raw.get("age_policy") or {}
        child_evidence = re.search(
            r"子ども連れ可|子供向け|子ども向け|親子|children|kids", str(age) + str(act.raw.get("summary", {})), re.I
        )
        if (
            act.indoor_outdoor != "indoor"
            or not child_evidence
            or act.id in old
            or act.id in {d.id for d in t.plan_state.dismissed}
        ):
            continue
        for aid in old:
            spec = EditSpec(op="replace", target=aid, with_id=act.id)
            candidate = run_plan_edit([from_spec(spec)], deepcopy(t), settings, user_text="proposal")
            if act.id in activities(candidate) and aid not in activities(candidate):
                result = _offer(
                    shown,
                    (
                        f"For rain and children, replace {title(old[aid], data, lang)} with {act.name(lang)}?"
                        if en
                        else f"雨でも子どもが楽しめるよう、屋内で子ども連れ可の{act.name(lang)}に替えますか？"
                    ),
                    [("Replace" if en else "替える", spec)],
                    lang,
                )
                result.plan_state.weather_mode = "rain"

                now = turn.now or datetime.now(JST)
                clicked = run_edit(
                    spec, result.plan_state, result, now, turn.weather or WeatherContext(fetched_at=now), data, lang
                ).payload
                if clicked.slots == candidate.slots:
                    return result
    return _offer(
        shown,
        (
            "I looked for indoor activities with documented child suitability, but none fit the ages, opening hours and travel in this plan. The plan stays as it is."
            if en
            else "雨でも子どもが飽きない場所として、屋内で子ども向けと資料で分かる体験を探しましたが、対象年齢・営業・移動の条件に合うものがありませんでした。今のプランは変えていません。"
        ),
        [],
        lang,
    )


def _earlier_return(
    turn: PlanTurn, shown: PlanPayload, data: PlanningData, old: dict, lang: str, en: bool, settings: Settings | None
) -> PlanPayload:
    """時刻のない「早く」：滞在を縮める→最後の体験を外す→短い体験に替える、の順に帰着が早まる案を探す。"""
    # 時刻のない「早く」は、1時間削れなくても実際に削れる滞在を先に試す。
    for aid in reversed(old):
        spec = EditSpec(op="shorten", target=aid)
        candidate = _trial(turn, settings, shown, data, lang, spec)
        if candidate.return_leg and minutes(candidate.return_leg.time) < minutes(
            cast(ReturnLeg, shown.return_leg).time
        ):
            name = title(old[aid], data, lang)
            candidate.change_note = (
                f"I shortened the visit to {name}. You would be back at {candidate.return_leg.time}."
                if en
                else f"{name}の滞在を短くしました。帰着は{candidate.return_leg.time}です。"
            )
            return candidate
    for aid in reversed(old):
        spec = EditSpec(op="remove", target=aid)
        candidate = _trial(turn, settings, shown, data, lang, spec)
        if (
            candidate.status == "ok"
            and candidate.return_leg
            and aid not in activities(candidate)
            and minutes(candidate.return_leg.time) < minutes(cast(ReturnLeg, shown.return_leg).time)
        ):
            name = title(old[aid], data, lang)
            reply = (
                f"I couldn't find a way to finish earlier without dropping {name}. Drop it? You would be back at {candidate.return_leg.time}."
                if en
                else f"早く帰るなら{name}を外すと、帰着は{candidate.return_leg.time}になります。外しますか？"
            )
            return _offer(shown, reply, [("Drop it" if en else "外す", spec)], lang)
    # 唯一の体験を外すと空になる場合は、短い体験への置き換えも実行経路で確かめる。
    if len(old) == 1:
        aid = next(iter(old))
        for act in sorted(data.activities.values(), key=lambda a: (a.dmax or 999, a.id)):
            if act.id in old or act.id in {d.id for d in turn.current_state().dismissed}:
                continue
            spec = EditSpec(
                op="replace",
                target=aid,
                with_id=act.id,
                counts={p: int(old[aid].slot == p) for p in ("morning", "afternoon")},
            )
            candidate = _trial(turn, settings, shown, data, lang, spec)
            if (
                candidate.status == "ok"
                and act.id in activities(candidate)
                and aid not in activities(candidate)
                and candidate.return_leg
                and minutes(candidate.return_leg.time) < minutes(cast(ReturnLeg, shown.return_leg).time)
            ):
                name = title(old[aid], data, lang)
                reply = (
                    f"I couldn't find a way to finish earlier while keeping {name}. Replace it with {act.name(lang)}? You would be back at {candidate.return_leg.time}."
                    if en
                    else f"{name}をそのまま残すと早められません。{act.name(lang)}に替えると、帰着は{candidate.return_leg.time}になります。替えますか？"
                )
                return _offer(shown, reply, [("Replace" if en else "替える", spec)], lang)
    return _offer(
        shown,
        (
            "No shorter stay or earlier return fits the opening hours and travel. The plan stays as it is."
            if en
            else "滞在を短くする・最後の体験を外す・短い体験に替える方法を試しましたが、営業と移動の条件に合う早い帰着は見つかりませんでした。プランは変えていません。"
        ),
        [],
        lang,
    )


def contextual_reply(turn, settings=None):
    """依頼の観点を保持し、受け入れ経路で成立した選択肢だけを返す。"""
    from app.catalog.activity_store import get_planning_data

    shown = turn.latest or turn.plan_payload
    if not shown or shown.status != "ok":
        return None
    text, lang = turn.user_text, turn.lang
    en = lang == "en"
    data = get_planning_data(settings)
    old = activities(shown)
    if _LUNCH.search(text) and re.search(
        r"子ども|子供|安い|やすい|座って|店で|\b(?:kids?|children|cheap|affordable|seated|restaurant)\b", text, re.I
    ):
        return lunch_options(turn, shown, data, old, text, lang, en, settings)
    if _CHILD.search(text) and re.search(r"雨|屋内|\brain|indoors?\b", text, re.I):
        return _rain_child_offer(turn, shown, data, old, lang, en, settings)
    if not re.search(r"\d|[０-９]", text) and re.search(
        r"早(?:め|く)(?:に)?(?:終わ|帰|切り上げ)|\b(?:finish|end|wrap up|get back|be back|head back)\s+(?:a bit |a little |much )?(?:earlier|sooner)\b",
        text,
        re.I,
    ):
        return _earlier_return(turn, shown, data, old, lang, en, settings)
    return None
