"""会話での好みの言い直し：決定的な認識・状態への反映・返答と、条件の言い直しで組み直す（rebuild_preferences）。"""

import re
from datetime import datetime

from app.catalog.activity_store import PlanningData
from app.schemas.plan import PlanPayload, PlanState, Slot
from app.usecases.planning.apply.preferences import apply_value_words, observe, push_edit, push_history
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.lunch import local_food
from app.usecases.planning.core.plan_view import activities, describe_change, title
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read.edit_parse import explicit_operation, is_plan_question
from app.usecases.planning.run import engine

PATTERNS = {
    "quiet": r"人が多い.*苦手|混(?:んで|雑).*避けたい|人混み.*苦手|静かに過ごしたい|静かな.*(?:好き|いい)|quieter day|less touristy|avoid (?:the )?crowds|prefer quiet|(?:not (?:very )?comfortable|uncomfortable) in crowded places",
    "less_walking": r"歩く.*少なめ|歩く(?:距離|量)を?(?:短く|減ら|少なく|控え|抑え)|あまり歩きたくない|歩き.*(?:少なめ|控えめ)|長く歩く.*避けたい|rather not walk (?:too )?much|not too much walking|prefer less walking|keep walking to a minimum",
    "scenery": r"景色を.*(?:眺め|楽し)|風景を.*眺め|\bviews?\b|take (?:my|our) time.*scenery",
    "local_food": r"地元のもの.*味わいたい|地元の(?:料理|味|食べ物).*好き|郷土料理.*食べたい|(?:taste|try|enjoy|love|prefer).*(?:local food|local dishes|regional cuisine|local specialties|local cuisine|what locals (?:actually )?eat)",
    "kids": r"子ども.*飽きないか心配|子供.*飽き.*心配|子ども.*楽しめる.*(?:いい|好き)|子供.*退屈.*心配|kids.*(?:get bored|enjoy)|children.*(?:bored|entertained)",
}


def eligible(text):
    text = re.sub(r"what locals (?:actually )?eat", "local food", text, flags=re.I)
    # 引用・情報の質問・否定された好みは、好みの表明として数えない
    if re.search(r"景色.*(?:眺め|楽し).*(?:たくない|たくありません)|(?:静か|地元).*(?:たくない|たくありません)", text):
        return False
    if re.search(r"(?:^|\s)'[^']+'(?:\s|[.,]|$)", text):
        return False
    return not (
        explicit_operation(re.sub(r"keep (?:walking to a minimum|the children entertained)", "", text, flags=re.I))
        or is_plan_question(text)
        or re.search(
            r'[?？「」『』“”"]|(?:ありますか|ですか|でしょうか)|\b(?:what|where|why|how|can you|could you|are there|is there)\b',
            text,
            re.I,
        )
        or re.search(
            r"(?:静か|少なめ|景色|地元|子ども).*(?:ではない|ではなく|ではありません|じゃない|いらない|望んでいない)|\b(?:do not|don.t|would not|wouldn.t|never) (?:want|prefer|like|need)|not (?:interested|worried)|rather not (?:have|spend)|don.t mind (?:crowds|walking)",
            text,
            re.I,
        )
    )


def read_preferences(text):
    if not eligible(text):
        return []
    return [key for key, pattern in PATTERNS.items() if re.search(pattern, text, re.I)]


def apply_preferences(state, keys):
    for key in keys:
        if key not in state.preferences:
            state.preferences.append(key)
            push_history(state, "preference", key, "text", None)
    values = {"quiet": "rest", "scenery": "view", "local_food": "local"}
    apply_value_words(state, list(dict.fromkeys(values[k] for k in keys if k in values)), [])
    if set(state.preferences) & {"quiet", "less_walking", "kids"}:
        state.day.pace = "slow"
    if set(state.preferences) & {"less_walking", "kids"}:
        state.conditions.effort.value = "easy"
        state.conditions.effort.status = "confirmed"
    if "local_food" in state.preferences:
        observe(state, "food", 2, 1)


LABELS = {
    "ja": {
        "quiet": "静かに過ごしたい",
        "less_walking": "歩く量は少なめがよい",
        "scenery": "景色をゆっくり眺めたい",
        "local_food": "地元の味を楽しみたい",
        "kids": "子どもが楽しめる一日にしたい",
    },
    "en": {
        "quiet": "a quieter day, away from the crowds",
        "less_walking": "less walking",
        "scenery": "time to enjoy the views",
        "local_food": "more local food",
        "kids": "a day your kids can enjoy",
    },
}


WALKING = {"lowland_walk", "hiking_mountaineering", "nature_observation"}


def walk_reason(a):
    """歩きの体験が「歩く量は少なめ」に合わない理由。'duration'・'demanding'・None のどれか。"""
    if a.category not in WALKING:
        return None
    if a.difficulty > 1 or a.fitness >= 3:
        return "demanding"
    return "duration" if (a.dmax or 60) > 90 else None


def kids_conflict(a):
    return a.difficulty > 1 or (a.dmax or 60) > 90


def duration_text(minutes, en):
    if minutes % 60 == 0:
        h = minutes // 60
        return (f"{h} hour" + ("s" if h != 1 else "")) if en else f"{h}時間"
    return f"{minutes} minutes" if en else f"{minutes}分"


def _walk_conflict(data: PlanningData, aid: str, prefs: list[str]) -> bool:
    a = data.activities[aid]
    return ("less_walking" in prefs and walk_reason(a) is not None) or ("kids" in prefs and kids_conflict(a))


def _plan_removals(
    st: PlanState, fresh: set[str], shown: PlanPayload, data: PlanningData
) -> tuple[set[str], dict, set[str], set[str], bool]:
    """好みに合わない体験を外す候補を決める。選んだ・固定した体験は外さない。
    戻りは（守る体験, 今の体験, 外す体験, 残す体験, 静かな好みで件数を絞ったか）。"""
    protected = (
        set(st.pinned.values())
        | set(st.day.edit_protected or [])
        | {a for a, s in activities(shown).items() if s.pinned}
    )
    protected &= set(activities(shown))
    current = activities(shown)

    def conflict(aid):
        a = data.activities[aid]
        return (
            ("quiet" in fresh and bool(a.raw.get("crowding")))
            or ("less_walking" in fresh and walk_reason(a) is not None)
            or ("kids" in fresh and kids_conflict(a))
        )

    removed = {aid for aid in current if aid not in protected and conflict(aid)}
    retained = set(current) - removed
    slowed = "quiet" in fresh and len(retained) > max(2, len(protected))
    if slowed:
        optional = sorted(
            retained - protected,
            key=lambda aid: (
                not bool(data.activities[aid].raw.get("crowding")),
                data.value_tags.get(aid, {}).get("rest", 0),
                aid,
            ),
        )
        removed.update(optional[: len(retained) - max(2, len(protected))])
        retained = set(current) - removed
    return protected, current, removed, retained, slowed


def _pin_day(
    st: PlanState, shown: PlanPayload, current: dict, retained: set[str], protected: set[str], fresh: set[str]
) -> Slot | None:
    """残す体験・件数・地域・お昼を状態に書いて、組み直しで動かないようにする。戻りは今のお昼の行。"""
    st.day.include = dict.fromkeys(sorted(retained), "any")
    st.day.edit_protected = sorted(protected)
    st.day.keep_only = sorted(retained)
    st.day.counts = {
        period: sum(slot.slot.split("#")[0] == period for aid, slot in current.items() if aid in retained)
        for period in ("morning", "afternoon")
    }
    st.day.edit_area = shown.area.id if shown.area else None
    lunch = next((s for s in shown.slots if s.lunch), None)
    if lunch and "local_food" not in fresh:
        st.day.lunch_spot = _spot_id(lunch)
    if "local_food" in fresh:
        st.day.lunch_spot = None
    return lunch


def _candidate_plan(
    turn: PlanTurn,
    st: PlanState,
    shown: PlanPayload,
    data: PlanningData,
    fresh: set[str],
    removed: set[str],
    retained: set[str],
) -> tuple[PlanPayload, bool]:
    """好みを入れて組み直す。組めなければ（外す体験もなければ）今のプランに状態だけ移す。戻りは（案, 組めたか）。"""
    candidate = engine.plan(st, turn.now or datetime.now(JST), turn.weather, data=data, lang=turn.lang)
    usable = candidate.status == "ok" and retained <= set(activities(candidate))
    if not removed and "local_food" not in fresh:
        candidate = shown.model_copy(deep=True)
        candidate.plan_state = st
        usable = True
    if not usable:
        candidate = shown.model_copy(deep=True)
        candidate.plan_state = st
    return candidate, usable


def _spot_id(slot: Slot | None) -> str | None:
    """お昼の行（s.lunch がある行）の店の ID。行が無ければ None。"""
    return slot.lunch.spot_id if slot and slot.lunch else None


def _signature(p: PlanPayload) -> list[tuple]:
    return [(s.activity_id, s.start, s.end, s.lunch.spot_id if s.lunch else None) for s in p.slots]


def _removal_notes(
    shown: PlanPayload,
    candidate: PlanPayload,
    data: PlanningData,
    lang: str,
    fresh: set[str],
    current: dict,
    slowed: bool,
) -> str:
    """行程が変わったときの説明：変えた内容・絞った件数・外した理由ごとの一言・帰着。"""
    en = lang == "en"
    detail = describe_change(shown, candidate, data, lang)
    if slowed:
        # 件数は書かない（昼食の立ち寄りがカードの箇条書きに並ぶため、数え方で食い違う）
        detail = ("I slowed the pace by trimming stops. " if en else "立ち寄りを絞ってゆっくりめにしました。") + detail
    actual_removed = set(current) - set(activities(candidate))
    for aid in sorted(actual_removed):
        a = data.activities[aid]
        name = title(current[aid], data, lang)
        if "less_walking" in fresh and walk_reason(a) == "duration":
            d = duration_text(a.dmax or 60, en)
            detail += (
                f" I removed {name} because it is a walk of about {d}."
                if en
                else f"{name}は約{d}歩く体験なので外しました。"
            )
        elif "less_walking" in fresh and walk_reason(a) == "demanding":
            detail += (
                f" I removed {name} because it is a demanding walk."
                if en
                else f"{name}は歩きの負担が大きいので外しました。"
            )
        elif "kids" in fresh and kids_conflict(a):
            detail += (
                f" I removed {name} because it is long or demanding for children."
                if en
                else f"{name}は子どもには長いか負担が大きいので外しました。"
            )
    crowded = [
        title(current[a], data, lang)
        for a in sorted(actual_removed)
        if "quiet" in fresh and data.activities[a].raw.get("crowding")
    ]
    if crowded:
        names = (", " if en else "・").join(crowded)
        detail += (
            f" I removed {names} because the materials report crowding."
            if en
            else f"{names}は混雑の資料があるため外しました。"
        )
    if candidate.return_leg and candidate.return_leg.time not in detail:
        detail += f" Back at {candidate.return_leg.time}." if en else f"帰着は{candidate.return_leg.time}です。"
    return detail


def _lunch_notes(
    candidate: PlanPayload, lunch: Slot | None, same: bool, st: PlanState, data: PlanningData, en: bool
) -> str:
    """お昼の店が替わったとき・地元の料理の好みが叶わなかったときの一言。"""
    detail = ""
    new_lunch = next((s for s in candidate.slots if s.lunch), None)
    if not same and new_lunch and _spot_id(new_lunch) and (not lunch or _spot_id(lunch) != _spot_id(new_lunch)):
        detail += (
            f" Lunch is at {new_lunch.title} ({new_lunch.start}–{new_lunch.end})."
            if en
            else f"昼食は{new_lunch.title}（{new_lunch.start}〜{new_lunch.end}）にしました。"
        )
    if "local_food" in st.preferences:
        spot_id = _spot_id(new_lunch)
        spot = data.lunch_spots.get(spot_id) if spot_id else None
        if not spot or not local_food(spot):
            detail += (
                " I could not find a confirmed local-food lunch that fits this route and opening hours."
                if en
                else "この経路と営業時間に合う、地元の料理を確認できた昼食先は見つかりませんでした。"
            )
    return detail


def rebuild_preferences(turn, keys, data):
    shown = turn.latest or turn.plan_payload
    st = turn.current_state().model_copy(deep=True)
    fresh = set(keys) - set(st.preferences)
    apply_preferences(st, keys)
    protected, current, removed, retained, slowed = _plan_removals(st, fresh, shown, data)
    lunch = _pin_day(st, shown, current, retained, protected, fresh)
    candidate, usable = _candidate_plan(turn, st, shown, data, fresh, removed, retained)
    same = _signature(shown) == _signature(candidate)
    if same and "local_food" in fresh:
        spot_id = _spot_id(lunch)
        spot = data.lunch_spots.get(spot_id) if spot_id else None
        usable = usable and bool(spot and local_food(spot))
    en = turn.lang == "en"
    labels = (", " if en else "・").join(LABELS[turn.lang][k] for k in keys)
    lead = f"Got it — you prefer {labels}." if en else f"{labels}のですね。"
    if same:
        detail = (
            (
                f"The current itinerary already reflects {labels}, so I kept it; I will remember your preferences."
                if en
                else f"今の行程はすでに「{labels}」に沿っているので、そのままにしました。好みは覚えておきます。"
            )
            if usable
            else (
                "I kept your chosen stops because no other changes fit; I will remember your preferences."
                if en
                else "選んだ立ち寄り先を残すと、ほかに変えられる所がないため、そのままにしました。好みは覚えておきます。"
            )
        )
    else:
        detail = _removal_notes(shown, candidate, data, turn.lang, fresh, current, slowed)
    detail += _lunch_notes(candidate, lunch, same, st, data, en)
    conflicts = []
    for aid in sorted(protected):
        a = data.activities[aid]
        if ("quiet" in st.preferences and a.raw.get("crowding")) or _walk_conflict(data, aid, st.preferences):
            conflicts.append(title(activities(shown)[aid], data, turn.lang))
    if conflicts:
        names = (", " if en else "・").join(conflicts)
        detail += f" I kept {names} because you chose it." if en else f"{names}はあなたが選んだので残しました。"
    candidate.edit_result = None
    candidate.question = None
    candidate.first_ok = False
    candidate.addon_offer = None
    candidate.change_note = lead + (" " if en else "") + detail
    push_edit(candidate.plan_state, "preferences", "applied", {"preferences": keys}, candidate.change_note)
    turn.payloads.append(candidate)
    return candidate
