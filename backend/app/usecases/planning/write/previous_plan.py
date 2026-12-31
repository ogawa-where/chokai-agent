"""前回のプランへの明示的な依頼だけを決定的に扱う。"""

import re
import unicodedata
from datetime import date

from app.schemas.plan import PlanState
from app.usecases.i18n import t
from app.usecases.planning.apply.condition_phrases import read_conditions
from app.usecases.planning.apply.preferences import push_history
from app.usecases.planning.core.assemble import Evaluator, mode_for
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.write.render_notices import unavailable_reason


def reuse_requested(text):
    text = unicodedata.normalize("NFKC", text).lower()
    return bool(
        re.search(r"(?:前回|この前)と同じ(?:プラン)?(?:を立てて|で|にして|を作って)|same plan as last time", text)
    )


def label(payload, lang="ja"):
    day = date.fromisoformat(payload["date"]) if payload.get("date") else None
    area = (payload.get("area") or {}).get("name", "")
    return (
        "・".join(x for x in [f"{day.month}月{day.day}日" if day else "", area] if x)
        if lang != "en"
        else " / ".join(x for x in [str(day) if day else "", area] if x)
    )


def reuse_state(previous, current, text, today, lang="ja"):
    # 前回の状態を元に、今回の対話に固有のものを初期化する
    state = PlanState.model_validate(previous.get("plan_state") or {})
    current = current or PlanState()
    # 日付と時間は過去のプランから引き継がない。
    for key in ("visit_date", "start_time", "end_time"):
        setattr(state.conditions, key, getattr(current.conditions, key).model_copy(deep=True))
    for key, value in read_conditions(text, today).items():
        if key in ("visit_date", "start_time", "end_time"):
            cond = getattr(state.conditions, key)
            cond.value = date.fromisoformat(value) if key == "visit_date" else value
            cond.status = "confirmed"
    state.prompted_time = False
    state.pending_date_choices = []
    state.day = PlanState().day
    state.dismissed = []
    state.excluded_areas = []
    state.focus = None
    state.intake = False
    state.avoid_previous = False
    state.weather_sig = None
    state.pinned = {}
    # 前回の体験を枠ごとに固定する
    ids = list(dict.fromkeys(s["activity_id"] for s in previous.get("slots", []) if s.get("activity_id")))
    state.repeat_plan_ids = ids
    state.repeat_plan_label = label(previous, lang)
    for slot in previous.get("slots", []):
        if slot.get("activity_id"):
            state.pinned.setdefault(slot["slot"], slot["activity_id"])
            push_history(state, "named", slot["activity_id"], "repeat", None)
    return state


def apply_repeat_note(payload, lang, now, weather, data):
    st = payload.plan_state
    if not st.repeat_plan_ids:
        return
    if payload.status == "ok":
        note = (
            f"Rebuilt with the experiences from last time ({st.repeat_plan_label})."
            if lang == "en"
            else f"前回（{st.repeat_plan_label}）と同じ体験で組みました。"
        )
        from app.catalog.activity_store import get_planning_data

        data = data or get_planning_data()
        placed = {s.activity_id for s in payload.slots if s.activity_id}
        missing = [aid for aid in st.repeat_plan_ids if aid not in placed]
        reasons = []
        if missing:
            ctx = PlanContext.build(data, st, now, weather)
            evaluator = Evaluator(ctx)
            for aid in missing:
                act = data.activities.get(aid)
                if act:
                    ev = evaluator.all(mode_for(ctx, data.site_of(act).area))[aid]
                    reasons.append(
                        t(
                            "note.focus_unavailable",
                            lang,
                            title=act.name(lang),
                            reason=unavailable_reason(ctx, act, ev, lang),
                        )
                    )
        payload.change_note = note + (" " if lang == "en" else "") + ("; " if lang == "en" else "、").join(reasons)
        st.repeat_plan_ids = []
        st.repeat_plan_label = None
    elif payload.status == "need_date":
        payload.change_note = (
            "I’ll use the same experiences as last time. Which day would you like to go?"
            if lang == "en"
            else "前回と同じ体験で組みます。行く日はいつにしますか？"
        )


def recall_requested(text):
    text = unicodedata.normalize("NFKC", text).lower().strip()
    if reuse_requested(text):
        return False
    return bool(
        re.fullmatch(
            r"(?:前回|この前)のプラン(?:なんだっけ|は何|を教えて|を見せて)?[?？。!！\s]*|what was my last plan[?？.!\s]*",
            text,
        )
    )


def recall_answer(text, previous, lang="ja"):
    if not recall_requested(text):
        return None
    if not previous:
        return "I couldn’t find your last plan." if lang == "en" else "前回のプランは見つかりませんでした"
    slots = sorted(
        previous.get("slots", []), key=lambda s: (s.get("start") or "", s.get("order_in_slot") or 1, s.get("no") or 0)
    )
    detail = ("; " if lang == "en" else "、").join(
        f"{s.get('start') or ''} {s.get('title') or ''}".strip() for s in slots if s.get("kind") != "free"
    )
    if lang == "en":
        return f"Your last plan ({label(previous, lang)}): {detail}. To use the same experiences, send “same plan as last time”."
    return (
        f"前回（{label(previous)}）のプラン：{detail}。同じ体験で組むなら「前回と同じプランを立てて」と送ってください"
    )
