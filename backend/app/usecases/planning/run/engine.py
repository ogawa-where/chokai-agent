"""計画エンジン。LLM を使わない。同じ入力には同じプランを返す（決定的）。

plan(state, now, weather_ctx, action) は純粋な関数（入出力以外の状態を持たない）。
build_plan は気象庁の取得（10分キャッシュ）を挟む非同期の入口（POST /plan・plan_day が使う）。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from app.catalog.activity_store import PlanningData, get_planning_data
from app.clients.jma_client import fetch_weather_context
from app.core.settings import Settings, get_settings
from app.schemas.plan import (
    AddonOffer,
    Area,
    Chip,
    DateChip,
    Decision,
    Departure,
    Dismissed,
    PlanAction,
    PlanPayload,
    PlanState,
    Question,
    QuestionOption,
    ReturnLeg,
    TimeCond,
)
from app.schemas.weather import WeatherContext
from app.usecases.i18n import t
from app.usecases.planning.apply.preferences import (
    ActionError,
    ActionResult,
    apply_action,
    apply_weakest_member,
    coerce_bool,
    push_history,
    weather_changed_note,
)
from app.usecases.planning.apply.restore import apply_restore, attach_dismissed
from app.usecases.planning.apply.stay import apply_stay, parse_stay, stay_question
from app.usecases.planning.core import assemble, verify
from app.usecases.planning.core.assemble import (
    AssembleResult,
    Evaluator,
    extensions,
    is_usable,
    item_site,
    mode_for,
    spare_minutes,
)
from app.usecases.planning.core.dates import JST, clock_label, date_choice_question, md_label, weekday_ja
from app.usecases.planning.core.origin import (
    closed_origin_question,
    origin_context,
    origin_question,
    resolve_place,
    return_point,
    same_point,
    state_origin_label,
    stated_origin,
    winter_closed_origin,
)
from app.usecases.planning.core.plan_context import (
    DAY_START,
    EARLIEST_START,
    SLOT_NAMES,
    PlanContext,
    active,
    area_name,
    duration_data,
    tag_label,
)
from app.usecases.planning.core.plan_view import describe_change
from app.usecases.planning.core.progress import stage
from app.usecases.planning.core.travel import round5
from app.usecases.planning.core.verify import verify_plan
from app.usecases.planning.write import (
    intake_cards,
    render,
    render_assumptions,
    render_decisions,
    render_notes,
    render_notices,
    render_reason,
    situational,
)
from app.usecases.planning.write.change_notes import (
    LOGISTICS_KEYS,
    date_swap_note,
    join_diff,
    join_notes,
    logistics_note,
    outcome_notes,
    slot_diff_note,
    slot_map,
    weather_signature,
)
from app.usecases.planning.write.experience import payload as experience_payload
from app.usecases.planning.write.experience import unavailable
from app.usecases.planning.write.intake_cards import utterance, values_question
from app.usecases.planning.write.previous_plan import apply_repeat_note
from app.usecases.planning.write.render_notices import unavailable_reason


def needs_date(state: PlanState, today) -> bool:
    d = state.conditions.visit_date.value
    return bool(state.pending_date_choices) or d is None or d < today


ASK_TIME_NOTE = t("note.ask_time")


def _needs_time(state: PlanState, now: datetime) -> bool:
    """出発時刻を聞くか。今日・明日で出発が未定なら、聞いてからプランを出す。

    会話で1回だけ（prompted_time）。今日で 9:00 を過ぎていれば「今から」で組み、聞かない。
    """
    c = state.conditions
    d = c.visit_date.value
    if d is None or state.prompted_time or "stay" in state.asked or c.start_time.status not in ("default", "unknown"):
        return False
    today = now.date()
    if active(state):
        return True
    if d == today:
        return now.hour * 60 + now.minute < DAY_START
    return d == today + timedelta(days=1)


def _is_time_chip(action: PlanAction) -> bool:
    return action.kind == "chip" and (action.chip_id or "").startswith("time:")


DAY_OVER_NOTE_TODAY = t("note.day_over_today")
DAY_OVER_NOTE_LATE = t("note.day_over_late")


def day_is_over(state: PlanState, now: datetime, data: PlanningData) -> bool:
    """組める時間が無い（今日の行程の時間が過ぎた、または出発が遅すぎる）。"""
    d = state.conditions.visit_date.value
    if d is None or d < now.date():
        return False
    return PlanContext.build(data, state, now, None).day_over


def _today_over(now: datetime, data: PlanningData) -> bool:
    """今日の行程の時間が過ぎているか（日付の候補に「今日」を出さないため）。"""
    probe = PlanState()
    probe.conditions.visit_date.value = now.date()
    return day_is_over(probe, now, data)


def plan(
    state: PlanState,
    now: datetime,
    weather: WeatherContext | None,
    action: PlanAction | None = None,
    data: PlanningData | None = None,
    lang: str = "ja",
) -> PlanPayload:
    """プランを組む。名指しした体験が入ったか・入らなかった理由を決め、次回との比較を履歴に残す。"""
    if action and action.kind == "chip" and (action.chip_id or "").startswith("direction:"):
        data = data or get_planning_data()
        shown = plan(state, now, weather, data=data, lang=lang)
        return rebuild_for_direction(shown, (action.chip_id or "")[len("direction:") :], now, weather, data, lang)
    stage("read")
    if state.repeat_plan_ids:
        state = state.model_copy(deep=True)
        state.day.keep_only = list(state.repeat_plan_ids)
    payload = _plan(state, now, weather, action, data, lang)
    if payload.plan_state.conditions.areas.value:
        catalog = data or get_planning_data()
        payload.areas = [Area(id=a, name=area_name(catalog, a, lang)) for a in catalog.areas]
    apply_repeat_note(payload, lang, now, weather, data)
    selected = payload.plan_state.conditions.areas.value
    if (
        selected
        and payload.status == "ok"
        and not any(s.slot == "afternoon" and s.kind == "activity" for s in payload.slots)
    ):
        names = ("・" if lang == "ja" else ", ").join(area_name(data or get_planning_data(), a, lang) for a in selected)
        payload.decisions.append(
            Decision(
                key="areas",
                text=f"{names}だけで組みました（午後は空き）"
                if lang == "ja"
                else f"Planned within {names} only (afternoon left open).",
            )
        )
    if payload.status in ("need_question", "need_date", "need_time", "need_experience"):
        stage("experience" if payload.status == "need_experience" else "next_question")
    elif payload.status == "ok":
        stage("plan")
    # 確認待ちを含むすべての出口で、一時の保持指定を返却状態から外す
    payload.plan_state.day.keep_only = None
    if payload.status not in ("ok", "no_plan"):
        return payload
    st = payload.plan_state
    names = {h.target: h.seq for h in st.history if h.kind in ("named", "choose")}
    old = {h.target: h for h in st.history if h.kind == "named_exclusion"}
    excluded = {e.activity_id: e for e in payload.excluded}
    placed = {s.activity_id for s in payload.slots if s.activity_id}
    for aid, seq in names.items():
        e = excluded.get(aid)
        if e is None and aid not in placed:
            continue  # 除外欄は最大5件。欄に無いことを「入った」とは扱わない。
        signature = json.dumps(e.reason.model_dump(), ensure_ascii=False, sort_keys=True) if e else "placed"
        prior = old.get(aid)
        if e and (prior is None or prior.reason != signature or prior.seq < seq):
            payload.named_exclusion_mentions.append(aid)
        if prior is None or prior.reason != signature or prior.seq < seq:
            push_history(st, "named_exclusion", aid, signature, None)
    return payload


def _no_plan_advice(payload: PlanPayload, st: PlanState, res, now: datetime, weather, data, lang: str) -> None:
    """組めなかった（no_plan）ときは、何を変えると組めるかを1文で言い、変え方のチップを出す。
    実際に組み直して組めると確かめた変え方だけを言う。"""
    start = st.conditions.start_time
    sentence = ""
    if start.value is not None and start.value < 540 and start.status in ("confirmed", "inferred"):
        alt = st.model_copy(deep=True)
        alt.conditions.start_time.value = 540
        _, retry = verify.assemble_day(alt, now, weather, data)
        if retry.plan is not None and any(it.act for it in retry.plan.items):
            if lang == "en":
                sentence = f"No experience fits a {clock_label(start.value, lang)} departure with these conditions, but starting at 9:00 works."
                label = "Start at 9:00"
            else:
                sentence = (
                    f"{clock_label(start.value, lang)}出発と今の条件では体験を組めません。9時からにすると組めます。"
                )
                label = "9時から出発にする"
            payload.chips = [Chip(id="time:540", label=label), *[c for c in payload.chips if c.id != "time:540"]][:4]
    if not sentence and res.other_area_ok:
        alt = st.model_copy(deep=True)
        alt.excluded_areas = []
        _, retry = verify.assemble_day(alt, now, weather, data)
        if retry.plan is not None and any(it.act for it in retry.plan.items):
            area = render_notes.area_of(retry, PlanContext.build(data, alt, now, weather), lang).name
            reason = (
                (
                    "The selected mountain area is closed for winter."
                    if lang == "en"
                    else "指定された山上の地域は冬期閉鎖で体験を組めません。"
                )
                if res.winter_road_closed and set(res.search_areas) == {"hokodate_blueline"}
                else (
                    "No experience fits the selected area and time."
                    if lang == "en"
                    else "指定された地域と時間では体験が組めません。"
                )
            )
            sentence = reason + (
                f" A different area works: {area}." if lang == "en" else f"ほかの地域なら組めます（{area}）。"
            )
            payload.chips = [
                Chip(id="other_area", label=t("chip.other_area", lang)),
                *[c for c in payload.chips if c.id != "other_area"],
            ][:4]
    if sentence and sentence not in payload.notes:
        payload.notes.append(sentence)
        payload.decisions.append(Decision(key="no_plan_recovery", text=sentence))


_CONTINUE = object()  # 段が結果を返さずに次の段へ進むときの印（None も正当な結果なので別に持つ）


class _PlanRun:
    """_plan の各段が共有する入力と途中の値。段が書いた値を、あとの段が読む。"""

    def __init__(
        self,
        state: PlanState,
        now: datetime,
        weather: WeatherContext | None,
        action: PlanAction | None,
        data: Any,
        lang: str,
    ) -> None:
        self.state = state
        self.now = now
        self.weather = weather
        self.action = action
        self.data = data
        self.lang = lang
        self._: Any = None
        self.a: Any = None
        self.act: Any = None
        self.adding: Any = None
        self.alternative: Any = None
        self.before: Any = None
        self.choice: Any = None
        self.ctx: Any = None
        self.cur_slots: Any = None
        self.ev: Any = None
        self.focus_notes: Any = None
        self.h: Any = None
        self.note: Any = None
        self.original_action: Any = None
        self.parsed_stay: Any = None
        self.payload: Any = None
        self.previous_payload: Any = None
        self.repick: Any = None
        self.requests: Any = None
        self.res: Any = None
        self.result: Any = None
        self.slots: Any = None
        self.special: Any = None
        self.st: Any = None
        self.stable: Any = None
        self.stay_ack: Any = None
        self.today: Any = None
        self.warm: Any = None
        self.wnote: Any = None


def _plan_start(r: _PlanRun) -> Any:
    """このターンの今・データ・出発の準備（操作の種類の判定）。"""
    (
        action,
        cur_slots,
        data,
        lang,
        now,
        original_action,
        parsed_stay,
        previous_payload,
        repick,
        requests,
        result,
        special,
        stable,
        state,
        stay_ack,
        today,
        weather,
    ) = (
        r.action,
        r.cur_slots,
        r.data,
        r.lang,
        r.now,
        r.original_action,
        r.parsed_stay,
        r.previous_payload,
        r.repick,
        r.requests,
        r.result,
        r.special,
        r.stable,
        r.state,
        r.stay_ack,
        r.today,
        r.weather,
    )
    data = data or get_planning_data()
    data = duration_data(data, state)
    now = now.astimezone(JST)
    today = now.date()
    result = ActionResult(state=state.model_copy(deep=True))
    stay_ack = ""
    parsed_stay = None
    special = action and (
        (action.kind == "chip" and (action.chip_id or "").startswith(("stay:", "origin:")))
        or (
            action.kind == "set_condition"
            and action.key in ("stay", "origin", "return_trip", "destination", "destination_same")
        )
    )
    original_action = action
    if special:
        action = None  # 回答時の解決は現在時刻が要るので、ここでは外し、あとで original_action を当てる
    repick = action and action.kind == "chip" and action.chip_id == "time:repick"
    if repick:
        action = None
    if action and action.kind == "chip" and action.chip_id == "time:now":
        action = action.model_copy(update={"chip_id": f"time:{now.hour * 60 + now.minute}"})
    requests = (
        [(original_action.key, original_action.value)]
        if original_action and original_action.kind == "set_condition"
        else [(i.key, i.value) for i in original_action.items or []]
        if original_action and original_action.kind == "set_conditions"
        else []
    )
    stable = bool(requests) and all(k in LOGISTICS_KEYS for k, _ in requests)
    previous_payload = None
    if stable and not needs_date(state, today):
        previous_payload = plan(state, now, weather, data=data, lang=lang)
    cur_slots: dict[str, str] = {}
    r.action = action
    r.cur_slots = cur_slots
    r.data = data
    r.now = now
    r.original_action = original_action
    r.parsed_stay = parsed_stay
    r.previous_payload = previous_payload
    r.repick = repick
    r.requests = requests
    r.result = result
    r.special = special
    r.stable = stable
    r.stay_ack = stay_ack
    r.today = today
    return _CONTINUE


def _assemble_before_action(
    state: PlanState, action: PlanAction, now: datetime, weather: WeatherContext | None, data: PlanningData, today
) -> AssembleResult | None:
    """操作の前のプランを同じ条件で組み直す。時刻のチップ・日付が未定・聞き取りの途中などで比べないときは None。"""
    # 時刻のチップは need_time の問いへの答え（表示中のプランは無いので、比べない）
    if (
        not needs_date(state, today)
        and not day_is_over(state, now, data)
        and not _is_time_chip(action)
        and (not state.intake or state.weather_sig is not None)
    ):
        # 固定・「ほかの地域で」・変化の1行は、操作の前のプランの枠・地域を見る
        prev = state.model_copy(deep=True)
        apply_weakest_member(prev)  # 前の応答と同じ条件で組む（前の応答で推定した体力）
        _, before = verify.assemble_day(prev, now, weather, data)
        return before
    return None


def _apply_destination_answer(st: PlanState, action: PlanAction, data: PlanningData, lang: str) -> None:
    """到着地の答え（出発地と同じ・場所）を状態に当てる。分からない場所は ActionError。"""
    if action.key == "destination_same":
        if coerce_bool(action.value, lang):
            st.destination = None
            if st.origin:
                st.origin.return_trip = True
    else:
        found = resolve_place(str(action.value), data, lang)
        if found is None:
            raise ActionError("到着地が分かりません" if lang != "en" else "Unknown destination")
        st.destination = None if same_point(found, st.origin) else found
        if st.origin:
            st.origin.return_trip = True


def _apply_origin_answer(
    st: PlanState, action: PlanAction, data: PlanningData, lang: str, now: datetime, weather: WeatherContext | None
) -> PlanPayload | None:
    """出発地の答えを状態に当てる。場所が分からなければ、聞き直す payload を返す。"""
    cid = action.chip_id or ""
    value = str(action.value) if action.key == "origin" else cid[7:]
    found = resolve_place(value, data, lang) or stated_origin(value, data, lang)
    if found:
        st.origin = found
        st.asked = list(dict.fromkeys([*st.asked, "origin"]))
    else:
        return PlanPayload(
            status="need_question",
            plan_state=st,
            question=origin_question(
                st,
                data,
                lang,
                unavailable=value in ("here", "here_unavailable"),
                unknown=None if value in ("here", "here_unavailable") else value,
                ctx=origin_context(data, st, now, weather),
            ),
        )
    return None


def _plan_apply_action(r: _PlanRun) -> Any:
    """操作（action）を状態へ当てる。"""
    (
        _,
        action,
        before,
        choice,
        cur_slots,
        data,
        lang,
        now,
        original_action,
        parsed_stay,
        repick,
        result,
        special,
        st,
        state,
        stay_ack,
        today,
        weather,
    ) = (
        r._,
        r.action,
        r.before,
        r.choice,
        r.cur_slots,
        r.data,
        r.lang,
        r.now,
        r.original_action,
        r.parsed_stay,
        r.repick,
        r.result,
        r.special,
        r.st,
        r.state,
        r.stay_ack,
        r.today,
        r.weather,
    )
    if action is not None and action.kind != "undo":
        cur_area = None
        before_result = _assemble_before_action(state, action, now, weather, data, today)
        if before_result is not None:
            before = before_result
            if before.plan:
                cur_area = before.plan.area
                cur_slots = slot_map(before.plan.items)
        handler = apply_restore if action.kind == "restore" else apply_action
        result = handler(
            state, action, today=today, data=data, current_area=cur_area, current_slots=cur_slots, lang=lang
        )
    st = result.state
    if st.origin and lang == "en":
        # 条件の札もこの表示名を使う。入力の状態は変えない。
        st.origin.label = state_origin_label(st.origin, data, lang)
    if st.origin and st.origin.status == "device" and "premise:origin" not in st.asked:
        st.asked.append("premise:origin")
    if repick:
        st.conditions.start_time, st.conditions.end_time = TimeCond(), TimeCond()
        st.asked = [k for k in st.asked if k not in ("start_time", "stay")]
        st.asked = list(dict.fromkeys([*st.asked, "stay_custom"]))
        st.prompted_time = False
    if special:
        assert original_action is not None  # special は元の action があるときだけ真
        action = original_action
        cid = action.chip_id or ""
        if cid.startswith("stay:") or action.key == "stay":
            parsed_stay = (
                parse_stay(str(action.value), lang, today=st.conditions.visit_date.value == now.date())
                if action.key == "stay"
                else None
            )
            choice = parsed_stay.chip_id[5:] if parsed_stay else cid[5:]
            if choice and st.conditions.visit_date.value:
                stay_ack = apply_stay(st, choice, now, data, weather, lang, parsed_stay)
        elif action.key in ("destination", "destination_same"):
            _apply_destination_answer(st, action, data, lang)
        elif action.key == "return_trip":
            if st.origin:
                st.origin.return_trip = coerce_bool(action.value, lang)
            # 「戻る／決めずに」は以前の別の到着地を引き継がない
            st.destination = None
        else:
            origin_question_payload = _apply_origin_answer(st, action, data, lang, now, weather)
            if origin_question_payload is not None:
                return origin_question_payload
    r._ = _
    r.action = action
    r.before = before
    r.choice = choice
    r.cur_slots = cur_slots
    r.parsed_stay = parsed_stay
    r.result = result
    r.st = st
    r.stay_ack = stay_ack
    return _CONTINUE


def _plan_intake_questions(r: _PlanRun) -> Any:
    """聞き取りの途中の問い（日付が要る・価値・体験・出発地など）。聞き返す場合は payload を返す。"""
    action, choice, data, lang, now, payload, result, st, state, today, warm, weather = (
        r.action,
        r.choice,
        r.data,
        r.lang,
        r.now,
        r.payload,
        r.result,
        r.st,
        r.state,
        r.today,
        r.warm,
        r.weather,
    )
    if active(st) and "voi" in st.asked and action and action.kind == "set_conditions" and "party" in state.asked:
        keys = {i.key for i in action.items or []}
        if (
            keys & {"has_75plus", "wheelchair"}
            and "party_size" not in keys
            and st.conditions.party_size.status == "default"
        ):
            if "premise:party_count" not in st.asked:
                st.asked.append("premise:party_count")
    if st.origin is not None and st.conditions.visit_date.value is not None:
        if winter_closed_origin(st.origin, PlanContext.build(data, st, now, weather), data):
            # 閉鎖中の山上は出発地にできない。受け止めたふりをせず、理由を言って別の出発地を聞く
            closed = st.origin
            st.origin = None
            payload = PlanPayload(
                status="need_question",
                plan_state=st,
                question=closed_origin_question(st, closed, data, lang, ctx=origin_context(data, st, now, weather)),
            )
            if active(st):
                utterance(payload, state, now, weather, data, lang, action, question_text=payload.question.text)
            return payload
    apply_weakest_member(st, state)
    if (
        action is not None
        and action.kind == "set_condition"
        and action.key == "interest"
        and "interest" in state.asked
        and result.change_note is None
    ):
        result.change_note = t("change.interest_selected", lang, tag=render.tag_label(data, str(action.value), lang))

    warm = ""
    choice = next((h for h in reversed(st.history) if h.kind in ("choose", "experience")), None)
    if st.focus in data.activities:
        warm = t("note.choice", lang, what=data.activities[st.focus].name(lang))
    elif choice and choice.kind == "choose" and choice.target == "omakase":
        warm = t("note.omakase", lang)
    elif choice and choice.kind == "choose" and choice.target in data.tag_labels:
        warm = t("note.choice", lang, what=render.tag_label(data, choice.target, lang))

    if active(st) and "voi" in st.asked and "values" not in st.asked and "experience" not in st.asked:
        return PlanPayload(status="need_question", plan_state=st, question=values_question(st, data, lang))

    if (
        active(st)
        and action
        and action.key == "values"
        and action.kind in ("set_condition", "skip_question")
        and "experience" not in st.asked
    ):
        cards = experience_payload(st, state, now, weather, data, lang)
        if cards is not None:
            return cards

    if needs_date(st, today):
        past = st.conditions.visit_date.value is not None
        payload = PlanPayload(
            status="need_date",
            plan_state=st,
            assumptions=render_assumptions.assumptions(st, today, data, lang),
            date_chips=render_assumptions.date_chips(today, from_tomorrow=_today_over(now, data), lang=lang),
            notes=[warm + t("note.past_date" if past else "note.need_date", lang)],
            change_note=result.change_note,
        )

        if active(st):
            st.asked = list(dict.fromkeys([*st.asked, "visit_date"]))
            payload.assumptions = []
            utterance(payload, state, now, weather, data, lang, action)
        if st.pending_date_choices:
            payload.date_chips = [
                DateChip(id=f"date:{d.isoformat()}", label=md_label(d, lang), date=d) for d in st.pending_date_choices
            ]
            payload.notes = [date_choice_question(st.pending_date_choices, lang, today)]
            if payload.question:
                payload.question.text = payload.notes[0]
        return payload
    r.choice = choice
    r.payload = payload
    r.warm = warm
    return _CONTINUE


def _start_past_payload(st: PlanState, stated: int, earliest: int, lang: str) -> PlanPayload:
    """言った出発時刻が過ぎているときの、「今から出発するか」の聞き返しを組む。"""
    text = (
        f"{clock_label(stated, lang)} has already passed. Shall I plan it from now (around {clock_label(earliest, lang)})?"
        if lang == "en"
        else f"{clock_label(stated, lang)}はもう過ぎています。今（{clock_label(earliest, lang)}ごろ）から出発しますか？"
    )
    return PlanPayload(
        status="need_question",
        plan_state=st,
        question=Question(
            key="start_past",
            text=text,
            options=[
                QuestionOption(
                    label="From now" if lang == "en" else "今から",
                    action=PlanAction(kind="chip", chip_id="time:now"),
                ),
                QuestionOption(
                    label="Choose times again" if lang == "en" else "時間を選び直す",
                    action=PlanAction(kind="chip", chip_id="time:repick"),
                ),
            ],
        ),
    )


def _day_over_payload(st, now: datetime, data: PlanningData, today, change_note: str | None, lang: str) -> PlanPayload:
    """その日が終わっているときの、日付の選び直しを組む。"""
    day = st.conditions.visit_date.value
    is_today = day == today
    return PlanPayload(
        status="day_over",
        date=day,
        weekday_ja=weekday_ja(day),
        plan_state=st,
        assumptions=render_assumptions.assumptions(st, today, data, lang),
        date_chips=render_assumptions.date_chips(today, from_tomorrow=is_today or _today_over(now, data), lang=lang),
        notes=[t("note.day_over_today" if is_today else "note.day_over_late", lang)],
        change_note=change_note,
    )


def _ask_time_payload(r: _PlanRun) -> PlanPayload:
    """出発・帰りの時刻を聞く payload を組む（聞き取り中なら発話も付ける）。"""
    action, data, lang, now, result, st, state, today, warm, weather = (
        r.action,
        r.data,
        r.lang,
        r.now,
        r.result,
        r.st,
        r.state,
        r.today,
        r.warm,
        r.weather,
    )
    st.prompted_time = True  # 会話で1回だけ聞く（state は snapshot と一緒に保存される）
    day = st.conditions.visit_date.value
    payload = PlanPayload(
        status="need_time",
        date=day,
        weekday_ja=weekday_ja(day),
        plan_state=st,
        assumptions=render_assumptions.assumptions(st, today, data, lang),
        time_chips=render_assumptions.time_chips(day == today, lang),
        notes=[warm + t("note.ask_time", lang)],
        change_note=result.change_note,
        sunset=render.hm(PlanContext.build(data, st, now, weather).sun.sunset),
    )

    if active(st):
        st.asked = list(dict.fromkeys([*st.asked, "start_time"]))
        payload.assumptions = []
        utterance(payload, state, now, weather, data, lang, action)
    return payload


def _active_question_payload(r: _PlanRun, ctx: PlanContext) -> PlanPayload | None:
    """聞き取り中に出す問い（出発地・状況の問い）の payload を組む。聞くことが無ければ None。"""
    action, data, lang, now, st, state, stay_ack, weather = (
        r.action,
        r.data,
        r.lang,
        r.now,
        r.st,
        r.state,
        r.stay_ack,
        r.weather,
    )
    # 出発地は到着・帰着の時刻を必ず変えるので、VOI（聞く価値の判定）では省かない
    if "voi" in st.asked and "values" in st.asked and st.origin is None and "origin" not in st.asked:
        payload = PlanPayload(status="need_question", plan_state=st, question=origin_question(st, data, lang, ctx=ctx))
        utterance(
            payload,
            state,
            now,
            weather,
            data,
            lang,
            action,
            question_text=payload.question.text,
            hints=(stay_ack,) if stay_ack else (),
        )
        return payload
    # 同行者・年齢の後は、状況と試し組みで任意の問いを選ぶ
    q = intake_cards.intake_question(st, ctx, lang)
    offered = []
    if q is None and "voi" in st.asked and "agentq" in st.asked:
        selected = situational.next_question(st, ctx, lang)
        if selected:
            q, offered = selected
    if q:
        payload = PlanPayload(
            status="need_question",
            date=ctx.day,
            weekday_ja=weekday_ja(ctx.day),
            plan_state=st,
            question=q,
            question_candidates=offered,
        )
        utterance(
            payload,
            state,
            now,
            weather,
            data,
            lang,
            action,
            question_text=q.text if q.key == "values" or q.candidate_id else None,
            hints=(stay_ack,) if stay_ack else (),
        )
        return payload
    return None


def _plan_time_questions(r: _PlanRun) -> Any:
    """出発時刻・日の入りの聞き返し、聞き取りの問い。聞き返す場合は payload を返す。"""
    (
        action,
        ctx,
        data,
        lang,
        now,
        original_action,
        payload,
        repick,
        result,
        special,
        st,
        state,
        stay_ack,
        today,
        warm,
        weather,
    ) = (
        r.action,
        r.ctx,
        r.data,
        r.lang,
        r.now,
        r.original_action,
        r.payload,
        r.repick,
        r.result,
        r.special,
        r.st,
        r.state,
        r.stay_ack,
        r.today,
        r.warm,
        r.weather,
    )
    stated = st.conditions.start_time
    earliest = PlanContext.earliest_for(st.conditions.visit_date.value, now) or EARLIEST_START
    marker = f"start_past:{stated.value}"
    if (
        st.conditions.visit_date.value == today
        and stated.value is not None
        and stated.status in ("confirmed", "inferred")
        and earliest - stated.value >= 30
        and marker not in st.asked
    ):
        st.asked.append(marker)
        push_history(st, "start_past", str(stated.value), None, str(earliest))
        return _start_past_payload(st, stated.value, earliest, lang)

    if (
        _needs_time(st, now)
        and active(st)
        and "voi" in st.asked
        and "stay_custom" not in st.asked
        and "stay" not in st.asked
        and not day_is_over(st, now, data)
        # 終わりを言った人（「15時までに帰りたい」）には滞在の札を出さない。札は終わりを置き換えるので、
        # 出発だけを今までの選び方で聞く（言った時刻を黙って置き換えない）
        and st.conditions.end_time.status not in ("confirmed", "inferred")
    ):
        ctx = PlanContext.build(data, st, now, weather)
        payload = PlanPayload(status="need_question", plan_state=st, question=stay_question(st, ctx, lang))
        utterance(payload, state, now, weather, data, lang, action, question_text=payload.question.text)
        return payload

    force_picker = repick or bool(special and original_action.chip_id == "stay:custom")
    if (force_picker or _needs_time(st, now)) and not (active(st) and day_is_over(st, now, data)):
        return _ask_time_payload(r)

    if day_is_over(st, now, data):
        return _day_over_payload(st, now, data, today, stay_ack or result.change_note, lang)

    if active(st):
        ctx = PlanContext.build(data, st, now, weather)
        active_question = _active_question_payload(r, ctx)
        if active_question is not None:
            return active_question
    r.ctx = ctx
    r.payload = payload
    return _CONTINUE


def _plan_focus(r: _PlanRun) -> Any:
    """中心の体験が組めないときの案内。返す場合は payload。"""
    act, action, alternative, ctx, data, ev, focus_notes, lang, now, st, state, weather = (
        r.act,
        r.action,
        r.alternative,
        r.ctx,
        r.data,
        r.ev,
        r.focus_notes,
        r.lang,
        r.now,
        r.st,
        r.state,
        r.weather,
    )
    focus_notes = []
    if st.focus:
        aid = st.focus
        act = data.activities.get(aid)
        ctx = PlanContext.build(data, st, now, weather)
        if act is not None:
            ev = Evaluator(ctx).all(mode_for(ctx, data.site_of(act).area))[aid]
            slot = next((s for s in (0, 2, 1) if any(k[0] == s for k in ev.placements)), None)
            if is_usable(ev, ctx) and slot is not None:
                st.pinned = {**{s: a for s, a in st.pinned.items() if a != aid}, SLOT_NAMES[slot]: aid}
            else:
                alternative = unavailable(st, ctx, act, ev, lang)
                if alternative:
                    if active(st):
                        utterance(
                            alternative,
                            state,
                            now,
                            weather,
                            data,
                            lang,
                            action,
                            question_text=alternative.question.text,
                        )
                    return alternative
                focus_notes.append(
                    t(
                        "note.focus_unavailable",
                        lang,
                        title=act.name(lang),
                        reason=unavailable_reason(ctx, act, ev, lang),
                    )
                )
        st.focus = None
    r.act = act
    r.alternative = alternative
    r.ctx = ctx
    r.ev = ev
    r.focus_notes = focus_notes
    return _CONTINUE


def _mark_cross_area(st: PlanState, res, data: PlanningData) -> None:
    """組めた行程の、追加・固定した体験が複数の地域にまたがるかを状態に残す（状態から組み直すとき、その体験を地域をまたいで探すため）。"""
    if res.plan is None:
        return
    required = {*st.day.include, *st.pinned.values()}
    st.day.cross_area = (
        len({data.site_of(it.act).area for it in res.plan.items if it.act and it.act.id in required}) > 1
    )


def infer_cross_area(st: PlanState, payload: dict | None, data: PlanningData) -> PlanState:
    """保存した行程から cross_area の印を補う。行程に入っている追加・固定の体験が複数の地域にまたがれば印を立てる。
    保存した状態から組み直す経路（チップ・条件シート・取り消し）が、地域をまたいで追加した体験を探せるように。"""
    if st.day.cross_area or not payload or payload.get("status") != "ok":
        return st
    required = {*st.day.include, *st.pinned.values()}
    placed = (
        {
            s["activity_id"]
            for s in payload.get("slots") or []
            if isinstance(s, dict) and isinstance(s.get("activity_id"), str)
        }
        & required
        & set(data.activities)
    )
    st.day.cross_area = len({data.site_of(data.activities[a]).area for a in placed}) > 1
    return st


def _assemble_with_fallbacks(
    st: PlanState,
    now: datetime,
    weather: WeatherContext | None,
    data: PlanningData,
    previous_payload: PlanPayload | None,
    stable: bool,
) -> tuple[bool, PlanContext, AssembleResult]:
    """1 日を組む。残す体験の指定・固定で組めなければ、それを外して組み直す。残す指定があったかも返す。"""
    if (
        stable
        and previous_payload
        and previous_payload.status == "ok"
        and previous_payload.date == st.conditions.visit_date.value
    ):
        st.day.keep_only = [s.activity_id for s in previous_payload.slots if s.activity_id]
    keeping = st.day.keep_only is not None
    ctx, res = verify.assemble_day(st, now, weather, data)
    _mark_cross_area(st, res, data)
    if keeping and (res.plan is None or not any(it.act for it in res.plan.items)):
        st.day.keep_only = None
        ctx, res = verify.assemble_day(st, now, weather, data)
    if res.plan is None and st.pinned:
        dropped = list(st.pinned.values())
        st.pinned = {}
        ctx, res = verify.assemble_day(st, now, weather, data)
        res.dropped_pins = list(dict.fromkeys([*res.dropped_pins, *dropped]))
    return keeping, ctx, res


def _winter_alternative(
    st: PlanState, res: AssembleResult, now: datetime, weather: WeatherContext | None, data: PlanningData, lang: str
) -> tuple[PlanState, PlanContext, AssembleResult, str] | None:
    """山上が冬期閉鎖で組めないとき、地域の指定を外して組み直す。組めれば（状態・文脈・結果・案内の文）を返す。"""
    if (
        (res.plan is None or not any(it.act for it in res.plan.items))
        and res.winter_road_closed
        and set(res.search_areas) == {"hokodate_blueline"}
    ):
        alternative = st.model_copy(deep=True)
        alternative.excluded_areas = []
        alt_ctx, alt_res = verify.assemble_day(alternative, now, weather, data)
        if alt_res.plan and any(it.act for it in alt_res.plan.items):
            area = render_notes.area_of(alt_res, alt_ctx, lang).name
            return (
                alternative,
                alt_ctx,
                alt_res,
                f"The mountain area is closed for winter, so I planned your day in {area}."
                if lang == "en"
                else f"山上は冬期閉鎖なので、{area}で組みました。",
            )
    return None


def _weather_note(
    weather: WeatherContext | None, ctx: PlanContext, result, state: PlanState, st: PlanState, lang: str
) -> tuple[str | None, str | None]:
    """天気の変化の文を、変化の 1 行に足す。（変化の 1 行, 天気の変化の文）を返し、st に天気の署名を残す。"""
    sig = weather_signature(weather, ctx.day)
    note = result.change_note
    wnote = weather_changed_note(state.weather_sig, sig, lang)
    if wnote and state.conditions.visit_date.value == st.conditions.visit_date.value:
        note = join_notes([note, wnote], lang, t("sep.sentence", lang))
    st.weather_sig = sig
    return note, wnote


def _start_times(
    before: AssembleResult,
    data: PlanningData,
    state: PlanState,
    now: datetime,
    weather: WeatherContext | None,
    lang: str,
) -> dict[str, str]:
    """操作の前のプランの体験ごとの開始時刻を集める。"""
    return {
        s.activity_id: s.start
        for s in render.build_slots(before, PlanContext.build(data, state, now, weather), lang)
        if s.activity_id
    }


def _note_unavailable_experiences(
    st: PlanState, ctx: PlanContext, data: PlanningData, lang: str, focus_notes: list[str]
) -> None:
    """名指しした体験が今は組めないとき、その理由を focus_notes に足す。"""
    # 代替の札を一度出した後も、元の名指しを外したことは返事に残す
    for h in st.history:
        if h.kind == "experience" and h.target == "unavailable" and h.reason in data.activities:
            act = data.activities[h.reason]
            ev = Evaluator(ctx).all(mode_for(ctx, data.site_of(act).area))[act.id]
            if not is_usable(ev, ctx) or not ev.placements:
                note_unavailable = t(
                    "note.focus_unavailable", lang, title=act.name(lang), reason=unavailable_reason(ctx, act, ev, lang)
                )
                if note_unavailable not in focus_notes:
                    focus_notes.append(note_unavailable)


def _plan_assemble(r: _PlanRun) -> Any:
    """組み立て（assemble_day）と天気の変化・変化の1行の準備。"""
    (
        act,
        action,
        adding,
        alternative,
        before,
        ctx,
        cur_slots,
        data,
        ev,
        focus_notes,
        h,
        lang,
        note,
        now,
        previous_payload,
        res,
        result,
        st,
        stable,
        state,
        weather,
        wnote,
    ) = (
        r.act,
        r.action,
        r.adding,
        r.alternative,
        r.before,
        r.ctx,
        r.cur_slots,
        r.data,
        r.ev,
        r.focus_notes,
        r.h,
        r.lang,
        r.note,
        r.now,
        r.previous_payload,
        r.res,
        r.result,
        r.st,
        r.stable,
        r.state,
        r.weather,
        r.wnote,
    )
    keeping, ctx, res = _assemble_with_fallbacks(st, now, weather, data, previous_payload, stable)
    winter = _winter_alternative(st, res, now, weather, data, lang)
    if winter is not None:
        st, ctx, res, winter_note = winter
        focus_notes.append(winter_note)
    if res.dropped_pins:
        st.pinned = {s: a for s, a in st.pinned.items() if a not in res.dropped_pins}
    _note_unavailable_experiences(st, ctx, data, lang, focus_notes)
    note, wnote = _weather_note(weather, ctx, result, state, st, lang)

    adding = action is not None and action.kind == "set_condition" and action.key == "addon"
    if (
        action is not None
        and action.kind not in ("pin", "unpin")
        and not adding
        and not keeping
        and cur_slots
        and res.plan is not None
        and state.conditions.visit_date.value == st.conditions.visit_date.value
    ):
        diff = slot_diff_note(
            cur_slots,
            res,
            data,
            lang,
            before_times=_start_times(before, data, state, now, weather, lang),
        )
        note = join_diff(note, diff, lang)
    elif (
        action is not None
        and cur_slots
        and res.plan is not None
        and state.conditions.visit_date.value != st.conditions.visit_date.value
    ):
        swap = date_swap_note(
            list(cur_slots.values()), [it.act.id for it in res.plan.items if it.act], ctx, data, lang
        )  # 日付を変えて体験が入れ替わった理由
        note = join_notes([note, swap], lang, t("sep.sentence", lang))
    r.act = act
    r.adding = adding
    r.alternative = alternative
    r.ctx = ctx
    r.ev = ev
    r.h = h
    r.note = note
    r.res = res
    r.st = st
    r.wnote = wnote
    return _CONTINUE


def _plan_payload(r: _PlanRun) -> Any:
    """PlanPayload を作り、組めなかった案内を足す。"""
    action, ctx, data, focus_notes, lang, note, now, payload, res, result, slots, st, today, weather = (
        r.action,
        r.ctx,
        r.data,
        r.focus_notes,
        r.lang,
        r.note,
        r.now,
        r.payload,
        r.res,
        r.result,
        r.slots,
        r.st,
        r.today,
        r.weather,
    )
    slots, checks, excluded = [], [], []
    if res.plan is not None:
        slots = render.build_slots(res, ctx, lang)
        lifted = render_notices.lift_common(slots)
        checks = render_notices.day_checks(res, ctx, slots, lifted, lang)
        placed = {s.activity_id for s in slots if s.activity_id}
        excluded = render_notes.build_excluded(res, ctx, placed, lang)
    else:
        excluded = render_notes.build_excluded(res, ctx, set(), lang)
    weather_sum = render_assumptions.weather_summary(res, ctx, lang)
    mode = res.plan.mode if res.plan else "fair"
    if active(st):
        st.asked.append("intake_done")
    payload = PlanPayload(
        status="ok" if res.plan and any(it.act for it in res.plan.items) else "no_plan",
        theme=render.theme(res, ctx, lang),
        date=ctx.day,
        weekday_ja=weekday_ja(ctx.day),
        area=render_notes.area_of(res, ctx, lang),
        assumptions=[
            *render_assumptions.assumptions(st, today, data, lang),
            render_assumptions.weather_assumption(weather_sum, mode, lang),
        ],
        slots=slots,
        excluded=excluded,
        day_checks=checks,
        weather=weather_sum,
        mode=mode,
        date_chips=render_assumptions.date_chips(today, lang=lang) if res.plan is None else [],
        chips=render_assumptions.chips(res, ctx, result.extra_chips, lang),
        change_note=note,
        notes=[*focus_notes, *render_notes.notes(res, ctx, lang)],
        decisions=render_decisions.decisions(res, ctx, st, weather_sum, excluded, slots, lang),
        question=(
            None
            if st.intake or (action is not None and action.kind in ("undo", "restore"))
            else intake_cards.question(st, res, ctx, lang)
        ),
        plan_state=st,
    )

    if payload.status == "no_plan":
        _no_plan_advice(payload, st, res, now, weather, data, lang)

    if res.plan and st.day.addon and st.day.addon not in {it.act.id for it in res.plan.items if it.act}:
        payload.change_note = t("addon.unavailable", lang)
        st.day.addon = None
    r.payload = payload
    r.slots = slots
    return _CONTINUE


def _offer_addon(payload: PlanPayload, res, ctx, data: PlanningData, lang: str) -> None:
    """時間が余るプランに、寄り道の候補を 1 件足す。"""
    if res.plan and ctx.end - ctx.start >= 360 and spare_minutes(res.plan, ctx) >= 90:
        options = []
        for candidate, extra, travel in extensions(res.plan, ctx, Evaluator(ctx), offer=True):
            if verify_plan(candidate, ctx):
                continue
            a = candidate.items[-1].act
            tags = data.value_tags.get(a.id, {})
            match = max((tags.get(v, 0) for v in ctx.chosen_values), default=0)
            if ctx.chosen_values and match < 1:
                continue  # 選んだ価値に合わない寄り道は勧めない（のんびりの人に乗馬など）
            options.append(
                (
                    (
                        -int(match >= 1),
                        -int(match >= 2),
                        extra,
                        candidate.items[-1].end - candidate.items[-1].begin,
                        a.id,
                    ),
                    a,
                    travel,
                )
            )
        if options:
            _, a, travel = min(options, key=lambda x: x[0])
            returning = bool(return_point(ctx))
            sentence = t(
                "addon.offer" if returning else "addon.offer_open",
                lang,
                time=clock_label(round5(ctx.end - spare_minutes(res.plan, ctx)), lang),
                title=a.name(lang),
                travel=(
                    t("addon.nearby", lang)
                    if round5(travel) < 5
                    else t("addon.car" if ctx.has_car else "addon.travel", lang, n=round5(travel))
                ),
                duration=render_reason.duration_label(a, lang),
            )
            payload.addon_offer = AddonOffer(
                activity_id=a.id,
                sentence=sentence,
                action=PlanAction(kind="set_condition", key="addon", value=a.id),
                spare_minutes=spare_minutes(res.plan, ctx),
            )


def _note_single_experience(payload: PlanPayload, res, ctx: PlanContext, st: PlanState, lang: str) -> None:
    """体験が 1 件だけで時間が空くプランに、1 件の理由と空き時間の注記を足す。"""
    if (
        res.plan
        and sum(bool(it.act) for it in res.plan.items) <= 1
        and ctx.end - ctx.start >= 180
        and (spare_minutes(res.plan, ctx) >= 60 or payload.mode == "rain")
    ):
        if payload.mode == "rain":
            reason = (
                "Rain limits the available experiences and travel time."
                if lang == "en"
                else "雨の日に入れられる体験と移動時間が限られるため、体験は1件です。"
            )
        elif not ctx.has_car:
            reason = (
                "The plan has one experience after allowing for travel without a car."
                if lang == "en"
                else "車なしの移動時間を考慮したため、体験は1件です。"
            )
        else:
            reason = (
                "The plan has one experience after considering opening hours, travel time and your conditions."
                if lang == "en"
                else "この地域の営業時間・移動時間と今回の条件を考慮したため、体験は1件です。"
            )
        payload.notes.append(reason)
        if not payload.addon_offer:
            last = max(res.plan.items, key=lambda it: it.end)
            travel = assemble.travel_leg(ctx, item_site(last), None)[0] if return_point(st) else 0
            free = clock_label(last.end + travel, lang)
            payload.notes.append(f"The time after {free} is free." if lang == "en" else f"{free}以降は空いています。")


def _add_departure(payload: PlanPayload, res, ctx: PlanContext, st: PlanState, data: PlanningData, lang: str) -> None:
    """出発地があるとき、出発と帰りの行程（時刻・移動時間）を payload に足す。"""
    if st.origin:
        located = [it for it in res.plan.items if item_site(it)] if res.plan else []
        first = located[0] if located else None
        payload.departure = Departure(
            label=state_origin_label(st.origin, data, lang),
            time=render.hm(ctx.start),
            travel_minutes=first.travel if first else None,
            travel_estimated=first.travel_est if first else False,
        )
        if located and return_point(st):
            last = located[-1]
            m, estimated = assemble.travel_leg(ctx, item_site(last), None)
            payload.return_leg = ReturnLeg(
                label=state_origin_label(return_point(st), data, lang),
                time=render.hm(last.end + m),
                travel_minutes=m,
                travel_estimated=estimated,
            )


def _apply_outcome_notes(r: _PlanRun, payload: PlanPayload, action: PlanAction) -> list:
    """直した結果の変化の 1 行を payload に付ける。依頼の組（key, value）を返す。"""
    before, cur_slots, data, lang, now, requests, res, result, st, state, weather, wnote = (
        r.before,
        r.cur_slots,
        r.data,
        r.lang,
        r.now,
        r.requests,
        r.res,
        r.result,
        r.st,
        r.state,
        r.weather,
        r.wnote,
    )
    from types import SimpleNamespace

    requests = (
        [(action.key, action.value)]
        if action.kind == "set_condition"
        else [(i.key, i.value) for i in action.items or []]
        if action.kind == "set_conditions"
        else []
    )
    previous = SimpleNamespace(slots=render.build_slots(before, PlanContext.build(data, state, now, weather), lang))
    targets = dict(st.day.counts)
    outcome = outcome_notes(previous, payload, requests, targets, data, lang, count_unavailable=res.count_unavailable)
    if outcome:
        generic = {t("change.day." + key, lang) for key, _ in requests if key}
        generic.update(
            t("change.day.count", lang, period=t("slot." + p, lang), count=targets.get(p, 0))
            for p in ("morning", "afternoon")
        )
        generic.update(
            t("change.day.lunch_position_to", lang, position=t("lunch.position." + p, lang))
            for p in ("morning", "afternoon", "between")
        )
        remaining = [n for n in (result.change_note or "").split("・") if n not in generic]
        payload.change_note = join_notes([outcome, *remaining, wnote], lang)
        if any(k.startswith("count_") for k, _ in requests):
            # 変化の1行が「入らなかった」を言うので、同じ意味の注記（note.count_unavailable）を重ねない
            payload.notes = [n for n in payload.notes if n != t("note.count_unavailable", lang)]
    return requests


def _plan_decorate(r: _PlanRun) -> Any:
    """余り時間・同行者・出発地・件数などを足して payload を返す。"""
    (
        _,
        a,
        action,
        adding,
        before,
        ctx,
        cur_slots,
        data,
        lang,
        now,
        payload,
        previous_payload,
        requests,
        res,
        result,
        slots,
        st,
        stable,
        state,
        stay_ack,
        weather,
        wnote,
    ) = (
        r._,
        r.a,
        r.action,
        r.adding,
        r.before,
        r.ctx,
        r.cur_slots,
        r.data,
        r.lang,
        r.now,
        r.payload,
        r.previous_payload,
        r.requests,
        r.res,
        r.result,
        r.slots,
        r.st,
        r.stable,
        r.state,
        r.stay_ack,
        r.weather,
        r.wnote,
    )
    _offer_addon(payload, res, ctx, data, lang)

    _note_single_experience(payload, res, ctx, st, lang)

    payload.notes = list(dict.fromkeys(payload.notes))
    if payload.status == "ok":
        payload.travel_note = render_notes.travel_note(ctx, lang)
    _add_departure(payload, res, ctx, st, data, lang)
    if stay_ack and not active(st) and stay_ack not in (payload.change_note or ""):
        payload.change_note = stay_ack

    if action and cur_slots:
        requests = _apply_outcome_notes(r, payload, action)
    if adding and res.plan and st.day.addon:
        added = data.activities[st.day.addon]
        end = (
            payload.return_leg.time if payload.return_leg else render.hm(max(it.end for it in res.plan.items if it.act))
        )
        payload.change_note = join_notes([t("addon.added", lang, title=added.name(lang), time=end), wnote], lang)
    # 達成できなかった保存済みの目標が、あとの直しを左右し続けないようにする
    if st.day.counts:
        for period, target in list(st.day.counts.items()):
            actual = sum(s.slot == period and bool(s.activity_id) for s in slots)
            if actual < target:
                st.day.counts[period] = actual
    if stable and previous_payload and previous_payload.status == "ok" and payload.status == "ok":
        payload.change_note = logistics_note(previous_payload, payload, [k for k, _ in requests], data, lang)
    return payload


def _plan(
    state: PlanState,
    now: datetime,
    weather: WeatherContext | None,
    action: PlanAction | None = None,
    data: PlanningData | None = None,
    lang: str = "ja",
) -> PlanPayload:
    """状態（と操作）からプランを組む。lang は出力の文（規則の文・確認先）の言語だけを選ぶ（判定には使わない）。"""
    r = _PlanRun(state, now, weather, action, data, lang)
    # 段を順に走らせる。聞き返し・案内で終わる段は PlanPayload を返し、そこで打ち切る（_CONTINUE なら次の段へ）
    for step in (
        _plan_start,
        _plan_apply_action,
        _plan_intake_questions,
        _plan_time_questions,
        _plan_focus,
        _plan_assemble,
        _plan_payload,
        _plan_decorate,
    ):
        result = step(r)
        if result is not _CONTINUE:
            return result
    raise AssertionError("最後の段（_plan_decorate）は必ず payload を返す")


async def build_plan(
    state: PlanState,
    action: PlanAction | None = None,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
    lang: str = "ja",
) -> PlanPayload:
    """気象庁の取得（キャッシュつき・例外を投げない）を挟んでプランを組む。"""
    s = settings or get_settings()
    now = now or datetime.now(JST)
    weather = await fetch_weather_context(settings=s)
    data = get_planning_data(s)
    return attach_dismissed(plan(state, now, weather, action, data=data, lang=lang), data, lang)


def rebuild_for_direction(shown, key, now, weather, data, lang):
    state = shown.plan_state.model_copy(deep=True)
    ids = list(dict.fromkeys(s.activity_id for s in shown.slots if s.activity_id))
    levels = ["easy", "normal", "hard"]
    level = levels.index(state.conditions.effort.value)
    en = lang == "en"
    action = None
    original_dismissed = list(state.dismissed)
    if key in ("relaxed", "active"):
        target = levels[max(0, level - 1) if key == "relaxed" else min(2, level + 1)]
        action = PlanAction(kind="set_condition", key="effort", value=target)
        if key == "relaxed" and len(ids) > 1:
            protected = set(state.pinned.values())
            removable = max(
                (a for a in ids if a not in protected),
                key=lambda a: (data.activities[a].difficulty, data.activities[a].fitness, ids.index(a)),
                default=None,
            )
            if removable:
                state.day.keep_only = [a for a in ids if a != removable]
        note = (
            ("I made a more relaxed plan" if en else "ゆったりめの案を組みました")
            if key == "relaxed"
            else ("I made a more active plan" if en else "体を動かす案を組みました")
        )
    elif key == "rain":
        action = PlanAction(kind="set_condition", key="weather_mode", value="rain")
        note = "I made a plan for rain" if en else "雨でも楽しめる案を組みました"
    elif key.startswith("interest:") and key[9:] in data.tag_labels:
        tag = key[9:]
        action = PlanAction(kind="chip", chip_id="more:" + tag)
        label = tag_label(data, tag, lang)
        note = "I made a plan with more " + label if en else label + "を楽しむ案を組みました"
    elif key == "surprise":
        # この組み直しだけ除外し、嫌いな体験としては保存しない。
        protected = set(state.pinned.values())
        state.dismissed += [
            Dismissed(id=a, automatic=True)
            for a in ids
            if a not in protected and a not in {d.id for d in state.dismissed}
        ]
        note = "I made a different combination" if en else "別の組み合わせの案を組みました"
    else:
        raise ActionError("Unknown proposal direction")
    result = plan(state, now, weather, action=action, data=data, lang=lang)
    result.plan_state.dismissed = original_dismissed
    if result.status == "ok":
        if key == "rain" and _activity_ids(result) == _activity_ids(shown):
            note = _rain_unchanged_note(result, data, lang)  # 行程が変わらないのに「組みました」とは言わない
        result.proposal_note = note[:24]
        if key == "rain" and _activity_ids(result) != _activity_ids(shown):
            note += (". " if en else "。") + describe_change(
                shown, result, data, lang
            )  # 行程が変わったら、何を替えたかも言う
        result.change_note = note
    return result


def _activity_ids(payload) -> list:
    return [s.activity_id for s in payload.slots if s.activity_id]


def _rain_unchanged_note(result, data, lang: str) -> str:
    """雨の前提で組み直しても行程が同じとき（選んだ体験は残す・どれも雨でも可）の文。屋外の体験は名前を出して注意する。"""
    outdoor = [
        s.title for s in result.slots if s.activity_id and data.activities[s.activity_id].indoor_outdoor == "outdoor"
    ]
    if lang == "en":
        note = "No change for rain. I checked the plan: these experiences are fine in the rain."
        return note + (f" Outdoors: {'; '.join(outdoor)}. Bring rain gear and mind your footing." if outdoor else "")
    note = "雨の日の前提で見直しましたが、今の行程は雨でも楽しめる体験なので変えていません。"
    return note + (f"屋外の{'、'.join(outdoor)}は、雨具と足元に気をつけてください。" if outdoor else "")
