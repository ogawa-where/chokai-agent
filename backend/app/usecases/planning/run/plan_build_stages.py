"""プランを組み直す plan_day の段：引数の照合から、計画エンジンでの組み直し、変化の1行の組み立てまで。
どの段も、返せるときは payload を返し、先へ進むときは None を返す。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal, cast

from app.clients.jma_client import fetch_weather_context
from app.schemas.plan import Interest, InterestTag, PlanAction, PlanPayload, Question, QuestionOption
from app.usecases.dialogue.plan_day_routing import clarification_payload, with_pending_card
from app.usecases.i18n import t as tr
from app.usecases.planning.apply.apply_args import apply_args, without_area
from app.usecases.planning.apply.args_context import logger
from app.usecases.planning.apply.condition_phrases import condition_only, read_conditions
from app.usecases.planning.apply.intake_answer import remarks
from app.usecases.planning.apply.preferences import W_CHIP, observe, push_edit, push_history
from app.usecases.planning.apply.restore import attach_dismissed
from app.usecases.planning.apply.stay import stay_question
from app.usecases.planning.core.dates import parse_time_text, sun_times
from app.usecases.planning.core.plan_context import PlanContext, tag_label
from app.usecases.planning.core.plan_context import active as intake_active
from app.usecases.planning.core.plan_view import activities, describe_change, title
from app.usecases.planning.core.turn_args import EditOutcome, EditSpec
from app.usecases.planning.read.area_mentions import area_mention
from app.usecases.planning.read.date_proposals import apply_period_chips, carry_period, looks_like_time_proposal
from app.usecases.planning.read.day_shape import day_shape_actions
from app.usecases.planning.read.edit_parse import mentioned_activities, mentions
from app.usecases.planning.read.edit_request import COUNT_PERIODS
from app.usecases.planning.read.matching import mention_terms
from app.usecases.planning.read.preference_mentions import INTEREST_WORDS, en_word, mask_place_names
from app.usecases.planning.read.request_kind import FACT_WORDS, asks_fact_beyond_plan, bare_recommendation, is_question
from app.usecases.planning.run import edit_unchanged_replies
from app.usecases.planning.run.engine import build_plan, plan
from app.usecases.planning.run.pending_answers import finalize_turn_question, remember_intake_names
from app.usecases.planning.run.plan_edit import guard_rebuild, run_edit
from app.usecases.planning.run.stage_context import RunContext
from app.usecases.planning.write import experience, render_assumptions
from app.usecases.planning.write.answer_text import bare_question, plan_answer_text
from app.usecases.planning.write.change_notes import (
    date_swap_note,
    diff_note,
    join_diff,
    join_notes,
    logistics_note,
    logistics_only,
    outcome_notes,
)
from app.usecases.planning.write.condition_text import natural_condition_note
from app.usecases.planning.write.intake_cards import utterance, values_question


async def prepare_shown_names_and_time(ctx: RunContext) -> None:
    """表示中の名前（好みにしない語）と、時刻の提案かどうかを決める。"""
    args, asking, data, now = ctx.args, ctx.asking, ctx.data, ctx.now
    prev, shown, spec, turn = ctx.prev, ctx.shown, ctx.spec, ctx.turn
    # 表示名・別名・場所名の中だけのタグ語は好みにしない
    shown_names: list[str] = []
    for slot in shown.slots if shown else ():
        activity = data.activities.get(slot.activity_id or "")
        if activity is not None:
            shown_names.extend([slot.title, activity.title, activity.name("en"), *(activity.raw.get("aliases") or [])])
            shown_names.extend(data.sites[sid].name for sid in activity.site_ids if sid in data.sites)
    if shown is not None and shown.status == "need_experience" and shown.question:
        for option in shown.question.options:
            activity = data.activities.get(option.activity_id or "")
            if activity is not None:
                title_terms, site_terms = mention_terms(activity, data)
                shown_names.extend(title_terms | site_terms)
    # 時刻の提案（「from 2 pm」「14時から」）は、表示中のプランがあっても発話から読む（LLM の start_text が無い回の保険）
    time_proposal = (
        turn.plan_payload is not None
        and not asking
        and looks_like_time_proposal(turn.user_text, sun_times(prev.conditions.visit_date.value or now.date()))
    )
    # 「Let's start early afternoon」「やっぱり10時から」で LLM が start_text を入れない回がある。
    # 表示中のプランへの問いでない発話に、出発・終了の語句が解けて、LLM の時刻が無ければ発話を読む
    if (
        not time_proposal
        and turn.plan_payload is not None
        and not asking
        and spec is None
        and not args.start_text
        and not args.end_text
        and not is_question(turn.user_text)
        and re.search(r"から|出たい|出発|\b(?:start|leave|depart|set off|from)\b", turn.user_text, re.I)
        and (parse_time_text(turn.user_text, sun_times(prev.conditions.visit_date.value or now.date())) or (None,))[0]
        is not None
    ):
        # 出発の語句だけ読む（「We'll be back by 4 pm」のような終わりの言い方は LLM の end_text だけ）
        time_proposal = True
    ctx.shown_names = shown_names
    ctx.time_proposal = time_proposal
    return


async def prepare_request(ctx: RunContext) -> None:
    """引数を発話と照合して状態に当てる（apply_args）。昼・雨の心配・名指しの体験も読む。"""
    args, asking, data, lang = ctx.args, ctx.asking, ctx.data, ctx.lang
    now, prev, shown, shown_names = ctx.now, ctx.prev, ctx.shown, ctx.shown_names
    time_proposal, turn = ctx.time_proposal, ctx.turn
    if bare_recommendation(turn.user_text) and (args.interest_changes or args.avoid):
        # 「おすすめは？」には関心の手がかりが無い。LLM が推した関心（「おすすめは」から湿原など）は捨てて、段で聞く
        turn.dropped += [f"interest:{c.tag}:bare_recommendation" for c in args.interest_changes]
        args = args.model_copy(update={"interest_changes": [], "avoid": []})
    request_text = turn.user_text
    lunch_answer = bool(
        shown
        and shown.question
        and shown.question.kind == "lunch"
        and not is_question(request_text)
        and re.search(r"午前|午後|中間|途中|morning|afternoon|between", request_text, re.I)
    )
    if lunch_answer and not re.search(r"お昼|昼食|lunch", request_text, re.I):
        request_text = "lunch " + request_text
    rain_concern = bool(re.search(r"雨が心配|\bworried about rain\b", turn.user_text, re.I))
    if rain_concern and not re.search(r"屋内|室内|外を歩|indoors?|outdoors?", turn.user_text, re.I):
        args = args.model_copy(update={"weather_mode": None})
    turn.read_evidence.extend(args.evidence_texts())
    applied = apply_args(
        args,
        prev,
        request_text,
        now.date(),
        data,
        now_minutes=now.hour * 60 + now.minute,
        date_from_text=turn.plan_payload is None or asking,
        time_from_text=asking or time_proposal or turn.plan_payload is None,
        lang=lang,
        shown_status=shown.status if shown is not None else None,
        shown_activity_names=tuple(shown_names),
        current_slots={f"{x.slot}#{i}": x.activity_id for i, x in enumerate(shown.slots) if x.activity_id}
        if shown
        else {},
        explicit_values=(turn.plan_payload is None and not turn.payloads)
        or bool(shown and shown.status == "need_question" and shown.question and shown.question.key == "values"),
        values_card=bool(
            shown and shown.status == "need_question" and shown.question and shown.question.key == "values"
        ),
        origin_answer=bool(shown and shown.question and shown.question.key == "origin"),
    )
    if rain_concern and "rain_concern" not in applied.state.asked:
        applied.state.asked.append("rain_concern")
    if shown is None and not is_question(request_text) and re.search(r"主な体験|main activities", request_text, re.I):
        # 最初に名指しされた主な体験は、出発地などを聞いている間も保持する。
        requested = mentions(request_text, data)
        if requested:
            applied.state.day.include.update(dict.fromkeys(requested, "any"))
            for aid in requested:
                push_history(applied.state, "named", aid, "text", None)
    ctx.applied = applied
    ctx.args = args
    ctx.lunch_answer = lunch_answer
    ctx.rain_concern = rain_concern
    ctx.request_text = request_text
    return


async def prepare_diff_from_prev(ctx: RunContext) -> None:
    """前の状態との差から、この発話で言った関心（added_tags）などを決める。"""
    applied, args, data, lunch_answer = ctx.applied, ctx.args, ctx.data, ctx.lunch_answer
    prev, shown, turn = ctx.prev, ctx.shown, ctx.turn
    if lunch_answer:
        for h in applied.state.history:
            if h.kind == "lunch" and h.seq > max((x.seq for x in prev.history), default=0):
                h.reason = "question"
    first = turn.plan_payload is None and not turn.payloads
    answering_values = bool(
        shown and shown.status == "need_question" and shown.question and shown.question.key == "values"
    )
    applied.changed = applied.changed or without_area(applied.state) != without_area(prev)
    turn.hints = list(applied.hints)
    turn.dropped += applied.dropped
    logger.debug("plan_day: args %s user_text=%r", args.model_dump(exclude_none=True), turn.user_text[:80])
    if applied.dropped:
        logger.debug("plan_day: 照合で捨てた項目 %s", applied.dropped)

    if shown and shown.status.startswith("need_") and shown.status != "need_experience":
        remember_intake_names(applied.state, turn.user_text, data)
    normalized = unicodedata.normalize("NFKC", turn.user_text).casefold()
    masked = mask_place_names(normalized)
    # 発話に関心の語がある関心だけを「この発話で言った体験」と数える（LLM が「おすすめ」から滝を推した回を除く）
    added_tags: list[InterestTag] = [
        tag
        for tag, i in applied.state.interests.items()
        if (i.mean > prev.interests.get(tag, Interest()).mean or i.n > prev.interests.get(tag, Interest()).n)
        and re.search(INTEREST_WORDS[tag][0] + "|" + en_word(INTEREST_WORDS[tag][1]), masked, re.I)
    ]
    ctx.added_tags = added_tags
    ctx.answering_values = answering_values
    ctx.first = first
    ctx.normalized = normalized
    return


async def prepare_experience_choice(ctx: RunContext) -> None:
    """体験を選ぶ段（need_experience）への答えから、選んだ体験・おまかせ・見送りを記録する。"""
    added_tags, applied, data, normalized = ctx.added_tags, ctx.applied, ctx.data, ctx.normalized
    shown, turn = ctx.shown, ctx.turn
    mentioned = ctx.mentioned
    if shown is not None and shown.status == "need_experience":
        choice = (
            next(
                (
                    data.activities[o.activity_id]
                    for o in shown.question.options
                    if o.activity_id in data.activities and mentioned(data.activities[o.activity_id])
                ),
                None,
            )
            if shown.question
            else None
        )
        if choice is None:
            names = mentioned_activities(turn.user_text, data)
            choice = data.activities[names[0]] if len(names) == 1 else None
        if choice is not None:
            applied.state.focus = choice.id
            observe(applied.state, choice.primary_tag, 2.0, W_CHIP)
            applied.state.interests[cast(InterestTag, choice.primary_tag)].avoid = False  # observe が同じ鍵で作った直後
            target = choice.id
        elif re.search(
            r"おまかせ|お任せ|任せ|どれでも|なんでも|何でも|\b(?:surprise me|you choose|up to you|anything|whatever)\b",
            normalized,
            re.I,
        ):
            target = "omakase"
        else:
            target = added_tags[0] if added_tags else "skip"
        push_history(applied.state, "choose", target, "text", None)
    return


async def hold_pending_card(ctx: RunContext) -> PlanPayload | None:
    """別の条件を読んでも、まだ答えていない問いのカードを勝手に進めない。"""
    applied, data, lang, now = ctx.applied, ctx.data, ctx.lang, ctx.now
    prev, rain_concern, shown, turn = ctx.prev, ctx.rain_concern, ctx.shown, ctx.turn
    if (
        shown
        and shown.status.startswith("need_")
        and ("voi" in applied.state.asked or (rain_concern and shown.status in ("need_time", "need_date")))
        and not applied.warnings
        and not applied.hints
    ):
        current = with_pending_card(shown)
        key = current.question.key if current.question else None
        c = applied.state.conditions
        unresolved = {
            "values": "values" not in applied.state.asked
            and not applied.state.chosen_values
            and not any(
                h.kind == "choose" and h.reason == "values" and h.seq > max((x.seq for x in prev.history), default=0)
                for h in applied.state.history
            ),
            "visit_date": c.visit_date.value is None,
            "start_time": c.start_time.status in ("default", "unknown"),
            "stay": c.start_time.status in ("default", "unknown"),
            "origin": applied.state.origin is None,
            "party": c.party_size.status in ("default", "unknown"),
            "youngest": c.youngest.status in ("default", "unknown", "inferred"),
            "has_car": c.has_car.status in ("default", "unknown"),
        }.get(key or "", False)
        child_age_due = key != "youngest" and c.youngest.status == "inferred" and c.youngest != prev.conditions.youngest
        if (
            unresolved
            and not child_age_due
            and not is_question(turn.user_text)
            and not asks_fact_beyond_plan(turn.user_text)
        ):
            payload = current.model_copy(deep=True)
            payload.plan_state = applied.state
            if (
                applied.changed
                or applied.state != prev
                or re.search(r"雨が心配|\bworried about rain\b", turn.user_text, re.I)
                or remarks(turn.user_text)
            ):
                body = bare_question(current, lang)
                utterance(payload, prev, now, turn.weather, data, lang, question_text=body, user_text=turn.user_text)
            else:
                payload = clarification_payload(payload, turn.user_text, lang, kind="choose")
                assert payload is not None  # kind を渡すので None は返らない
            turn.payloads.append(payload)
            return payload
    return None


async def ask_experience_or_values(ctx: RunContext) -> PlanPayload | None:
    """最初のプランでは、価値の問い・体験の選択肢を先に出す。"""
    added_tags, answering_values, applied, args = ctx.added_tags, ctx.answering_values, ctx.applied, ctx.args
    data, first, lang, now = ctx.data, ctx.first, ctx.lang, ctx.now
    prev, s, shown, turn = ctx.prev, ctx.s, ctx.shown, ctx.turn
    mentioned = ctx.mentioned
    decision_weather = turn.weather
    eligible = experience.allowed(
        applied.state,
        offer_options=turn.offer_options,
        first=first,
        added_tags=added_tags,
        named=any(mentioned(a) for a in data.activities.values()),
        fact=bool(FACT_WORDS.search(turn.user_text) or asks_fact_beyond_plan(turn.user_text)),
        warnings=applied.warnings,
        hints=applied.hints,
    )
    if first and intake_active(applied.state) and not eligible and "experience" not in applied.state.asked:
        applied.state.asked.append("experience")
    if (
        first
        and intake_active(applied.state)
        and not FACT_WORDS.search(turn.user_text)
        and not asks_fact_beyond_plan(turn.user_text)
    ):
        # 読み取れない語句・日帰りだけ等の案内があるターンは、先にその問い（日付など）へ。価値は条件の前に聞く（安全網）
        # 案内が価値の問いのあとで消えないようにする
        if "values" not in applied.state.asked and not applied.warnings and not applied.hints:
            question = values_question(applied.state, data, lang)
            payload = PlanPayload(status="need_question", plan_state=applied.state, question=question)
            probe = PlanPayload(
                status="need_date",
                plan_state=applied.state,
                notes=[tr("note.need_date", lang)],
                date_chips=render_assumptions.date_chips(now.date(), from_tomorrow=True, lang=lang),
            )
            apply_period_chips(probe, turn.user_text, args.date_text, now.date(), lang)
            if probe.notes != [tr("note.need_date", lang)]:
                payload.notes, payload.date_chips = probe.notes, probe.date_chips
            utterance(
                payload, prev, now, decision_weather, data, lang, question_text=question.text, user_text=turn.user_text
            )
            turn.payloads.append(payload)
            return payload
    if eligible or (answering_values and intake_active(applied.state) and "experience" not in applied.state.asked):
        st = applied.state
        if st.conditions.visit_date.value is not None and decision_weather is None:
            decision_weather = await fetch_weather_context(settings=s)
        # 場所の名は、利用者がこの発話で地域を言ったときだけ入れる（言っていない「鳥海山なら」を出さない）
        said_area = area_mention(turn.user_text, data, allow_origin=False)
        said_label = (
            re.split(r"[（(]", data.areas[said_area])[0].strip() if lang != "en" and said_area in data.areas else None
        )
        payload = experience.payload(st, prev, now, decision_weather, data, lang, place_label=said_label or None)
        if payload is not None:
            day = st.conditions.visit_date.value
            if day is None:
                # 期間の相談（「来月上旬に行きたい」）は、体験を選んだあとの日付の候補に期間を引き継ぐ（carry_period）。
                # 画面は need_experience の notes・date_chips を出さない
                probe = PlanPayload(
                    status="need_date",
                    plan_state=st,
                    notes=[tr("note.need_date", lang)],
                    date_chips=render_assumptions.date_chips(now.date(), from_tomorrow=True, lang=lang),
                )
                apply_period_chips(probe, turn.user_text, args.date_text, now.date(), lang)
                if probe.notes != [tr("note.need_date", lang)]:
                    payload.date_chips, payload.notes = probe.date_chips, probe.notes
            if answering_values and shown is not None and shown.notes and not payload.notes:
                payload.notes, payload.date_chips = list(shown.notes), list(shown.date_chips)
            question = payload.question
            assert question is not None  # experience.payload は問いを付けて返す
            utterance(
                payload, prev, now, decision_weather, data, lang, question_text=question.text, user_text=turn.user_text
            )
            turn.payloads.append(payload)
            return payload
    ctx.decision_weather = decision_weather
    return None


async def rebuild_plan(ctx: RunContext) -> PlanPayload | None:
    """計画エンジンで組み直す。失敗で成立済みの行程を消さず、日付が決まらなければ聞き直す。"""
    added_tags, applied, data, decision_weather = ctx.added_tags, ctx.applied, ctx.data, ctx.decision_weather
    lang, now, other_date, prev = ctx.lang, ctx.now, ctx.other_date, ctx.prev
    request_text, s, shown, turn = ctx.request_text, ctx.s, ctx.shown, ctx.turn
    # 未解決の時刻への答えでは既定の9時へ進めず、もう一度尋ねる
    if tr("answer.unparsed_datetime", lang) in applied.hints and shown is not None and shown.status == "need_time":
        applied.state.prompted_time = False

    weather = decision_weather
    if weather is None:
        weather = await fetch_weather_context(settings=s)
    # 変化の1行の基準：このターンで組んだプランがあればそれ、無ければ保存済み snapshot の payload
    # （参加者が見たカードと比べる。天気・時刻で組み直さない）。どちらも無ければ表示中のプランは無い
    before = turn.latest if turn.latest is not None else turn.plan_payload
    stable = bool(
        shown
        and shown.status == "ok"
        and shown.date == applied.state.conditions.visit_date.value
        and logistics_only(prev, applied.state)
        and not added_tags
        and not day_shape_actions(request_text, data, prev)
    )
    if stable and shown is not None:  # stable は表示中のプランがあるときだけ真
        applied.state.day.keep_only = [s.activity_id for s in shown.slots if s.activity_id]
    shown_with_plan = shown is not None and shown.status == "ok" and bool(shown.slots)
    if shown_with_plan:
        applied.state.prompted_time = (
            True  # プランが出ているあいだは、日付を変えても出発時刻を聞き返してプランを消さない
        )
    if weather is not None:
        payload = attach_dismissed(plan(applied.state, now, weather, data=data, lang=lang), data, lang)
    else:
        payload = await build_plan(applied.state, now=now, settings=s, lang=lang)
    if (
        shown is not None
        and shown_with_plan
        and payload.status in ("day_over", "need_question", "need_date")
        and not payload.slots
    ):
        # 今日の時間切れ・閉じた出発地の聞き返しも、プランは消さずに問いだけ出す
        asked = edit_unchanged_replies.keep_shown_and_ask(turn, shown, payload)
        turn.payloads.append(asked)
        return asked
    # 条件変更の失敗で、利用者が見ている成立済み行程を消さない。
    guarded = guard_rebuild(
        shown,
        payload,
        applied.state,
        now,
        weather,
        data,
        lang,
        allow_reset=other_date
        or applied.state.conditions.visit_date.value != prev.conditions.visit_date.value
        or prev.conditions.party_size.value != applied.state.conditions.party_size.value
        or any(
            getattr(prev.conditions, key).value != getattr(applied.state.conditions, key).value
            for key in ("youngest", "has_75plus", "pets", "wheelchair")
        )
        or prev.excluded_areas != applied.state.excluded_areas,
    )
    if guarded is not None:
        turn.edit = guarded
        turn.payloads.append(guarded.payload)
        return guarded.payload
    ctx.before = before
    ctx.payload = payload
    ctx.stable = stable
    ctx.weather = weather
    return None


async def add_one_for_count(ctx: RunContext) -> PlanPayload | None:
    """件数を増やす依頼は、まず直しの1件追加で試す。"""
    data, lang, now, payload = ctx.data, ctx.lang, ctx.now, ctx.payload
    prev, request_text, shown, turn = ctx.prev, ctx.request_text, ctx.shown, ctx.turn
    weather = ctx.weather
    # 時間帯の件数を先に試し、入らないときだけ検証済みの代案を返す。
    # 一日の件数（「もう少し詰め込みたい」= count_total）も同じ。組み直しで件数が増えなかったのに、行程だけが入れ替わった返事にしない
    count_key = next(
        (
            key
            for key, value in day_shape_actions(request_text)
            if key in ("count_morning", "count_afternoon", "count_total") and value == "+1"
        ),
        None,
    )
    count_period: Literal["morning", "afternoon"] | None = COUNT_PERIODS.get(count_key[6:]) if count_key else None

    def counted(plan_: PlanPayload) -> int:
        return sum(x.slot == count_period or count_period is None for x in activities(plan_).values())

    if shown and shown.status == "ok" and count_key and (payload.status != "ok" or counted(payload) <= counted(shown)):
        edit = run_edit(EditSpec(op="add_one", when=count_period), prev, shown, now, weather, data, lang)
        assert edit is not None  # run_edit は直しの結果を必ず返す
        turn.edit = edit
        turn.payloads.append(edit.payload)
        return edit.payload
    return None


async def prepare_question_and_notes(ctx: RunContext) -> None:
    """聞き返しの文・注記を整え、問いの書き手で仕上げる。"""
    applied, args, data, lang = ctx.applied, ctx.args, ctx.data, ctx.lang
    now, payload, prev, s = ctx.now, ctx.payload, ctx.prev, ctx.s
    shown, turn, weather = ctx.shown, ctx.turn, ctx.weather
    gathering = intake_active(payload.plan_state)
    if gathering and payload.status == "need_date" and not payload.plan_state.pending_date_choices:
        payload.notes = [
            tr("note.past_date" if payload.plan_state.conditions.visit_date.value else "note.need_date", lang)
        ]
    if payload.status in ("need_date", "day_over"):
        apply_period_chips(payload, turn.user_text, args.date_text, now.date(), lang)
    if shown is not None:
        carry_period(shown, payload, lang)
    extra_notes = [*applied.warnings, *applied.hints]
    if (
        gathering
        and payload.status in ("need_date", "need_time", "need_question")
        and not payload.plan_state.pending_date_choices
    ):
        if "focus_duration" not in prev.asked:
            payload.plan_state.asked = [k for k in payload.plan_state.asked if k != "focus_duration"]
        question_text = payload.notes[0] if payload.status == "need_date" else None
        if payload.question and payload.question.candidate_id:
            question_text = next(c.text for c in payload.question_candidates if c.id == payload.question.candidate_id)
        elif payload.question and payload.question.key == "stay":
            question_text = stay_question(
                payload.plan_state, PlanContext.build(data, payload.plan_state, now, weather), lang
            ).text
        elif payload.question and payload.question.key in ("origin", "start_past"):
            # エンジンが組み立て済みの問いなので、言語に合わせた文をそのまま使う
            question_text = payload.question.text
            bare = "Where will you set off from?" if lang == "en" else "どこから出発しますか？"
            if payload.question.key == "origin" and question_text.endswith(bare):
                # エンジンの受け答えは会話の前の状態を知らない（「では、そのまま進めます」）。
                # 問いだけを渡し、受け答えはここで前の状態と比べて作る（「13時から、いいですね。」）
                question_text = bare
        utterance(
            payload,
            prev,
            now,
            weather,
            data,
            lang,
            hints=extra_notes,
            question_text=question_text,
            user_text=turn.user_text,
        )
    elif gathering and payload.status == "need_experience" and payload.question:
        body = payload.question.text.removeprefix(payload.question.lead).lstrip()
        utterance(payload, prev, now, weather, data, lang, question_text=body, user_text=turn.user_text)
    elif payload.status != "need_question":
        payload.notes = [*applied.warnings, *[n for n in payload.notes if n not in extra_notes], *applied.hints]

    payload = await finalize_turn_question(payload, turn, s)
    # 日付チップにも問いの本文を持たせ、行き止まり救済と同じカードを返す
    if payload.status == "need_date" and payload.question is None:
        payload.question = Question(
            key="visit_date",
            text=plan_answer_text(payload, lang=lang),
            options=[
                QuestionOption(
                    label=c.label, action=PlanAction(kind="set_condition", key="visit_date", value=c.date.isoformat())
                )
                for c in payload.date_chips
            ],
        )
    ctx.payload = payload
    return


async def prepare_change_note(ctx: RunContext) -> None:
    """変化の1行（change_note）を組み立てる。"""
    applied, before, data, lang = ctx.applied, ctx.before, ctx.data, ctx.lang
    now, payload, prev, request_text = ctx.now, ctx.payload, ctx.prev, ctx.request_text
    shown, stable, turn = ctx.shown, ctx.stable, ctx.turn
    # 最初のプラン（表示中のプランが無い）では「◯◯にしました」は出さない。嗜好だけの state は
    # 表示中のプランではない（表示中かは保存済み snapshot の payload で決める）
    first = (turn.plan_payload is None or turn.plan_payload.status != "ok") and not turn.payloads
    requests = day_shape_actions(
        request_text,
        data,
        prev,
        {f"{x.slot}#{i}": x.activity_id for i, x in enumerate(before.slots) if x.activity_id} if before else {},
    )
    targets = dict(applied.state.day.counts)
    outcome = outcome_notes(before, payload, requests, targets, data, lang) if before and requests else ""
    if outcome:
        generic = {tr("change.day." + key, lang) for key, _ in requests}
        generic.update(
            tr("change.day.count", lang, period=tr("slot." + p, lang), count=targets.get(p, 0))
            for p in ("morning", "afternoon")
        )
        generic.update(
            tr("change.day.lunch_position_to", lang, position=tr("lunch.position." + p, lang))
            for p in ("morning", "afternoon", "between")
        )
        applied.notes = [n for n in applied.notes if n not in generic]
        applied.notes.insert(0, outcome)
    note = "" if first else join_notes(applied.notes, lang)
    diff = (
        diff_note(before, payload, lang)
        if not (first and intake_active(prev)) and (applied.notes or before is not None)
        else ""
    )
    parts = [x for x in (note, payload.change_note) if x]
    joined = join_notes(parts, lang, tr("sep.sentence", lang))
    joined = join_diff(joined, "" if outcome else diff, lang)
    if (
        shown and shown.status == "ok" and payload.status == "ok" and shown.date != payload.date
    ):  # 日付を変えて体験が入れ替わった理由
        swap = date_swap_note(
            [x.activity_id for x in shown.slots if x.activity_id],
            [x.activity_id for x in payload.slots if x.activity_id],
            PlanContext.build(data, payload.plan_state, now, ctx.weather),
            data,
            lang,
        )
        joined = join_notes([joined, swap], lang, tr("sep.sentence", lang))
    payload.change_note = joined or None
    if stable and payload.status == "ok":
        point = lambda origin: origin.model_dump(exclude={"return_trip"}) if origin else None
        keys = ["origin"] if point(prev.origin) != point(applied.state.origin) else []
        if prev.destination != applied.state.destination:
            keys.append("destination" if applied.state.destination else "destination_same")
        keys += [
            k for k in ("start_time", "end_time") if getattr(prev.conditions, k) != getattr(applied.state.conditions, k)
        ]
        if prev.origin and applied.state.origin and prev.origin.return_trip != applied.state.origin.return_trip:
            keys.append("return_trip")
        payload.change_note = logistics_note(shown, payload, keys, data, lang)
    if (
        shown
        and shown.status == "ok"
        and condition_only(turn.user_text, now.date())
        and not is_question(turn.user_text)
    ):
        payload.change_note = natural_condition_note(
            payload, shown, read_conditions(turn.user_text, now.date()), data, lang
        )
    if intake_active(prev) and payload.plan_state.intake:
        payload.change_note = None
    if applied.chips and payload.status != "need_question":
        ids = {c.id for c in applied.chips}
        payload.chips = [*applied.chips, *[c for c in payload.chips if c.id not in ids]][:4]
    payload.first_ok = payload.status == "ok" and (turn.plan_payload is None or turn.plan_payload.status != "ok")
    ctx.outcome = outcome
    ctx.requests = requests
    return


async def describe_priority(ctx: RunContext) -> PlanPayload | None:
    """言った関心を優先した変更の説明と、一日の形の変更の説明を足して payload を積む。"""
    added_tags, applied, args, data = ctx.added_tags, ctx.applied, ctx.args, ctx.data
    lang, now, outcome, payload = ctx.lang, ctx.now, ctx.outcome, ctx.payload
    requests, shown, turn, weather = ctx.requests, ctx.shown, ctx.turn, ctx.weather
    if (
        shown
        and shown.status == "ok"
        and added_tags
        and not args.date_text
        and not args.start_text
        and not args.end_text
    ):
        # 言った関心（LLM の interest_changes にあるもの）を先に。「hot springs」が滝・湧水（spring）にも当たる
        focus_tag = cast(
            InterestTag, next((c.tag for c in args.interest_changes if c.tag in added_tags), added_tags[0])
        )
        if [(x.activity_id, x.start) for x in shown.slots] != [(x.activity_id, x.start) for x in payload.slots]:
            # 何を優先して何が変わったか（「温泉・ひと休みを優先して、元滝伏流水をあぽん西浜に替えました（帰着 16:40）。」）
            label = tag_label(data, focus_tag, lang)
            text = (f"Prioritising {label.lower()}: " if lang == "en" else f"{label}を優先して、") + describe_change(
                shown, payload, data, lang
            )
        else:
            matched = [
                x
                for a, x in activities(payload).items()
                if focus_tag in {data.activities[a].primary_tag, data.activities[a].secondary_tag}
            ]
            if not matched:
                edit = run_edit(
                    EditSpec(op="add_one", tags=[focus_tag]), applied.state, shown, now, weather, data, lang
                )
                assert edit is not None  # run_edit は直しの結果を必ず返す
                turn.edit = edit
                turn.payloads.append(edit.payload)
                return edit.payload
            names = (", " if lang == "en" else "、").join(title(x, data, lang) for x in matched)
            label = tag_label(data, focus_tag, lang)
            text = (
                f"{label[:1].upper() + label[1:]} is already in your plan ({names})."
                if lang == "en"
                else f"{label}の体験はもうプランに入っています（{names}）。"
            )
        payload.change_note = text
        push_edit(payload.plan_state, "add_one:" + ",".join(added_tags), "applied", {}, text)
    if shown and shown.status == "ok" and payload.status == "ok" and shown.date == payload.date and requests:
        # 件数やペースなどの入口も、カードの行程を本文で言い直さない
        text = outcome or describe_change(shown, payload, data, lang)
        payload.change_note = text
        payload.addon_offer = None
        push_edit(payload.plan_state, "day_shape", "applied", {}, text)
        turn.edit = EditOutcome("applied", payload, text, "day_shape", [])
    turn.payloads.append(payload)
    return payload
