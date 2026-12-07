"""聞き取り（intake）の途中の答えを、LLM を使わずに状態へ当てて次の問いを返す。
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date as Date
from datetime import datetime

from app.catalog.activity_store import PlanningData, get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.usecases.i18n import t as tr
from app.usecases.pending_reply import (
    DELEGATION,
    clarification_payload,
    condition_change,
    more_experiences,
    omakase_action,
    omakase_reply,
    pending_answer,
    pending_clarification,
    proceed_reply,
    with_pending_card,
)
from app.usecases.planning import situational
from app.usecases.planning.apply_args import apply_args
from app.usecases.planning.condition_mentions import safety_mentions
from app.usecases.planning.date_proposals import carry_period
from app.usecases.planning.dates import JST, find_date_phrases
from app.usecases.planning.edit_parse import _ADD, edit_clauses, is_edit_request, is_plan_question, mentioned_activities
from app.usecases.planning.engine import build_plan, plan
from app.usecases.planning.experience import more_payload
from app.usecases.planning.intake import active as intake_active
from app.usecases.planning.intake import skip_requested
from app.usecases.planning.intake_read import fully_read, no_plan_change, read_pending
from app.usecases.planning.origin import origin_context, origin_question, remember_origin, resolve_place, stated_origin
from app.usecases.planning.out_of_area import outside_origin, rejected_plan
from app.usecases.planning.preferences import _push_history
from app.usecases.planning.question_turn import finalize_turn_question
from app.usecases.planning.request_kind import _NO, _YES, _short_reply, safety_question, stop_questions_requested
from app.usecases.planning.stay import parse_stay
from app.usecases.planning.turn_args import PlanDayArgs, PlanTurn
from app.usecases.question_intent import question_not_plan

_SITUATIONAL_WORDS = {
    'rain': (('屋内', 'indoors', 'indoor'), ('外', 'outside', 'outdoor')),
    'peak': (('優先', 'prioritize'), ('こだわらない', 'こだわりません', 'not important', 'no need')),
    'booking': (('予約', 'keep', 'book'), ('替え', 'replace')),
    'bear': (('続け', 'keep'), ('避け', 'avoid')),
    'walk': (('少なめ', '短く', 'less', 'short'), ('そのまま', 'usual')),
    'repeat': (('別の', 'different'), ('同じ', 'same')),
    'has_car': (('車あり', 'drive'), ('車なし', 'no car')),
    'effort': (('らく', 'easy'), ('ふつう', 'moderate'), ('しっかり', 'active')),
}


def pending_intake_action(shown: PlanPayload | None, text: str, lang: str = 'ja',
                          today: Date | None = None) -> PlanAction | None:
    text = re.sub(r"^[。.!！?？\s]+|[。.!！?？\s]+$", "", text)
    if not (shown and shown.status == 'need_question' and shown.question and len(text.strip()) <= 160):
        return None
    if not pending_answer(shown, text, lang, today or Date(2000, 1, 1), get_planning_data()):
        return None
    key = shown.question.key
    if skip_requested(text):
        return next((o.action.model_copy(deep=True) for o in shown.question.options if o.skip), None)
    if key in _SITUATIONAL_WORDS:
        options = [o for o in shown.question.options if not o.skip]
        word = _short_reply(text)
        index = 0 if word in _YES else 1 if word in _NO else None
        if index is None:
            # 計画58-D：否定の文も、曖昧な語の部分一致より発話の一致を先に読む。
            def answer_text(value):
                return re.sub(r"^[。.!！?？\s]+|[。.!！?？\s]+$", "", value.casefold())
            matches = [i for i, o in enumerate(options) if o.answer and answer_text(o.answer) == answer_text(text)]
            if not matches and key == "booking" and re.search(r"予約(?:なし|しない)|\b(?:without booking|no booking)\b", text, re.I):
                matches = [1]
            if not matches:
                matches = [i for i, o in enumerate(options) if o.label.casefold() in text.casefold()]
            if not matches:
                matches = [i for i, words in enumerate(_SITUATIONAL_WORDS[key]) if any(w in text.casefold() for w in words)]
            if len(matches) == 1:
                index = matches[0]
        if index is not None and index < len(options):
            return options[index].action.model_copy(deep=True)
    if key == 'stay':
        parsed = parse_stay(text,lang,today=shown.plan_state.conditions.visit_date.value == today)
        if parsed:
            return PlanAction(kind='set_condition',key='stay',value=text)
    if key == 'origin':
        if is_edit_request(text) and mentioned_activities(text, get_planning_data()):
            # 「湿原も入れたい」を出発地そのものにしない。通常経路で答えと名指しを別々に読む。計画58
            return None
        if (re.search(r'[?？]|どこ|いつ|何|どう|ですか|ますか|教えて|\b(?:what|where|when|how|can|is|are)\b',text,re.I)
                or find_date_phrases(text,today or datetime.now(JST).date())):
            return None
        if condition_change(text, today or Date(2000, 1, 1)) and not (resolve_place(text, get_planning_data(), lang) or stated_origin(text, get_planning_data(), lang)):
            return None
        found = stated_origin(text, get_planning_data(), lang)
        if found:
            return None  # Read the original phrase so representative labels survive.
        return PlanAction(kind='set_condition',key='origin',value=text.strip())
    return None


def remember_intake_names(state: PlanState, text: str, data: PlanningData) -> None:
    """計画58：問いの答えとは別に、明示された体験を覚える（会話545）。"""
    for clause in edit_clauses(text):
        # 日本語の読点も操作の境界。外す依頼は引き続き扱わない。
        for body in re.split(r"[、,]", clause):
            if (not re.search(_ADD + r"|\b(?:add|include|put|fit in)\b", body, re.I)
                    or re.search(r"外して|やめ|入れない|入れません|\b(?:not|without|don't|no|remove|drop|skip)\b", body, re.I)):
                continue
            for aid in mentioned_activities(body, data):
                if state.focus is None or state.focus == aid:
                    state.focus = aid
                elif aid not in state.day.include and len(state.day.include) < 4:
                    state.day.include[aid] = "any"
                _push_history(state, "named", aid, "text", None)


def _ack_intake_names(payload: PlanPayload, before_names: int, data: PlanningData, lang: str) -> None:
    """決定的な回答経路でも、名指しを覚えたことを一文で返す。計画58"""
    names = [h.target for h in payload.plan_state.history if h.kind == "named" and h.seq > before_names]
    ack = (" " if lang == "en" else "").join(tr("intake.named_add", lang, title=data.activities[aid].name(lang)) for aid in dict.fromkeys(names))  # pyright: ignore[reportArgumentType]
    if ack:
        if payload.question:
            prefix = ack + (" " if lang == "en" else "")
            payload.question.text = prefix + payload.question.text
            payload.question.lead = prefix + payload.question.lead
        elif payload.notes:
            payload.notes[0] = ack + (" " if lang == "en" else "") + payload.notes[0]
        else:
            payload.notes.insert(0, ack)


def _drop_intake_ack(text: str, lang: str) -> str:
    """先頭の定型の受け止め（intake.ack*／intake.skip*）を1つ外す。"""
    for key in ('intake.ack0', 'intake.ack1', 'intake.ack2', 'intake.skip0', 'intake.skip1', 'intake.skip2'):
        head = re.escape(tr(key, lang, value='\x00')).replace('\x00', r'[^。.!?]+?')
        m = re.match(head + r'\s*', text)
        if m:
            return text[m.end():]
    return text


async def answer_pending_intake(turn: PlanTurn, settings: Settings | None) -> PlanPayload | None:
    """聞き取りの途中の答えを LLM なしで読んで状態に当て、次の問いを返す（読めなければ None）。"""
    if safety_question(turn.user_text):
        shown = turn.plan_payload
        if shown and shown.status in ("need_question", "need_date", "need_time", "need_experience") and intake_active(shown.plan_state):
            turn.intake_question = True
        return None
    if turn.intake_reading or question_not_plan(turn.user_text, turn.lang):
        return None
    payload = _family_party_question(turn, settings)
    if payload is not None:
        return payload
    now = turn.now or datetime.now(JST)
    shown = turn.plan_payload
    data = get_planning_data(settings)
    payload = _outside_origin_reply(turn, shown, now, data)
    if payload is not None:
        return payload
    if shown and shown.question and shown.question.key == 'proposal_direction':
        return None
    payload = await _no_plan_change_reply(turn, settings, shown, now, data)
    if payload is not None:
        return payload
    payload = _more_experiences_reply(turn, shown, now, data)
    if payload is not None:
        return payload
    payload = await _stop_asking_reply(turn, settings, shown, now, data)
    if payload is not None:
        return payload
    proceeding = bool(shown and shown.status.startswith("need_") and proceed_reply(turn.user_text))
    if proceeding:
        current = with_pending_card(shown)
        if current.question and DELEGATION.get(current.question.key) == "skip":  # pyright: ignore[reportOptionalMemberAccess]
            payload = clarification_payload(shown, turn.user_text, turn.lang, kind="choose")
            turn.payloads.append(payload)  # pyright: ignore[reportArgumentType]
            return payload
    delegated = bool(shown and intake_active(shown.plan_state) and shown.status.startswith('need_') and (omakase_reply(turn.user_text) or proceeding))
    action = omakase_action(shown) if delegated else pending_intake_action(turn.plan_payload,turn.user_text,turn.lang,now.date())
    if action is None:
        return await _read_pending_answer(turn, settings, shown, now, data)
    return await _apply_pending_action(turn, settings, shown, now, data, action, delegated)


def _family_party_question(turn: PlanTurn, settings: Settings | None) -> PlanPayload | None:
    """「家族3人」だけの発話に、お子さんも一緒かを聞き返す。"""
    family = re.search(r'家族\s*([1-9]\d*)人', unicodedata.normalize('NFKC', turn.user_text))
    if (family and int(family[1]) <= 50 and not safety_mentions(turn.user_text).get("youngest")
            and not re.search(r"大人のみ|大人だけ", turn.user_text)
            and not (turn.plan_payload and turn.plan_payload.status == "ok")):
        state = turn.current_state().model_copy(deep=True)
        now = turn.now or datetime.now(JST)
        state = apply_args(PlanDayArgs(), state, turn.user_text, now.date(), get_planning_data(settings), time_from_text=True).state
        state.conditions.party_size.value = int(family[1])
        state.conditions.party_size.status = 'confirmed'
        if state.conditions.youngest.status != 'confirmed':
            state.conditions.youngest.status = 'default'
            state.intake = True
            if 'party' not in state.asked:
                state.asked.append('party')
            question = Question(key='party', text='お子さんも一緒ですか？', options=[
                QuestionOption(label='大人のみ', answer='大人のみです', action=PlanAction(kind='set_condition', key='youngest', value='none')),
                QuestionOption(label='子どもも一緒', answer='子どもも一緒です', action=PlanAction(kind='set_condition', key='party_children', value=True)),
            ])
            question.lead = f'ご家族{family[1]}人ですね。'
            question.text = question.lead + question.text
            payload = PlanPayload(status='need_question', plan_state=state, question=question)
            turn.payloads.append(payload)
            return payload
    return None


def _outside_origin_reply(turn: PlanTurn, shown: PlanPayload | None, now: datetime, data: PlanningData) -> PlanPayload | None:
    """対象範囲の外の出発地は、表示中のプランなら断りを、無ければ出発地の聞き直しを返す。"""
    pending_origin = bool(shown and shown.question and shown.question.key == 'origin')
    outside = outside_origin(turn.user_text, data, bare=pending_origin or bool(shown and shown.status.startswith('need_') and intake_active(shown.plan_state)))
    if outside:
        if shown and shown.status == 'ok':
            payload = rejected_plan(shown, outside, turn.lang)
        else:
            state = turn.current_state().model_copy(deep=True)
            payload = PlanPayload(status='need_question', plan_state=state,
                                  question=origin_question(state, data, turn.lang, unknown=outside,
                                                           ctx=origin_context(data, state, now, turn.weather)))
        turn.payloads.append(payload)
        return payload
    return None


async def _no_plan_change_reply(turn: PlanTurn, settings: Settings | None, shown: PlanPayload | None, now: datetime,
                                data: PlanningData) -> PlanPayload | None:
    """行程が組めなかった（no_plan）あとの条件の変更は、通常の組み直しへ渡す。"""
    if shown and shown.status == 'no_plan':
        if no_plan_change(turn.user_text, now.date(), data, turn.lang):
            turn.intake_reading = True
            # run_plan_day は answer_pending_intake を呼ぶ側。循環を避けるため、ここだけ実行時に読む
            from app.usecases.planning.run_plan_day import run_plan_day
            try:
                return await run_plan_day(PlanDayArgs(), turn, settings)
            finally:
                turn.intake_reading = False
    return None


def _more_experiences_reply(turn: PlanTurn, shown: PlanPayload | None, now: datetime, data: PlanningData) -> PlanPayload | None:
    """体験の候補への「ほかには？」は、続きの候補を返す。"""
    if shown and shown.status == "need_experience" and shown.question and shown.question.kind == "experience":
        if more_experiences(turn.user_text) and not mentioned_activities(turn.user_text, data):
            payload = more_payload(shown, now, turn.weather, data, turn.lang)
            turn.payloads.append(payload)
            return payload
    return None


async def _stop_asking_reply(turn: PlanTurn, settings: Settings | None, shown: PlanPayload | None, now: datetime,
                             data: PlanningData) -> PlanPayload | None:
    """「もう組んで」と聞き取りの打ち切りを頼まれたら、残りの問いを省いて組む。"""
    if shown and intake_active(shown.plan_state) and shown.status.startswith('need_') and stop_questions_requested(turn.user_text):
        state = turn.current_state()
        before_names = max((h.seq for h in state.history), default=0)
        remember_intake_names(state, turn.user_text, data)
        remember_origin(state, [turn.user_text], data, turn.lang)
        situational.stop_asking(state)
        # 体験の札も任意。日付・時間・出発地・同行者と成立条件は残す。
        if 'experience' not in state.asked:
            state.asked.append('experience')
        if 'agentq_stop_requested' not in state.asked:
            state.asked.append('agentq_stop_requested')
        key = shown.question.key if shown.question else None
        candidate = next((c for c in shown.question_candidates if c.id == shown.question.candidate_id), None) if shown.question else None
        action = PlanAction(kind='skip_question', key=key) if key in ('values', 'interest') or (key in _SITUATIONAL_WORDS and candidate and candidate.kind == 'preference') else None
        if shown.status == 'need_experience':
            action = PlanAction(kind='chip', chip_id='omakase')
        if turn.weather is not None:
            payload = plan(state, now, turn.weather, action, data=get_planning_data(settings), lang=turn.lang)
        else:
            payload = await build_plan(state, action, now=now, settings=settings, lang=turn.lang)
        _ack_intake_names(payload, before_names, data, turn.lang)
        payload = await finalize_turn_question(payload, turn, settings)
        turn.payloads.append(payload)
        return payload
    return None


async def _read_pending_answer(turn: PlanTurn, settings: Settings | None, shown: PlanPayload | None, now: datetime,
                               data: PlanningData) -> PlanPayload | None:
    """カードの選択肢に当たらない答えを、自由な文として読む（読めなければ None）。"""
    payload = await read_pending(turn, settings)
    if payload is None and shown and intake_active(shown.plan_state):
        # 質問と条件が別の句なら、読めた答えを優先して反映する。
        clauses = re.split(r'[?？。!！]', turn.user_text)
        # 句のどれかが質問のときだけ分ける（「写真を撮りたい。元滝伏流水へ」のような希望の文は従来どおり）
        asked = any(c.strip() and is_plan_question(c.strip(), intake=True) for c in clauses)
        answers = [c.strip() for c in clauses if c.strip() and fully_read(c.strip(), now.date(), data, turn.lang)]
        if asked and len(clauses) > 1 and answers:
            original = turn.user_text
            turn.user_text = '、'.join(answers)
            try:
                payload = await read_pending(turn, settings)
            finally:
                turn.user_text = original
    if payload is None and shown and shown.status in ('need_question', 'need_date', 'need_time', 'need_experience') and intake_active(shown.plan_state):
        if pending_clarification(shown, turn.user_text) != 'explain' and is_plan_question(turn.user_text, intake=True):
            turn.intake_question = True
    return payload


async def _apply_pending_action(turn: PlanTurn, settings: Settings | None, shown: PlanPayload | None, now: datetime,
                                data: PlanningData, action: PlanAction, delegated: bool) -> PlanPayload:
    """選んだ答え（action）を状態に当てて組み直し、受け止めの一文と次の問いを付けて返す。"""
    state = turn.current_state()
    before_names = max((h.seq for h in state.history), default=0)
    remember_intake_names(state, turn.user_text, data)
    remember_origin(state, [turn.user_text], data, turn.lang)
    if turn.weather is not None:
        payload = plan(state,now,turn.weather,action,data=get_planning_data(settings),lang=turn.lang)
    else:
        payload = await build_plan(state,action,now=now,settings=settings,lang=turn.lang)
    _ack_intake_names(payload, before_names, data, turn.lang)
    if delegated:
        if payload.status == 'need_experience':
            payload.notes, payload.date_chips = list(shown.notes), list(shown.date_chips)  # pyright: ignore[reportOptionalMemberAccess]
        else:
            carry_period(shown, payload, turn.lang)  # pyright: ignore[reportArgumentType]
        chosen = next((o.label for o in shown.question.options if o.action == action), '') if shown.question else ''  # pyright: ignore[reportOptionalMemberAccess]
        if action.key == 'visit_date':
            chosen = next((c.label for c in shown.date_chips if c.date.isoformat() == action.value), str(action.value))  # pyright: ignore[reportOptionalMemberAccess]
            if turn.lang == 'en' and action.value == now.date().isoformat():
                chosen = f"today, {now.strftime('%b')} {now.day}"
        if chosen and action.kind != "skip_question" and action.value != "omakase" and action.chip_id != "omakase":
            ack = f"I'll use {chosen}. " if turn.lang == 'en' else f"では、{chosen}で進めますね。"
            # 選んだ値の受け止め（「日の入りまでですね。」）は ack と同じことなので重ねない。
            if payload.question:
                payload.question.text = ack + _drop_intake_ack(payload.question.text, turn.lang)
                payload.question.lead = ack + _drop_intake_ack(payload.question.lead, turn.lang)
            else:
                payload.notes = [_drop_intake_ack(x, turn.lang) for x in payload.notes]
                payload.notes.insert(0, ack.strip())
    payload = await finalize_turn_question(payload, turn, settings)
    turn.payloads.append(payload)
    return payload
