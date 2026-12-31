"""表示中のプランに対する plan_day の段：地域・別の案・直し・到着地・質問への答え。
どの段も、返せるときは payload を返し、先へ進むときは None を返す。
"""

from __future__ import annotations

import re
import unicodedata

from app.clients.jma_client import fetch_weather_context
from app.schemas.plan import PlanAction, PlanPayload
from app.usecases.answers.consultation_answers import rebuild_areas
from app.usecases.i18n import t as tr
from app.usecases.planning.apply.condition_phrases import condition_only, read_conditions
from app.usecases.planning.apply.preferences import push_edit, push_history
from app.usecases.planning.core.dates import SunTimes, find_date_phrases, find_period, parse_time_text
from app.usecases.planning.core.origin import destination_phrase, same_point, stated_destination, stated_origin
from app.usecases.planning.core.plan_view import activities
from app.usecases.planning.core.turn_args import EditOutcome, EditSpec, PlanDayArgs, PlanTurn
from app.usecases.planning.read.condition_mentions import DAY_TRIP_ONLY, car_mention
from app.usecases.planning.read.date_proposals import period_date_chips, proposes_date, resolve_date, turn_anchor
from app.usecases.planning.read.day_shape import day_shape_actions
from app.usecases.planning.read.edit_parse import (
    EditContext,
    edit_answer,
    is_plan_question,
    mentioned_activities,
    parse_edit,
    resolve_reference,
)
from app.usecases.planning.read.edit_request import (
    COUNT_PERIODS,
    PlanEditOp,
    absent_kind_removal,
    boundary_request,
    from_spec,
    ops_from_text,
)
from app.usecases.planning.read.edit_request import edit_context as edit_context
from app.usecases.planning.read.matching import evidence_ok
from app.usecases.planning.read.preference_mentions import named_effort
from app.usecases.planning.read.request_kind import (
    YES,
    asks_about_shown_plan,
    declined,
    is_question,
    lunch_request,
    short_reply,
    wants_another_plan,
)
from app.usecases.planning.run import edit_unchanged_replies, engine
from app.usecases.planning.run.engine import plan
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.plan_readers import normal_plan_readers, only_date_changed, recognized_plan_request
from app.usecases.planning.run.stage_context import RunContext
from app.usecases.planning.write import directions
from app.usecases.planning.write.change_notes import logistics_note


async def redirect_shown_plan(ctx: RunContext) -> PlanPayload | None:
    """表示中のプランがあるとき、地域の変更と「別の案」の方向の指定は、専用の組み直しで返す。"""
    data, lang, now, s = ctx.data, ctx.lang, ctx.now, ctx.s
    selected_areas, shown, turn = ctx.selected_areas, ctx.shown, ctx.turn
    if shown is not None and shown.status == "ok" and selected_areas is not None:
        return rebuild_areas(turn, selected_areas, data)
    if shown is not None and (
        (shown.status == "ok" and directions.requested(turn.user_text))
        or (shown.question and shown.question.key == "proposal_direction")
    ):
        selected = directions.direction(turn.user_text)
        if selected:
            weather = turn.weather if turn.weather is not None else await fetch_weather_context(settings=s)
            payload = engine.rebuild_for_direction(shown, selected, now, weather, data, lang)
            turn.payloads.append(payload)
            return payload
        if (
            not directions.direction(turn.user_text)
            and not mentioned_activities(turn.user_text, data)
            and not car_mention(turn.user_text)
            and not find_date_phrases(turn.user_text, now.date(), turn_anchor(turn))
            and not named_effort(turn.user_text)
        ):
            payload = shown.model_copy(deep=True)
            payload.status = "need_question"
            payload.question = directions.question(shown, data, lang)
            payload.change_note = None
            payload.notes = []
            turn.payloads.append(payload)
            return payload
    return None


async def answer_question_on_shown(ctx: RunContext) -> PlanPayload | None:
    """表示中のプランへの質問は、組み直さず表示中のプランを返す。"""
    lang, shown, turn = ctx.lang, ctx.shown, ctx.turn
    if (
        (
            turn.ask_only
            or is_plan_question(turn.user_text)
            or (is_question(turn.user_text) and not recognized_plan_request(turn))
        )
        and shown is not None
        and shown.status == "ok"
    ):
        turn.question = True
        if DAY_TRIP_ONLY.search(unicodedata.normalize("NFKC", turn.user_text).lower()):
            turn.hints.append(tr("answer.day_trip_only", lang))
        return shown
    return None


def _is_direct_edit(direct_ops: list[PlanEditOp], turn: PlanTurn, data, shown: PlanPayload | None) -> bool:
    """表示中の場所を名指しした入れ替え・移動など、好みでなく直しとして読む頼みがあるか。"""
    return any(
        o.kind
        in (
            "sea",
            "other",
            "indoor",
            "scenic",
            "short_walk",
            "water_break",
            "relaxed",
            "one",
            "longer",
            "earlier",
            "local",
            "none",
            "shorter",
        )
        or (o.op == "set_lunch" and "景色" in turn.user_text)
        or (o.op in ("replace", "move") and o.target)
        or (
            o.op in ("add", "remove")
            and o.kind
            and not o.target
            and (boundary_request(turn.user_text, data) or absent_kind_removal(turn.user_text, shown, data))
        )
        or (o.op == "set_lunch" and (o.target or lunch_request(turn.user_text)))
        or (o.op == "more" and o.when in ("morning", "afternoon") and not o.kind)
        or (o.op == "fewer" and re.search(r"ゆったり|詰まっている", turn.user_text))
        for o in direct_ops
    )


def _read_edit_spec(shown: PlanPayload, turn: PlanTurn, args: PlanDayArgs, data, lang: str, prev) -> EditSpec | None:
    """表示中のプランへの直しの頼みを、答え・言い回し・LLM の読み・件数の言い方の順に spec へ読む。"""
    spec = edit_answer(shown, turn.user_text)
    if spec is None:
        spec = parse_edit(
            turn.user_text, edit_context(shown, turn), data, lang, llm=args.edit.model_dump() if args.edit else None
        )
    if (
        spec is None
        and ("移しましょうか？" in turn.prev_assistant or "Shall I move it to the evening?" in turn.prev_assistant)
        and short_reply(turn.user_text) in YES
    ):
        target = resolve_reference(
            "",
            EditContext(shown_ids=list(activities(shown)), shown_titles={}, prev_assistant=turn.prev_assistant),
            data,
        )
        if target:
            spec = EditSpec(op="move", target=target, when="evening")
    if spec is None:
        counts = day_shape_actions(
            turn.user_text,
            data,
            prev,
            {f"{x.slot}#{i}": x.activity_id for i, x in enumerate(shown.slots) if x.activity_id},
        )
        more = next((key for key, value in counts if key.startswith("count_") and value == "+1"), None)
        if more:
            spec = EditSpec(op="add_one", when=COUNT_PERIODS.get(more[6:]))
    return spec


def _keep_plan_payload(shown: PlanPayload, turn: PlanTurn, lang: str) -> PlanPayload:
    """「このままで」と答えたときの、プランを変えない応答を組んで記録する。"""
    payload = shown.model_copy(deep=True)
    payload.question = None
    payload.first_ok = False
    payload.change_note = "OK, keeping the plan as it is." if lang == "en" else "では、このままにします。"
    push_edit(payload.plan_state, "keep:", "applied", {}, payload.change_note)
    turn.edit = EditOutcome("applied", payload, payload.change_note, "already", [])
    turn.payloads.append(payload)
    return payload


async def edit_shown_plan(ctx: RunContext) -> PlanPayload | None:
    """表示中のプランへの直しの依頼を読んで操作として実行する（実行しないときは spec を決めて先へ）。"""
    args, data, lang, now = ctx.args, ctx.data, ctx.lang, ctx.now
    prev, s, shown, turn = ctx.prev, ctx.s, ctx.shown, ctx.turn
    spec = None
    condition_turn = bool(stated_destination(turn.user_text, data, lang)) or (
        condition_only(turn.user_text, now.date()) and not is_question(turn.user_text)
    )
    direct_ops = [] if condition_turn else ops_from_text(turn.user_text, turn)
    mixed_conditions = bool(direct_ops and read_conditions(turn.user_text))
    # 表示中の場所を名指しした入れ替え・移動（「温泉の代わりに滝や湧き水を」「温泉は最後にして」）は、
    # 関心の語を含んでも好みの経路にしない（好みとして組み直すと「多めにしました」の記録だけが残る）
    direct_edit = _is_direct_edit(direct_ops, turn, data, shown)
    # 別の日の語句（発話にあり、表示中と別の日に解ける）があるときだけ直しにしない。LLM が表示中の日付を
    # date_text に写しただけの回（例：「入浴の他に自然体験を…」）は直しのまま
    if not args.date_text and proposes_date(turn.user_text, now.date(), turn_anchor(turn)):
        args = args.model_copy(update={"date_text": turn.user_text})
    other_date = bool(
        args.date_text
        and args.date_text in turn.user_text
        and shown is not None
        and resolve_date(args.date_text, turn.user_text, now.date(), turn_anchor(turn)) not in (None, shown.date)
    )
    # 出した確認の問い（「延ばす」「あぽん西浜を足す」）への「はい」「延ばしてください」は、その操作を実行する答え。
    # 条件や別の直しとして読み替えない（読み替えると「延ばしてください」が帰りの上限を動かすだけで、問いの操作が実行されない）
    answers_offer = shown is not None and shown.status == "ok" and _answers_offer(shown, turn.user_text, data)
    if (
        shown is not None
        and shown.status == "ok"
        and (not other_date or mixed_conditions)
        and not wants_another_plan(turn.user_text, date_changed=False)
        and not condition_turn
        and (mixed_conditions or direct_edit or answers_offer or not normal_plan_readers(turn))
    ):
        # 表示中の行程への操作は同じ検証・返答の入口を通す
        edit_ops = ops_from_text(turn.user_text, turn)
        if not edit_ops:
            for name in ("start", "end"):
                phrase = getattr(args, name + "_text")
                if phrase and evidence_ok(phrase, turn.user_text):
                    edit_ops.append(PlanEditOp(op="set_start" if name == "start" else "set_end", time=phrase))
        if edit_ops and edit_answer(shown, turn.user_text) is None:
            if turn.weather is None:
                turn.weather = await fetch_weather_context(settings=s)
            return run_plan_edit(edit_ops, turn, s, user_text=turn.user_text)
        if shown.question and shown.question.kind == "edit" and declined(turn.user_text):
            return _keep_plan_payload(shown, turn, lang)
        spec = _read_edit_spec(shown, turn, args, data, lang, prev)
        if spec is not None:
            args = args.model_copy(update={"interest_changes": []})
    ctx.args = args
    ctx.other_date = other_date
    ctx.spec = spec
    return None


def _answers_offer(shown: PlanPayload, text: str, data) -> bool:
    """出した確認の問いの選択肢（edit）への短い返事か。別の体験や時刻を言い足した文（「はい、温泉も外して」）は答えにしない。"""
    spec = edit_answer(shown, text)
    if spec is None:
        return False
    offered = {spec.target, *spec.keep}
    return all(a in offered for a in mentioned_activities(text, data)) and not parse_time_text(
        text, SunTimes(0, 0, 0, 0)
    )


async def destination_and_origin(ctx: RunContext) -> PlanPayload | None:
    """出発地・到着地の言い方を状態に当て、到着地の変更は専用の短い返答で返す。"""
    applied, data, lang, now = ctx.applied, ctx.data, ctx.lang, ctx.now
    s, shown, turn = ctx.s, ctx.shown, ctx.turn
    origin = stated_origin(turn.user_text, data, lang)
    if origin:
        applied.state.origin = origin
    destination = stated_destination(turn.user_text, data, lang)
    phrase = destination_phrase(turn.user_text)
    if phrase and destination is None and shown:
        payload = shown.model_copy(deep=True)
        text = (
            f"I couldn't find the destination '{phrase}'. Please give a station or roadside station name."
            if lang == "en"
            else f"到着地の「{phrase}」が見つかりませんでした。駅や道の駅の名前で教えてください。"
        )
        payload.change_note = text
        turn.edit = EditOutcome("applied", payload, text, "destination", [])
        turn.question = False
        turn.payloads.append(payload)
        return payload
    if destination:
        applied.state.destination = None if same_point(destination, applied.state.origin) else destination
        if applied.state.origin:
            applied.state.origin.return_trip = True
        push_history(applied.state, "destination", destination.ref, "chat", None)
        if shown and shown.status in ("ok", "no_plan"):
            # 表示中の行程への到着地変更は、直しと同じ短い返答にする。
            weather = turn.weather if turn.weather is not None else await fetch_weather_context(settings=s)
            # 到着地の専用経路でも、表示中の体験だけを組み直す
            stable = shown.status == "ok" and shown.date == applied.state.conditions.visit_date.value
            if stable:
                applied.state.day.keep_only = [s.activity_id for s in shown.slots if s.activity_id]
            payload = plan(
                applied.state,
                now,
                weather,
                PlanAction(kind="set_condition", key="destination", value=destination.ref or destination.label),
                data=data,
                lang=lang,
            )
            arrival = payload.return_leg.time if payload.return_leg else None
            text = (
                f"Set the return destination to {destination.label}"
                if lang == "en"
                else f"帰りは{destination.label}までにしました"
            )
            text += (
                (f" (arrival {arrival})." if lang == "en" else f"（帰着 {arrival}）。")
                if arrival
                else ("." if lang == "en" else "。")
            )
            if payload.status != "ok":
                text += (
                    " I could not fit an itinerary within these conditions."
                    if lang == "en"
                    else "この条件に収まる行程は見つかりませんでした。"
                )
            if stable and payload.status == "ok":
                keys = ["destination" if applied.state.destination else "destination_same"]
                text = logistics_note(shown, payload, keys, data, lang)
            payload.change_note = text
            push_edit(payload.plan_state, "destination", "applied", {}, text)
            turn.edit = EditOutcome("applied", payload, text, "destination", [])
            turn.question = False
            turn.payloads.append(payload)
            return payload
    return None


async def spec_edit(ctx: RunContext) -> PlanPayload | None:
    """直しの操作が決まっていれば、好みは観測せずその操作で組み直して返す。"""
    applied, prev, s, spec = ctx.applied, ctx.prev, ctx.s, ctx.spec
    turn = ctx.turn
    if spec is not None:
        turn.question = False
        # 好みの観測は直しの依頼には当てない。条件の変更は維持する。
        applied.state.interests = prev.model_copy(deep=True).interests
        applied.state.values = prev.model_copy(deep=True).values
        applied.state.chosen_values = list(prev.chosen_values)
        # 一日の形（件数・お昼）の言葉も直しの側で当てる（案を出すだけのターンで件数を変えない）
        applied.state.day = prev.day.model_copy(deep=True)
        edit_weather = turn.weather if turn.weather is not None else await fetch_weather_context(settings=s)
        turn.weather = edit_weather
        return run_plan_edit([from_spec(spec)], turn, s, user_text=turn.user_text)
    return None


async def ask_date_on_shown(ctx: RunContext) -> PlanPayload | None:
    """表示中のプランがあるときの日付の聞き返し（過ぎた日・「次の火曜」・「1月中旬」）は、問いを出すだけでプランと日付を変えない。"""
    shown, turn = ctx.shown, ctx.turn
    if shown is None or shown.status != "ok" or not shown.slots:
        return None
    choices = ctx.applied.state.pending_date_choices
    if choices:
        return edit_unchanged_replies.date_question(turn, shown, choices, ctx.now.date())
    if (
        shown.date is None
        or ctx.applied.state.conditions.visit_date.value is not None
        or wants_another_plan(turn.user_text, date_changed=True)
    ):
        return None  # 「来週のプランも作って」は新しい相談の勧め（keep_shown_plan）
    today = ctx.now.date()
    period = find_period(turn.user_text, today) or find_period(ctx.args.date_text, today)
    chips = period_date_chips(period, today, lang=ctx.lang) if period is not None else []
    return (
        edit_unchanged_replies.period_question(turn, shown, period.label, chips)
        if period is not None and chips
        else None
    )


async def keep_shown_plan(ctx: RunContext) -> PlanPayload | None:
    """新しい相談・変更のない事実質問・日付だけの質問は、組み直さず表示中のプランを返す。"""
    applied, args, data, now = ctx.applied, ctx.args, ctx.data, ctx.now
    prev, shown, turn = ctx.prev, ctx.shown, ctx.turn
    turn.question = False
    if turn.plan_payload is not None and shown is not None:
        new_day = applied.state.conditions.visit_date.value
        other_day = (bool(args.date_text) and new_day is not None and new_day != shown.date) or (
            # 幅のある別の期間で日付を未定に戻した（「来週のプランも作って」は追加の相談になる）
            shown.date is not None and new_day is None and prev.conditions.visit_date.value is not None
        )
        if (
            shown.status == "ok"
            and shown.date is not None
            and wants_another_plan(turn.user_text, date_changed=other_day)
        ):
            # 新しい相談（「別の日のプランも作って」）：組み直さず、新しい相談を勧める。プランは変えない
            # （router は変わっていない payload を保存しない：turn_prep.same_plan）。追加の合図の無い
            # 日付の変更（「やっぱり明日にする」）は下の通常の経路で組み直す
            payload = shown.model_copy(deep=True, update={"suggest_new_conversation": True, "change_note": None})
            turn.payloads.append(payload)
            return payload
        if (
            shown.status not in ("need_experience", "need_question")
            and not applied.changed
            and not applied.chips
            and not applied.warnings
            and not args.date_text
            and (asks_about_shown_plan(turn.user_text, now.date()) or is_question(turn.user_text))
        ):
            # 表示中のプランへの質問・変更のない事実質問：何も変わらない plan_day は組み直さず、積まない
            # （plan イベントが出ない＝保存もされない）。ツールは今のプランの要約と検索の指示を返す
            turn.question = True
            return shown
        if (
            shown.status == "ok"
            and args.date_text
            and asks_about_shown_plan(turn.user_text, now.date())
            and not proposes_date(turn.user_text, now.date(), turn_anchor(turn))
            and only_date_changed(args, prev, turn.user_text, now, data)
        ):
            # 日付の語句のある質問（「明日も晴れますか」）で LLM が date_text を埋めても、日付の変更として
            # 組み直さない（固定・時刻を外さない）。日付のほかに何も変わらないときだけ。「明日はどう？」
            # 「明日にできますか」のような日付の提案は上の通常の経路で組み直す
            turn.question = True
            return shown
    return None
