"""聞き返しへの答えを、LLM を使わずに状態へ当てて次の問いを返す。聞き取り（intake）の途中の答え（answer_intake）、
価値の問いへの答え（answer_pending_values）、聞き返しの文を問いの書き手で仕上げる finalize_turn_question。
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date as Date
from datetime import datetime

from app.catalog.activity_store import PlanningData, get_planning_data
from app.core.settings import Settings
from app.schemas.plan import PlanAction, PlanPayload, PlanState, Question, QuestionOption, ValueId
from app.usecases.dialogue.plan_day_routing import (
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
from app.usecases.dialogue.question_intent import question_not_plan
from app.usecases.dialogue.question_writer import write_question
from app.usecases.i18n import t as tr
from app.usecases.planning.apply.apply_args import apply_args
from app.usecases.planning.apply.intake_answer import fully_read, no_plan_change, read_pending
from app.usecases.planning.apply.preferences import apply_value_words, push_history
from app.usecases.planning.apply.stay import parse_stay
from app.usecases.planning.core.dates import JST, find_date_phrases
from app.usecases.planning.core.origin import (
    origin_context,
    origin_question,
    remember_origin,
    resolve_place,
    stated_origin,
)
from app.usecases.planning.core.out_of_area import outside_origin, rejected_plan
from app.usecases.planning.core.plan_context import active as intake_active
from app.usecases.planning.core.turn_args import PlanDayArgs, PlanTurn, Replan
from app.usecases.planning.read.condition_mentions import (
    CHILD_JA,
    COMPANIONS,
    COMPANIONS_EN,
    car_mention,
    safety_mentions,
)
from app.usecases.planning.read.date_proposals import carry_period
from app.usecases.planning.read.edit_parse import (
    ADD,
    edit_clauses,
    is_edit_request,
    is_plan_question,
    mentioned_activities,
)
from app.usecases.planning.read.request_kind import NO, YES, safety_question, short_reply, stop_questions_requested
from app.usecases.planning.read.value_mentions import OMAKASE_VALUES, mask_value_names, value_mentions
from app.usecases.planning.run.engine import build_plan, plan
from app.usecases.planning.write import situational
from app.usecases.planning.write.experience import more_payload
from app.usecases.planning.write.intake_cards import skip_requested
from app.usecases.text import nfkc

SITUATIONAL_WORDS = {
    "rain": (("屋内", "indoors", "indoor"), ("外", "outside", "outdoor")),
    "peak": (("優先", "prioritize"), ("こだわらない", "こだわりません", "not important", "no need")),
    "booking": (("予約", "keep", "book"), ("替え", "replace")),
    "bear": (("続け", "keep"), ("避け", "avoid")),
    "walk": (("少なめ", "短く", "less", "short"), ("そのまま", "usual")),
    "repeat": (("別の", "different"), ("同じ", "same")),
    "has_car": (("車あり", "drive"), ("車なし", "no car")),
    "effort": (("らく", "easy"), ("ふつう", "moderate"), ("しっかり", "active")),
}


def pending_intake_action(
    shown: PlanPayload | None, text: str, lang: str = "ja", today: Date | None = None
) -> PlanAction | None:
    text = re.sub(r"^[。.!！?？\s]+|[。.!！?？\s]+$", "", text)
    if not (shown and shown.status == "need_question" and shown.question and len(text.strip()) <= 160):
        return None
    if not pending_answer(shown, text, lang, today or Date(2000, 1, 1), get_planning_data()):
        return None
    key = shown.question.key
    if skip_requested(text):
        return next((o.action.model_copy(deep=True) for o in shown.question.options if o.skip), None)
    if key in SITUATIONAL_WORDS:
        options = [o for o in shown.question.options if not o.skip]
        word = short_reply(text)
        index = 0 if word in YES else 1 if word in NO else None
        if index is None:
            # 否定の文も、曖昧な語の部分一致より発話の一致を先に読む
            def answer_text(value):
                return re.sub(r"^[。.!！?？\s]+|[。.!！?？\s]+$", "", value.casefold())

            matches = [i for i, o in enumerate(options) if o.answer and answer_text(o.answer) == answer_text(text)]
            if (
                not matches
                and key == "booking"
                and re.search(r"予約(?:なし|しない)|\b(?:without booking|no booking)\b", text, re.I)
            ):
                matches = [1]
            if not matches:
                matches = [i for i, o in enumerate(options) if o.label.casefold() in text.casefold()]
            if not matches:
                matches = [
                    i for i, words in enumerate(SITUATIONAL_WORDS[key]) if any(w in text.casefold() for w in words)
                ]
            if len(matches) == 1:
                index = matches[0]
        if index is not None and index < len(options):
            return options[index].action.model_copy(deep=True)
    if key == "stay":
        parsed = parse_stay(text, lang, today=shown.plan_state.conditions.visit_date.value == today)
        if parsed:
            return PlanAction(kind="set_condition", key="stay", value=text)
    if key == "origin":
        if is_edit_request(text) and mentioned_activities(text, get_planning_data()):
            # 「湿原も入れたい」を出発地そのものにしない。通常経路で答えと名指しを別々に読む
            return None
        if re.search(
            r"[?？]|どこ|いつ|何|どう|ですか|ますか|教えて|\b(?:what|where|when|how|can|is|are)\b", text, re.I
        ) or find_date_phrases(text, today or datetime.now(JST).date()):
            return None
        if condition_change(text, today or Date(2000, 1, 1), origin_words=False) and not (
            resolve_place(text, get_planning_data(), lang) or stated_origin(text, get_planning_data(), lang)
        ):
            return None  # 出発地の言い方だけなら、読めなくても出発地の答え（場所が分からなかったと返す）。ほかの条件が混じるなら通常の経路へ
        if re.search(
            r"現在地|今いる(?:ところ|場所)|\b(?:current location|my location)\b", text, re.I
        ) and not resolve_place(text, get_planning_data(), lang):
            return PlanAction(kind="chip", chip_id="origin:here")
        found = stated_origin(text, get_planning_data(), lang)
        if found:
            return None  # 元の言い方のまま読むと、代表のラベルが残る
        return PlanAction(kind="set_condition", key="origin", value=text.strip())
    return None


def remember_intake_names(state: PlanState, text: str, data: PlanningData) -> None:
    """問いの答えとは別に、明示された体験を覚える。"""
    for clause in edit_clauses(text):
        # 日本語の読点も操作の境界。外す依頼は引き続き扱わない。
        for body in re.split(r"[、,]", clause):
            if not re.search(ADD + r"|\b(?:add|include|put|fit in)\b", body, re.I) or re.search(
                r"外して|やめ|入れない|入れません|\b(?:not|without|don't|no|remove|drop|skip)\b", body, re.I
            ):
                continue
            for aid in mentioned_activities(body, data):
                if state.focus is None or state.focus == aid:
                    state.focus = aid
                elif aid not in state.day.include and len(state.day.include) < 4:
                    state.day.include[aid] = "any"
                push_history(state, "named", aid, "text", None)


def _ack_intake_names(payload: PlanPayload, before_names: int, data: PlanningData, lang: str) -> None:
    """決定的な回答経路でも、名指しを覚えたことを一文で返す。"""
    names = [
        h.target
        for h in payload.plan_state.history
        if h.kind == "named" and h.seq > before_names and h.target is not None
    ]
    ack = (" " if lang == "en" else "").join(
        tr("intake.named_add", lang, title=data.activities[aid].name(lang)) for aid in dict.fromkeys(names)
    )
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
    for key in ("intake.ack0", "intake.ack1", "intake.ack2", "intake.skip0", "intake.skip1", "intake.skip2"):
        head = re.escape(tr(key, lang, value="\x00")).replace("\x00", r"[^。.!?]+?")
        m = re.match(head + r"\s*", text)
        if m:
            return text[m.end() :]
    return text


async def answer_intake(turn: PlanTurn, settings: Settings | None, replan: Replan) -> PlanPayload | None:
    """聞き取りの途中の答えを LLM なしで読んで状態に当て、次の問いを返す（読めなければ None）。

    replan は組み直し（run_plan_day）。条件だけ当てて組み直すときに呼び戻す。"""
    if safety_question(turn.user_text):
        shown = turn.plan_payload
        if (
            shown
            and shown.status in ("need_question", "need_date", "need_time", "need_experience")
            and intake_active(shown.plan_state)
        ):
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
    if shown and shown.question and shown.question.key == "proposal_direction":
        return None
    payload = await _no_plan_change_reply(turn, settings, shown, now, data, replan)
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
        assert shown is not None  # proceeding は shown があるときだけ真
        current = with_pending_card(shown)
        question = current.question
        if question and DELEGATION.get(question.key) == "skip":
            payload = clarification_payload(shown, turn.user_text, turn.lang, kind="choose")
            assert payload is not None  # shown があれば確認の payload を返す
            turn.payloads.append(payload)
            return payload
    delegated = bool(
        shown
        and intake_active(shown.plan_state)
        and shown.status.startswith("need_")
        and (omakase_reply(turn.user_text) or proceeding)
    )
    action = (
        omakase_action(shown)
        if delegated
        else pending_intake_action(turn.plan_payload, turn.user_text, turn.lang, now.date())
    )
    if action is None:
        return await _read_pending_answer(turn, settings, shown, now, data, replan)
    return await _apply_pending_action(turn, settings, shown, now, data, action, delegated)


def _family_party_question(turn: PlanTurn, settings: Settings | None) -> PlanPayload | None:
    """「家族3人」だけの発話に、お子さんも一緒かを聞き返す。"""
    family = re.search(r"家族\s*([1-9]\d*)人", unicodedata.normalize("NFKC", turn.user_text))
    if (
        family
        and int(family[1]) <= 50
        and not safety_mentions(turn.user_text).get("youngest")
        and not re.search(r"大人のみ|大人だけ", turn.user_text)
        and not (turn.plan_payload and turn.plan_payload.status == "ok")
    ):
        state = turn.current_state().model_copy(deep=True)
        now = turn.now or datetime.now(JST)
        state = apply_args(
            PlanDayArgs(), state, turn.user_text, now.date(), get_planning_data(settings), time_from_text=True
        ).state
        state.conditions.party_size.value = int(family[1])
        state.conditions.party_size.status = "confirmed"
        if state.conditions.youngest.status != "confirmed":
            state.conditions.youngest.status = "default"
            state.intake = True
            if "party" not in state.asked:
                state.asked.append("party")
            question = Question(
                key="party",
                text="お子さんも一緒ですか？",
                options=[
                    QuestionOption(
                        label="大人のみ",
                        answer="大人のみです",
                        action=PlanAction(kind="set_condition", key="youngest", value="none"),
                    ),
                    QuestionOption(
                        label="子どもも一緒",
                        answer="子どもも一緒です",
                        action=PlanAction(kind="set_condition", key="party_children", value=True),
                    ),
                ],
            )
            question.lead = f"ご家族{family[1]}人ですね。"
            question.text = question.lead + question.text
            payload = PlanPayload(status="need_question", plan_state=state, question=question)
            turn.payloads.append(payload)
            return payload
    return None


def _outside_origin_reply(
    turn: PlanTurn, shown: PlanPayload | None, now: datetime, data: PlanningData
) -> PlanPayload | None:
    """対象範囲の外の出発地は、表示中のプランなら断りを、無ければ出発地の聞き直しを返す。"""
    pending_origin = bool(shown and shown.question and shown.question.key == "origin")
    outside = outside_origin(
        turn.user_text,
        data,
        bare=pending_origin or bool(shown and shown.status.startswith("need_") and intake_active(shown.plan_state)),
    )
    if outside:
        if shown and shown.status == "ok":
            payload = rejected_plan(shown, outside, turn.lang)
        else:
            state = turn.current_state().model_copy(deep=True)
            payload = PlanPayload(
                status="need_question",
                plan_state=state,
                question=origin_question(
                    state, data, turn.lang, unknown=outside, ctx=origin_context(data, state, now, turn.weather)
                ),
            )
        turn.payloads.append(payload)
        return payload
    return None


async def _no_plan_change_reply(
    turn: PlanTurn,
    settings: Settings | None,
    shown: PlanPayload | None,
    now: datetime,
    data: PlanningData,
    replan: Replan,
) -> PlanPayload | None:
    """行程が組めなかった（no_plan）あとの条件の変更は、通常の組み直しへ渡す。"""
    if shown and shown.status == "no_plan":
        if no_plan_change(turn.user_text, now.date(), data, turn.lang):
            turn.intake_reading = True
            try:
                return await replan(PlanDayArgs(), turn, settings)
            finally:
                turn.intake_reading = False
    return None


def _more_experiences_reply(
    turn: PlanTurn, shown: PlanPayload | None, now: datetime, data: PlanningData
) -> PlanPayload | None:
    """体験の候補への「ほかには？」は、続きの候補を返す。"""
    if shown and shown.status == "need_experience" and shown.question and shown.question.kind == "experience":
        if more_experiences(turn.user_text) and not mentioned_activities(turn.user_text, data):
            payload = more_payload(shown, now, turn.weather, data, turn.lang)
            turn.payloads.append(payload)
            return payload
    return None


async def _stop_asking_reply(
    turn: PlanTurn, settings: Settings | None, shown: PlanPayload | None, now: datetime, data: PlanningData
) -> PlanPayload | None:
    """「もう組んで」と聞き取りの打ち切りを頼まれたら、残りの問いを省いて組む。"""
    if (
        shown
        and intake_active(shown.plan_state)
        and shown.status.startswith("need_")
        and stop_questions_requested(turn.user_text)
    ):
        state = turn.current_state()
        before_names = max((h.seq for h in state.history), default=0)
        remember_intake_names(state, turn.user_text, data)
        remember_origin(state, [turn.user_text], data, turn.lang)
        situational.stop_asking(state)
        # 体験の札も任意。日付・時間・出発地・同行者と成立条件は残す。
        if "experience" not in state.asked:
            state.asked.append("experience")
        if "agentq_stop_requested" not in state.asked:
            state.asked.append("agentq_stop_requested")
        key = shown.question.key if shown.question else None
        candidate = (
            next((c for c in shown.question_candidates if c.id == shown.question.candidate_id), None)
            if shown.question
            else None
        )
        action = (
            PlanAction(kind="skip_question", key=key)
            if key in ("values", "interest")
            or (key in SITUATIONAL_WORDS and candidate and candidate.kind == "preference")
            else None
        )
        if shown.status == "need_experience":
            action = PlanAction(kind="chip", chip_id="omakase")
        if turn.weather is not None:
            payload = plan(state, now, turn.weather, action, data=get_planning_data(settings), lang=turn.lang)
        else:
            payload = await build_plan(state, action, now=now, settings=settings, lang=turn.lang)
        _ack_intake_names(payload, before_names, data, turn.lang)
        payload = await finalize_turn_question(payload, turn, settings)
        turn.payloads.append(payload)
        return payload
    return None


async def _read_pending_answer(
    turn: PlanTurn,
    settings: Settings | None,
    shown: PlanPayload | None,
    now: datetime,
    data: PlanningData,
    replan: Replan,
) -> PlanPayload | None:
    """カードの選択肢に当たらない答えを、自由な文として読む（読めなければ None）。"""
    payload = await read_pending(turn, settings, replan)
    if payload is None and shown and intake_active(shown.plan_state):
        # 質問と条件が別の句なら、読めた答えを優先して反映する。
        clauses = re.split(r"[?？。!！]", turn.user_text)
        # 句のどれかが質問のときだけ分ける（「写真を撮りたい。元滝伏流水へ」のような希望の文は分けない）
        asked = any(c.strip() and is_plan_question(c.strip(), intake=True) for c in clauses)
        answers = [c.strip() for c in clauses if c.strip() and fully_read(c.strip(), now.date(), data, turn.lang)]
        if asked and len(clauses) > 1 and answers:
            original = turn.user_text
            turn.user_text = "、".join(answers)
            try:
                payload = await read_pending(turn, settings, replan)
            finally:
                turn.user_text = original
    if (
        payload is None
        and shown
        and shown.status in ("need_question", "need_date", "need_time", "need_experience")
        and intake_active(shown.plan_state)
    ):
        if pending_clarification(shown, turn.user_text) != "explain" and is_plan_question(turn.user_text, intake=True):
            turn.intake_question = True
    return payload


async def _apply_pending_action(
    turn: PlanTurn,
    settings: Settings | None,
    shown: PlanPayload | None,
    now: datetime,
    data: PlanningData,
    action: PlanAction,
    delegated: bool,
) -> PlanPayload:
    """選んだ答え（action）を状態に当てて組み直し、受け止めの一文と次の問いを付けて返す。"""
    state = turn.current_state()
    before_names = max((h.seq for h in state.history), default=0)
    remember_intake_names(state, turn.user_text, data)
    remember_origin(state, [turn.user_text], data, turn.lang)
    if turn.weather is not None:
        payload = plan(state, now, turn.weather, action, data=get_planning_data(settings), lang=turn.lang)
    else:
        payload = await build_plan(state, action, now=now, settings=settings, lang=turn.lang)
    _ack_intake_names(payload, before_names, data, turn.lang)
    if delegated:
        assert shown is not None  # delegated は shown があるときだけ真
        if payload.status == "need_experience":
            payload.notes, payload.date_chips = list(shown.notes), list(shown.date_chips)
        else:
            carry_period(shown, payload, turn.lang)
        chosen = next((o.label for o in shown.question.options if o.action == action), "") if shown.question else ""
        if action.key == "visit_date":
            chosen = next((c.label for c in shown.date_chips if c.date.isoformat() == action.value), str(action.value))
            if turn.lang == "en" and action.value == now.date().isoformat():
                chosen = f"today, {now.strftime('%b')} {now.day}"
        if chosen and action.kind != "skip_question" and action.value != "omakase" and action.chip_id != "omakase":
            ack = f"I'll use {chosen}. " if turn.lang == "en" else f"では、{chosen}で進めますね。"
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


def pending_values_answer_guard(turn: PlanTurn) -> bool:
    """表示中の価値の問いへの短い答えだけか（ほかの聞き取りの情報を含まない）。"""
    shown = turn.plan_payload
    if not (shown and shown.status == "need_question" and shown.question and shown.question.key == "values"):
        return False
    if not pending_answer(
        shown, turn.user_text, turn.lang, (turn.now or datetime.now(JST)).date(), get_planning_data()
    ):
        return False
    if stated_origin(turn.user_text, get_planning_data(), turn.lang):
        return False
    text = nfkc(turn.user_text).lower()
    today = (turn.now or datetime.now(JST)).date()
    # 近道が、ほかの依頼や聞き取りの情報を飲み込まないようにする
    # 価値の問いへの答えでは「〜を知りたい」は問いではない（learn の答え）。疑問の形・疑問詞だけを問いとみる
    asks = bool(
        re.search(
            r"[?？]|どこ|いつ|なに|何|どう|どれ|いくら|ですか|ますか|でしょうか|教えて|\b(?:what|where|when|which|how (?:much|long|far|do|can)|is there|are there|can i|can we)\b",
            text,
        )
    )
    if (
        len(text) > 160
        or asks
        or re.search(r"\d", text)
        or find_date_phrases(text, today)
        or safety_mentions(text)
        or car_mention(text)
        or re.search(r"雨が心配|\bworried about rain\b", text)
        or CHILD_JA.search(text)
        or COMPANIONS.search(text)
        or COMPANIONS_EN.search(text)
        or re.search(
            r"(?<!自転)車|ペット|犬|猫|同行|二人|三人|夫婦|午前|午後|朝|昼|夜|夕方|時刻|週|曜日|今日|明日|来月|今月|今度|\b(?:car|children|kids?|party|friends?|family|couple|two|three|morning|afternoon|evening|night|noon|hours?|time|week|month|today|tomorrow)\b",
            text,
        )
        or mask_value_names(re.sub(r"鳥海山|鳥海|mt\.? ?chokai|chokai", "", text))
        != re.sub(r"鳥海山|鳥海|mt\.? ?chokai|chokai", "", text)
    ):
        return False  # 公園そのもの（鳥海山）は場所の指定ではない。ほかの地名・体験名は LLM の道すじへ
    return bool(text.strip())


def pending_values_action(turn: PlanTurn) -> PlanAction | None:
    """自由文でも、価値の問いへの答えと読めれば、ボタンを押したときと同じ操作にする。"""
    if not pending_values_answer_guard(turn):
        return None
    text = turn.user_text
    likes, _ = value_mentions(text, turn.lang, broad=True)
    if likes:
        return PlanAction(kind="set_condition", key="values", value=",".join(likes[:2]))
    if OMAKASE_VALUES.search(turn.user_text):
        return PlanAction(kind="set_condition", key="values", value="omakase")
    return None


async def answer_pending_values(turn: PlanTurn, settings: Settings) -> PlanPayload | None:
    action = pending_values_action(turn)
    if action is None:
        return None
    _, dislikes = value_mentions(turn.user_text, turn.lang, broad=True)
    return await apply_pending_values_answer(turn, settings, action, dislikes)


async def apply_pending_values_answer(
    turn: PlanTurn,
    settings: Settings,
    action: PlanAction,
    dislikes: list[ValueId],
) -> PlanPayload:
    """ボタンを押したときと共通の適用。観測と発話の保存は router が行う。"""
    now = turn.now or datetime.now(JST)
    state = turn.current_state()
    apply_value_words(state, [], dislikes, source="text")
    if turn.weather is not None:
        payload = plan(state, now, turn.weather, action, data=get_planning_data(settings), lang=turn.lang)
    else:
        payload = await build_plan(state, action, now=now, settings=settings, lang=turn.lang)
    # 価値の札に話題の語で答えたときも、受け止めではその語を映す
    if payload.question and not any(value_mentions(turn.user_text, turn.lang)):
        topic = re.search(r"紅葉|温泉|滝|autumn leaves|fall colors|hot springs?|waterfalls?", turn.user_text, re.I)
        if topic:
            # 画面（コードが書く文）の言語に合わせた語にする（日本語の画面で英語の発話でも「waterfallsですね」にしない）
            word = (
                "紅葉"
                if re.search(r"autumn|fall|紅葉", topic[0], re.I)
                else "温泉"
                if re.search(r"hot|温泉", topic[0], re.I)
                else "滝"
            )
            if turn.lang == "en":
                word = {"紅葉": "autumn leaves", "温泉": "hot springs", "滝": "waterfalls"}[word]
            ack = tr("intake.topic", turn.lang, topic=word)
            payload.question.lead = ack + (" " if turn.lang == "en" else "")
            payload.question.text = payload.question.lead + tr("values.cards_after_ack", turn.lang)
    payload = await finalize_turn_question(payload, turn, settings)
    shown = turn.plan_payload
    assert shown is not None  # 聞き取りの答えは表示中のカードがあるときだけ読む
    if payload.status == "need_experience":
        payload.notes, payload.date_chips = list(shown.notes), list(shown.date_chips)
    else:
        carry_period(shown, payload, turn.lang)
    turn.payloads.append(payload)
    return payload


async def finalize_turn_question(payload: PlanPayload, turn: PlanTurn, settings: Settings | None) -> PlanPayload:
    now = turn.now or datetime.now(JST)

    async def replan(state):
        if turn.weather is not None:
            return plan(state, now, turn.weather, data=get_planning_data(settings), lang=turn.lang)
        return await build_plan(state, now=now, settings=settings, lang=turn.lang)

    return await write_question(payload, settings, turn.lang, replan)
