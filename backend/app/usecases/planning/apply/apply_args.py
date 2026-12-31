"""LLM の引数を発話と照合して、条件・嗜好・日付・時刻を状態に当てる。"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from datetime import date as Date
from typing import Any

from app.catalog.activity_store import PlanningData
from app.schemas.plan import Chip, DateCond, PlanAction, PlanState
from app.usecases.i18n import t as tr
from app.usecases.planning.apply.apply_party import (
    apply_safety_mentions,
    children_from_text,
    has_car_from_text,
    party_details_from_text,
    party_size_from_text,
)
from app.usecases.planning.apply.args_context import ApplyContext
from app.usecases.planning.apply.condition_phrases import apply_conditions
from app.usecases.planning.apply.intake_answer import correction, interest_text
from app.usecases.planning.apply.intake_answer import observe as observe_intake
from app.usecases.planning.apply.preferences import (
    apply_action,
    apply_value_words,
    choose_values,
    day_end_of,
    observe,
    observe_value,
    push_history,
)
from app.usecases.planning.core.dates import (
    NOW,
    ambiguous_date_choices,
    find_period,
    hm,
    looks_like_datetime,
    parse_time_text,
    sun_times,
)
from app.usecases.planning.core.origin import stated_destination
from app.usecases.planning.core.plan_context import DAY_OVER_MARGIN_MIN, DAY_START, EARLIEST_START
from app.usecases.planning.core.turn_args import Applied, PlanDayArgs
from app.usecases.planning.read.area_mentions import area_mentions
from app.usecases.planning.read.condition_mentions import (
    DAY_TRIP_ONLY,
)
from app.usecases.planning.read.date_proposals import proposes_date, resolve_date
from app.usecases.planning.read.day_shape import day_shape_actions
from app.usecases.planning.read.matching import (
    evidence_ok,
    has_negative_cue,
    interest_evidence,
    note_said,
)
from app.usecases.planning.read.preference_mentions import (
    INTEREST_WORDS,
    PLACE_NAMES,
    en_word,
    explicit_interest_mentions,
    explicit_preference_phrase,
    mask_place_names,
    named_effort,
    wish_interest_mentions,
)
from app.usecases.planning.read.request_kind import QUESTION, bare_number_while_asking, is_question
from app.usecases.planning.read.value_mentions import OMAKASE_VALUES, mask_value_names, value_mentions

MAX_INTEREST_CHANGES = 2
# LLM が提案した関心の差分（inferred）の重み。強い・弱い
W_STRONG, W_WEAK = 0.5, 0.25
# 好き・苦手の向きの値
V_LIKE, V_DISLIKE = 2.0, -1.0


def apply_args(
    args: PlanDayArgs,
    state: PlanState,
    user_text: str,
    today: Date,
    data: PlanningData,
    now_minutes: int | None = None,
    date_from_text: bool = True,
    time_from_text: bool = False,
    lang: str = "ja",
    shown_status: str | None = None,
    shown_activity_names: tuple[str, ...] = (),
    explicit_values: bool = False,
    current_slots: dict | None = None,
    values_card: bool = False,
    origin_answer: bool = False,
) -> Applied:
    """LLM の引数を発話と照合して状態に当てる（元の state は変えない）。

    now_minutes は今の時刻（JST の0時からの分）。「今から」を今日の出発にするのに使う。
    time_from_text は、start_text・end_text が無いとき発話の時刻の語句を読むか（「午後からで」）。
    lang は注記・チップ・警告の文の言語だけ。
    """
    ctx = ApplyContext(
        args=args,
        state=state,
        user_text=user_text,
        today=today,
        data=data,
        now_minutes=now_minutes,
        date_from_text=date_from_text,
        time_from_text=time_from_text,
        lang=lang,
        shown_status=shown_status,
        shown_activity_names=shown_activity_names,
        explicit_values=explicit_values,
        current_slots=current_slots,
        values_card=values_card,
        origin_answer=origin_answer,
    )
    _scope_utterance(ctx)
    _apply_date(ctx)
    _apply_time(ctx)
    _hint_unparsed_datetime(ctx)
    _apply_effort(ctx)
    _apply_day_shape(ctx)
    apply_safety_mentions(ctx)
    party_size_from_text(ctx)
    has_car_from_text(ctx)
    children_from_text(ctx)
    party_details_from_text(ctx)
    _apply_weather_and_areas(ctx)
    _apply_llm_interests(ctx)
    _apply_explicit_interests(ctx)
    _finish(ctx)
    return ctx.out


def _scope_utterance(ctx: ApplyContext) -> None:
    """言い直しと昼の句を見て、嗜好を読む範囲（preference_text）を決め、結果の入れ物（out）を作る。"""
    args, current_slots, data, lang = ctx.args, ctx.current_slots, ctx.data, ctx.lang
    state, user_text = ctx.state, ctx.user_text
    preference_scope = interest_text(user_text) if state.intake and correction(user_text) else user_text
    if state.intake and correction(user_text):
        state = state.model_copy(deep=True)
        state.interests.clear()
        state.focus = None
        args = args.model_copy(
            update={"interest_changes": [c for c in args.interest_changes if evidence_ok(c.evidence, preference_scope)]}
        )
    # 昼の句だけを除き、ほかの句の独立した希望は残す
    lunch_pattern = r"(?:お昼|昼食|\blunch\b)[^。、,.;；!！\n]*?(?=[。、,.;；!！\n]|\s+\b(?:and|but)\b|$)"
    lunch_matches = (
        list(re.finditer(lunch_pattern, user_text, re.I))
        if any(k.startswith("lunch_") for k, _ in day_shape_actions(user_text, data, state, current_slots))
        else []
    )
    preference_text = preference_scope
    if lunch_matches:

        def outside(item):
            return not any(item.evidence and item.evidence.lower() in m.group().lower() for m in lunch_matches)

        args = args.model_copy(
            update={k: [x for x in getattr(args, k) if outside(x)] for k in ("interest_changes", "values", "avoid")}
        )
        preference_text = re.sub(lunch_pattern, "", preference_scope, flags=re.I)
    shape = day_shape_actions(user_text, data, state, current_slots)
    if (
        shape
        and not any(k == "period_tag" for k, _ in shape)
        and not explicit_interest_mentions(user_text, lang)
        and args.interest_changes
    ):
        # 「午前にもう1つ入れたい」のような一日の形の言葉に LLM が関心を付けても、関心の語が無ければ関心は変えない
        out_dropped = [f"interest:{x.tag}" for x in args.interest_changes]
        args = args.model_copy(update={"interest_changes": []})
    else:
        out_dropped = []
    out = Applied(state=state.model_copy(deep=True))
    out.dropped.extend(out_dropped)
    if DAY_TRIP_ONLY.search(unicodedata.normalize("NFKC", user_text).lower()) and not re.search(
        r"泊まってる|泊まっている|ホテルから|旅館から|staying at|from (?:the |my )?(?:hotel|inn)", user_text, re.I
    ):
        out.hints.append(tr("answer.day_trip_only", lang))
    ctx.args = args
    ctx.out = out
    ctx.preference_text = preference_text
    ctx.state = state


def _apply_date(ctx: ApplyContext) -> None:
    """日付の語句を解いて visit_date に当てる。幅のある期間が言われたら日付を未定に戻して聞き直す。"""
    args, date_from_text, lang, out = ctx.args, ctx.date_from_text, ctx.lang, ctx.out
    shown_status, today, user_text = ctx.shown_status, ctx.today, ctx.user_text
    act = ctx.act
    # date_from_text=False（表示中のプランがある）なら、date_text の無い発話の日付の語句は日付にしない
    # （「明日は雨ですか？」「10月25日の駐車場は？」は質問で、組み直さない）
    # 月を言わない「21日にして」は、今の日付（決まっていなければ、聞いている期間の月、それも無ければ今日）の月の日として読む
    anchor = out.state.conditions.visit_date.value or out.state.pending_period or today
    d = resolve_date(args.date_text, user_text, today, anchor) if args.date_text or date_from_text else None
    choices = (
        ambiguous_date_choices(user_text, today, anchor)
        if (date_from_text or args.date_text or proposes_date(user_text, today, anchor))
        else []
    )
    if choices:
        out.state.pending_date_choices = choices
        out.changed = True
    if args.date_text and d is None:
        out.dropped.append(f"date_text:{args.date_text}")
    if d is not None:
        out.state.pending_date_choices = []
        out.state.pending_period = None
    elif out.state.conditions.visit_date.value is None and (date_from_text or args.date_text):
        period = find_period(user_text, today) or find_period(args.date_text, today)
        # 「10月に行きたい」：日はまだ決まらないが、あとの「24日」は 10 月の日
        if period is not None:
            out.state.pending_period = period.start
    if d is not None and (
        d != out.state.conditions.visit_date.value or out.state.conditions.visit_date.status != "confirmed"
    ):
        act("visit_date", d.isoformat())
    elif (
        d is None
        and shown_status == "ok"
        and out.state.conditions.visit_date.value is not None
        and not is_question(user_text)
    ):
        # 「やっぱり来週」「11月中旬にしたい」：表示中のプランの日付と重ならない幅のある期間が言われ、1日に解けない
        # ときは、日付を未定に戻して聞き直す。
        # 質問（「来週は雨ですか？」）は対象外
        period = find_period(user_text, today) or find_period(args.date_text, today)
        current = out.state.conditions.visit_date.value
        if period is not None and not (period.start <= current <= period.end):
            out.state.conditions.visit_date = DateCond()
            out.state.pinned = {}
            out.changed = True
            out.notes.append(tr("change.date_period", lang, label=period.label))
    ctx.choices = choices
    ctx.d = d


def _apply_time(ctx: ApplyContext) -> None:
    """出発・終了の語句を解いて条件に当てる（発話に根拠の無い LLM の時刻は捨てる）。"""
    args, lang, now_minutes, out = ctx.args, ctx.lang, ctx.now_minutes, ctx.out
    shown_status, time_from_text, today, user_text = ctx.shown_status, ctx.time_from_text, ctx.today, ctx.user_text
    act = ctx.act
    if bare_number_while_asking(user_text, shown_status) and (args.start_text or args.end_text):
        # 聞き返しへの裸の数字（"2"）に LLM が補った時刻（"2 pm"）は発話に無いので採らない。チップで選んでもらう
        out.dropped.extend(f"{k}:{v}" for k, v in (("start_text", args.start_text), ("end_text", args.end_text)) if v)
        args = args.model_copy(update={"start_text": None, "end_text": None})
    # 最新発話に時刻の根拠が無ければ、LLM の補った時刻を確定しない
    parsed_utterance = parse_time_text(user_text, sun_times(out.state.conditions.visit_date.value or today))
    updates = {}
    for key in ("start_text", "end_text"):
        value = getattr(args, key)
        if value and not parsed_utterance and value not in user_text:
            out.dropped.append(f"{key}:{value}")
            updates[key] = None
    if updates:
        args = args.model_copy(update=updates)
    time_resolved = apply_time_texts(
        args,
        out,
        today,
        now_minutes,
        act,
        user_text if time_from_text or args.start_text or args.end_text else None,
        lang,
    )
    ctx.args = args
    ctx.time_resolved = time_resolved


def _hint_unparsed_datetime(ctx: ApplyContext) -> None:
    """日付・時刻・期間のどれにも解けない本文なら、その案内（hint）を足す。"""
    args, choices, d, date_from_text = ctx.args, ctx.choices, ctx.d, ctx.date_from_text
    lang, out, shown_status, time_from_text = ctx.lang, ctx.out, ctx.shown_status, ctx.time_from_text
    time_resolved, today, user_text = ctx.time_resolved, ctx.today, ctx.user_text
    if (
        (date_from_text or time_from_text)
        and (looks_like_datetime(user_text) or bare_number_while_asking(user_text, shown_status))
        and d is None
        and not choices
        and not time_resolved
        and find_period(user_text, today) is None
        and find_period(args.date_text, today) is None
        # 宿泊・複数日の案内が出る手では、数字（2泊3日）の説明はその案内に任せる
        and tr("answer.day_trip_only", lang) not in out.hints
    ):
        out.hints.append(tr("answer.unparsed_datetime", lang))


def _apply_effort(ctx: ApplyContext) -> None:
    """体力の名指しと、ゆっくり・しっかりの言い方を、体力と価値（rest↔move）に当てる。"""
    args, explicit_values, out, user_text = ctx.args, ctx.explicit_values, ctx.out, ctx.user_text
    act = ctx.act
    # ペースの希望だけを見る（「ゆっくり休める温泉」は施設の話でペースではない）
    # LLM が体力を渡していればそれが優先。質問と否定の希望からは体力を推定しない
    # 価値の移り（rest↔move）は LLM が体力を渡したときも同じに当てる
    if not is_question(user_text):
        pace_text = unicodedata.normalize("NFKC", user_text).lower()
        # 条件の語（画面の「体力」の値）をそのまま言ったときは、LLM が体力を渡さなくても当てる
        named = named_effort(pace_text)
        if named:
            # 文の名指しが LLM の値より優先
            args = args.model_copy(update={"effort": None})
            act("effort", named)
        elif re.search(
            r"(?:ゆったり|らく|楽|ふつう|普通|しっかり|\b(?:easy|normal|moderate|active|hard)\b)", pace_text
        ) and re.search(r"じゃなく|ではなく|じゃない|ではない|でなく|\b(?:not|no|rather than|instead of)\b", pace_text):
            args = args.model_copy(update={"effort": None})
        negated = re.search(
            r"ない|なく|ません|ではなく|じゃなく|not\b|don't\b|do not\b|no\b",
            pace_text.replace("無理なく", "").replace("疲れない", ""),
        )
        if not negated:
            easy = r"ゆっくり(?:したい|歩きたい|回りたい|過ごしたい|め)|のんびり(?:したい|過ごしたい|歩きたい)|楽に|らくに|無理なく|疲れない|\b(?:take it easy|slower pace|more relaxed|less walking|easier)\b"
            hard = r"しっかり歩きたい|がっつり|きつくても|\b(?:more hiking|harder|challenging)\b"
            if re.search(easy, pace_text) or (
                re.search(r"少なく|減らして|少なめ|fewer|less stops", pace_text)
                and re.search(r"ゆっくり|のんびり", pace_text)
            ):
                if args.effort is None and not named:
                    act("effort", "easy")
                if not explicit_values:
                    observe_value(out.state, "rest", 2, 1, source="refine")
                    observe_value(out.state, "move", -1, 1, source="refine")
            elif re.search(hard, pace_text):
                if args.effort is None and not named:
                    act("effort", "hard")
                if not explicit_values:
                    observe_value(out.state, "move", 2, 1, source="refine")
                    observe_value(out.state, "rest", -1, 1, source="refine")
    ctx.args = args


def _apply_day_shape(ctx: ApplyContext) -> None:
    """表示中のプランがあれば一日の形（件数・お昼の位置・ペース）を、プランが無いときは温泉・弁当の言い方を当てる。"""
    current_slots, data, lang, out = ctx.current_slots, ctx.data, ctx.lang, ctx.out
    shown_status, today, user_text = ctx.shown_status, ctx.today, ctx.user_text
    if shown_status == "no_plan":
        if re.search(r"温泉(?:よりたい|寄りたい)|(?:add|want).*hot spring", user_text, re.I):
            res = apply_action(
                out.state,
                PlanAction(kind="chip", chip_id="more:onsen"),
                today=today,
                data=data,
                current_area=None,
                current_slots={},
                lang=lang,
            )
            out.state = res.state
        if re.search(r"弁当|\b(?:bring|take|pack)\w* (?:a |my )?(?:packed )?lunch", user_text, re.I):
            out.state.day.lunch_packed = True
            out.state.day.lunch_skip = False
        if re.search(r"温泉(?:なし|は要らない)|no hot springs?", user_text, re.I):
            res = apply_action(
                out.state,
                PlanAction(kind="chip", chip_id="avoid:onsen"),
                today=today,
                data=data,
                current_area=None,
                current_slots={},
                lang=lang,
            )
            out.state = res.state
    if shown_status in ("ok", "no_plan"):
        for key, value in day_shape_actions(user_text, data, out.state, current_slots):
            result = apply_action(
                out.state,
                PlanAction(kind="set_condition", key=key, value=value),
                today=today,
                data=data,
                current_area=None,
                current_slots=current_slots or {},
                lang=lang,
            )
            out.state = result.state
            for h in out.state.history[-1:]:
                if h.kind == "lunch":
                    h.reason = "text"
            out.changed = True
            if result.change_note:
                out.notes.insert(0, result.change_note)


def _apply_weather_and_areas(ctx: ApplyContext) -> None:
    """雨の日版の指定と、発話の地名から決める地域を当てる。"""
    args, data, lang, origin_answer = ctx.args, ctx.data, ctx.lang, ctx.origin_answer
    out, preference_text, user_text = ctx.out, ctx.preference_text, ctx.user_text
    if args.weather_mode is not None and args.weather_mode.value == "fair":
        # LLM の「晴れの日版」の指定は取り違えが多いので、雨だけを受ける
        out.dropped.append(f"weather_mode:fair:{args.weather_mode.evidence}")
    elif args.weather_mode is not None:
        if evidence_ok(args.weather_mode.evidence, user_text):
            if out.state.weather_mode != args.weather_mode.value:
                out.state.weather_mode = args.weather_mode.value
                out.notes.append(
                    tr("change.rain_mode" if args.weather_mode.value == "rain" else "change.fair_mode", lang)
                )
        else:
            out.dropped.append(f"weather_mode:{args.weather_mode.evidence}")

    if args.area_hint is not None:
        # LLM の地域の指定は取り違えが多い（「象潟の方」を鉾立にした）ので、下の地名の照合で決める
        out.dropped.append(f"area_hint:{args.area_hint.value}:{args.area_hint.evidence}")
    # 到着地の言い方（「到着を〜駅に」）の地名は一日の終わりの場所で、巡りたい地域ではない
    areas = (
        [] if origin_answer or stated_destination(preference_text, data, lang) else area_mentions(preference_text, data)
    )
    clear_areas = bool(
        re.search(
            r"エリア(?:は|を)?(?:外して|解除)|どこでもいい|anywhere|(?:clear|remove|reset).{0,15}areas?",
            preference_text,
            re.I,
        )
    )
    if areas or clear_areas:
        out.state.conditions.areas.value = [] if clear_areas else areas
        out.state.conditions.areas.status = "default" if clear_areas else "confirmed"
        out.state.excluded_areas = []
        out.state.day.edit_area = None


def _apply_llm_interests(ctx: ApplyContext) -> None:
    """LLM が渡した関心の変化を当てる。根拠の照合・1回2つまで・確定済みの逆向きはチップにする。"""
    args, lang, out, user_text = ctx.args, ctx.lang, ctx.out, ctx.user_text
    lab = ctx.lab
    # 関心（嗜好）。1回に2つまで。嫌い・苦手の向きは、根拠の語句に否定・嫌いの言葉があるときだけ
    # （「車がない」は嫌いの表明ではない）
    changes = [c for c in args.interest_changes if c.direction == "like" or has_negative_cue(c.evidence)]
    out.dropped += [f"interest:{c.tag}:no_negative_cue" for c in args.interest_changes if c not in changes]
    args = args.model_copy(update={"interest_changes": changes})
    # confirmed を逆向きに動かす提案はチップにする
    changes = [c for c in args.interest_changes if evidence_ok(c.evidence, user_text)]
    out.dropped += [f"interest:{c.tag}:{c.evidence}" for c in args.interest_changes if c not in changes]
    applied_tags: list[str] = []
    for c in changes:
        ev = unicodedata.normalize("NFKC", c.evidence)
        ja, en = INTEREST_WORDS[c.tag]
        if not re.search(ja + "|" + en_word(en), mask_place_names(ev), re.I):
            out.dropped.append(f"interest:{c.tag}:" + ("place_name" if PLACE_NAMES.search(ev) else "no_interest_word"))
            continue
        if c.tag in applied_tags:
            continue
        if len(applied_tags) >= MAX_INTEREST_CHANGES:
            out.dropped.append(f"interest:{c.tag}:over_limit")
            continue
        cur = out.state.interests.get(c.tag)
        if cur is not None and cur.status == "confirmed":
            liked = cur.mean > 0 and not cur.avoid
            disliked = cur.avoid or cur.mean < 0
            if c.direction == "dislike" and liked:
                out.chips.append(Chip(id=f"avoid:{c.tag}", label=tr("chip.avoid", lang, tag=lab(c.tag))))
                continue
            if c.direction == "like" and disliked:
                out.chips.append(Chip(id=f"more:{c.tag}", label=tr("chip.more", lang, tag=lab(c.tag))))
                continue
        if c.direction == "dislike":
            # 嫌いの向きは取り違えが多い（「人混みは苦手」を食にした）ので、適用せず確かめるチップにする
            out.chips.append(Chip(id=f"avoid:{c.tag}", label=tr("chip.avoid", lang, tag=lab(c.tag))))
            continue
        w = W_STRONG if c.strength == "strong" else W_WEAK
        observe(out.state, c.tag, V_LIKE if c.direction == "like" else V_DISLIKE, w, status="inferred")
        if (
            c.direction == "like"
            and out.state.interests[c.tag].avoid
            and out.state.interests[c.tag].status != "confirmed"
        ):
            out.state.interests[c.tag] = out.state.interests[c.tag].model_copy(update={"avoid": False})
        out.state.interests[c.tag].evidence = interest_evidence(c.evidence, user_text)
        applied_tags.append(c.tag)
        out.notes.append(tr("change.more" if c.direction == "like" else "change.less", lang, tag=lab(c.tag)))
    ctx.applied_tags = applied_tags
    ctx.args = args


def _apply_explicit_interests(ctx: ApplyContext) -> None:
    """苦手の提案をチップにし、LLM の引数が空でも明示の好み・願望を発話から読んで当てる。"""
    applied_tags, args, data, lang = ctx.applied_tags, ctx.args, ctx.data, ctx.lang
    out, preference_text, shown_activity_names, today = (
        ctx.out,
        ctx.preference_text,
        ctx.shown_activity_names,
        ctx.today,
    )
    user_text = ctx.user_text
    lab = ctx.lab
    for a in args.avoid[:MAX_INTEREST_CHANGES]:
        if not evidence_ok(a.evidence, user_text) or not has_negative_cue(a.evidence):
            out.dropped.append(f"avoid:{a.tag}:{a.evidence}")
            continue
        # 苦手の除外は利用者がチップで確かめてから（確定の除外は強いので、取り違えの害が大きい）
        out.chips.append(Chip(id=f"avoid:{a.tag}", label=tr("chip.avoid", lang, tag=lab(a.tag))))
    # LLM の引数が空でも、発話の明示の要望を反映する
    raw = unicodedata.normalize("NFKC", preference_text).lower()
    stripped = mask_place_names(raw)
    for name in sorted(shown_activity_names, key=len, reverse=True):
        stripped = re.sub(re.escape(unicodedata.normalize("NFKC", name)), "", stripped, flags=re.I)
    mentions = (
        []
        if QUESTION.search(raw) or DAY_TRIP_ONLY.search(raw) or "日帰り" in raw
        else explicit_interest_mentions(stripped, lang)
    )
    for tag, direction in mentions:
        if tag in applied_tags:
            # LLM が同じ関心を推定で入れた回でも、明示の好み（「温泉が好き」）は確定にして本人の言葉を残す
            # （観測は二重にしない）
            phrase = explicit_preference_phrase(tag, user_text, lang) if direction == "like" else ""
            cur = out.state.interests.get(tag)
            if phrase and cur is not None and not cur.avoid:
                out.state.interests[tag] = cur.model_copy(
                    update={"status": "confirmed", "evidence": interest_evidence(phrase, user_text)}
                )
            continue
        if len(applied_tags) >= MAX_INTEREST_CHANGES:
            continue
        if direction == "decline":
            if not any(c.id == f"avoid:{tag}" for c in out.chips):
                # 「入りたくない」は、控えるかを確かめる（そのまま好みにも、そのまま外すにもしない）
                out.chips.append(Chip(id=f"avoid:{tag}", label=tr("chip.avoid", lang, tag=lab(tag))))
            continue
        res = apply_action(
            out.state,
            PlanAction(kind="chip", chip_id=f"{'more' if direction == 'like' else 'avoid'}:{tag}"),
            today=today,
            data=data,
            current_area=None,
            current_slots={},
            lang=lang,
        )
        out.state = res.state
        if direction == "like":
            phrase = explicit_preference_phrase(tag, user_text, lang)
            if phrase:
                out.state.interests[tag].evidence = interest_evidence(phrase, user_text)
        if res.change_note:
            out.notes.append(res.change_note)
        applied_tags.append(tag)
    for tag in (
        []
        if QUESTION.search(raw) or DAY_TRIP_ONLY.search(raw) or "日帰り" in raw
        else wish_interest_mentions(stripped, lang)
    ):
        # 願望（「子どもと滝を見たい」）は LLM が入れていなければ推定の重みで観測し、言葉は残す（確定にはしない）
        phrase = explicit_preference_phrase(tag, user_text, lang, wish=True)
        if tag not in applied_tags and len(applied_tags) < MAX_INTEREST_CHANGES:
            observe(out.state, tag, V_LIKE, W_STRONG, status="inferred")
            applied_tags.append(tag)
            out.notes.append(tr("change.more", lang, tag=lab(tag)))
        cur = out.state.interests.get(tag)
        if phrase and cur is not None and not cur.avoid and not cur.evidence:
            cur.evidence = interest_evidence(phrase, user_text)


def _finish(ctx: ApplyContext) -> None:
    """価値の答えと条件の言い方を当て、条件・嗜好が変わったかを out.changed に決める。"""
    args, data, explicit_values, lang = ctx.args, ctx.data, ctx.explicit_values, ctx.lang
    out, preference_text, state, today = ctx.out, ctx.preference_text, ctx.state, ctx.today
    user_text, values_card = ctx.user_text, ctx.values_card
    # 条件・嗜好・時刻・日付（と雨の日版）のどれかが変わったかを out.changed にする。変わらなければ質問のターンになりうる。
    # 地域は数えない（地名の照合は地域を決めるので、「元滝の駐車場は？」のような質問でも替わってしまう）
    apply_values(args, out, state, preference_text, lang, data, explicit=explicit_values)
    if values_card:
        observe_intake(out.state, preference_text)
    if not is_question(user_text):
        out.state = apply_conditions(out.state, user_text, today, data, lang)
    note_said(out.state, user_text)
    out.changed = without_area(out.state) != without_area(state)


def without_area(state: PlanState) -> dict:
    """地域に関わる項目を除いた state の辞書（変更の有無の比較用）。"""
    d = state.model_dump(mode="json")
    d.pop("excluded_areas", None)
    # 地名の照合だけでは変更扱いにしない（例: 「元滝の駐車場は？」）。excluded_areas と同じ扱い
    d["conditions"].pop("areas", None)
    return d


def apply_time_texts(
    args: PlanDayArgs,
    out: Applied,
    today: Date,
    now_minutes: int | None,
    act: Callable[[str, Any], bool],
    user_text: str | None = None,
    lang: str = "ja",
) -> bool:
    """出発・終了の語句をコードが解いて条件にする（LLM に計算させない）。

    start_text・end_text のどちらに書かれていても、出発は出発、終了は終了として読む
    （「14時に出て夕方まで」を start_text に入れることがある）。解けない語句は捨てる。
    遅すぎる出発（ActionError）は条件にせず dropped に入れ、ターンは続ける。プランを組めたときは
    warnings の注記で伝える（黙って 9:00 で組まない）。
    採否によらず時刻が解けたかを返す（未解決の案内用）。
    """
    texts = [("start_text", args.start_text), ("end_text", args.end_text)]
    if not args.start_text and not args.end_text:
        if not user_text:
            return False
        # 聞き返しへの打ち込みの答え（「午後からで」）で LLM が start_text を入れなかった回は、発話の時刻の語句を読む。
        # 解けなければ何もしない（捨てた項目にも入れない）
        texts = [("user_text", user_text)]
    elif user_text:
        # LLM の語句が解けない回（start_text「午前」）の保険に、発話そのものも最後に読む
        texts.append(("user_text", user_text))
    day = out.state.conditions.visit_date.value
    sun = sun_times(day or today)
    if user_text:
        parsed = parse_time_text(user_text, sun)
        if parsed and any(v is not None for v in parsed):
            for name, text in texts:
                if name != "user_text" and text and parse_time_text(text, sun) is None:
                    out.dropped.append(f"{name}:{text}")
            texts = [("user_text", user_text)]
    start = end = None
    for name, text in texts:
        parsed = parse_time_text(text, sun) if text else None
        if text and parsed is None:
            if name != "user_text":
                out.dropped.append(f"{name}:{text}")
            continue
        if parsed is not None:
            start = parsed[0] if start is None else start
            end = parsed[1] if end is None else end
    resolved = start is not None or end is not None
    if start == NOW:
        start = now_minutes if day == today and now_minutes is not None else DAY_START
    if start is not None:
        if start < EARLIEST_START:
            out.warnings.append(tr("err.start_early", lang))
            out.dropped.append(f"start_time:{start}")
            return resolved
        cap = day_end_of(day)
        if not act("start_time", start) and start > cap - DAY_OVER_MARGIN_MIN:
            # 遅すぎる出発は条件にしない（前の出発のまま）。黙って 9:00 で組まず、注記で伝える
            out.warnings.append(tr("note.late_start", lang, start=hm(start), end=hm(cap)))
    if end is not None:
        act("end_time", end)
    return resolved


def apply_values(
    args: PlanDayArgs, out: Applied, state: PlanState, text: str, lang: str, data: PlanningData, *, explicit: bool
) -> None:
    """価値（rest・move など）の言い方を、LLM の引数との照合も含めて当てる。"""
    likes, dislikes = value_mentions(text, lang)
    for item in args.values:
        evidence = mask_value_names(item.evidence, data).strip()
        if OMAKASE_VALUES.search(item.evidence or ""):
            # 「おまかせで」から価値を推さない
            out.dropped.append("values:" + item.value)
            continue
        if (
            (
                item.value in (likes if item.direction == "like" else dislikes)
                or item.value in value_mentions(item.evidence, lang)[item.direction != "like"]
            )
            and evidence_ok(item.evidence, text)
            and evidence
            and evidence_ok(evidence, mask_value_names(text, data))
        ):
            dest = likes if item.direction == "like" else dislikes
            if item.value not in dest:
                dest.append(item.value)
        else:
            out.dropped.append("values:" + item.value)
    if explicit and (likes or OMAKASE_VALUES.search(text)):
        out.state.chosen_values = []
        if likes:
            choose_values(out.state, likes[:2], source="text")
        if "values" not in out.state.asked:
            out.state.asked.append("values")
        push_history(out.state, "choose", ",".join(likes[:2]) or "omakase", "values", None)
        if dislikes:
            apply_value_words(out.state, [], dislikes, source="text")
    else:
        recent = [
            h
            for h in out.state.history
            if h.seq > max((h.seq for h in state.history), default=0) and h.kind == "value" and h.reason == "refine"
        ]
        observed = {h.target for h in recent}
        apply_value_words(
            out.state,
            [v for v in likes if v not in observed],
            [v for v in dislikes if v not in observed],
            source="refine",
        )
        for value in likes:
            if value not in out.state.chosen_values and len(out.state.chosen_values) < 2:
                out.state.chosen_values.append(value)
