"""LLM のグラフに入る前の、直前のやり取りへの返事・聞き取り・雑談（履歴を読んだあとの段）。

直前のやり取りを踏まえた提案・日没・文脈の返事、「それで」による編集の採用、聞き取りカードへの答え、
雑談（LLM を1回だけ呼ぶ）、プランを組む返事。各段は `async def stage(ctx) -> AsyncIterator[dict]` で、
イベントを返した段でターンが終わる。`read_*` は ctx に値を書くだけの下ごしらえで、entry.ROUTE では Prepare として走る。
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.messages import SystemMessage

from app.catalog.activity_store import get_planning_data
from app.clients import jma_client
from app.schemas.chat import TokenEvent
from app.schemas.plan import PlanAction
from app.usecases.answers import value_answer
from app.usecases.answers.highlights import compute_highlights
from app.usecases.chat_turn import answer_repair, llm_factory, plan_narration
from app.usecases.chat_turn.context import TurnContext, assistant_texts, message_role, message_text
from app.usecases.chat_turn.graph_state import to_lc_messages
from app.usecases.chat_turn.prompt_blocks import current_date_block
from app.usecases.chat_turn.sources import turn_sources
from app.usecases.chat_turn.sse_events import NO_GROUNDED_ANSWER, NO_GROUNDED_ANSWER_EN, done_event, sse_event
from app.usecases.dialogue.plan_day_routing import (
    clarification_payload,
    omakase_reply,
    proceed_reply,
    resume_plan_request,
)
from app.usecases.dialogue.question_writer import plan_event_data
from app.usecases.dialogue.reply_guards import (
    dedupe_confirmation,
    drop_recent_sentences,
    minimal_ack,
    omit_repeated_pending_question,
    plan_ack,
    repeats_recent,
    reply_key,
    small_talk_retry_instruction,
    strip_history_markers,
)
from app.usecases.dialogue.small_talk_reply import (
    grounded_ack,
    is_weather_mood,
    small_talk_instruction,
    small_talk_kind,
)
from app.usecases.i18n import t as tr
from app.usecases.lang import EN, answer_language
from app.usecases.planning.core.origin import remember_origin
from app.usecases.planning.core.turn_args import PartyArg, PlanDayArgs
from app.usecases.planning.read import edit_request as edit_read
from app.usecases.planning.read.edit_parse import edit_turn_requested, is_plan_reflection
from app.usecases.planning.read.edit_request import from_spec
from app.usecases.planning.read.party_roster import adults_only_reply
from app.usecases.planning.read.request_kind import NO, YES, short_reply
from app.usecases.planning.run.pending_answers import (
    SITUATIONAL_WORDS,
    answer_pending_values,
    apply_pending_values_answer,
    pending_values_answer_guard,
)
from app.usecases.planning.run.plan_edit import run_plan_edit
from app.usecases.planning.run.run_plan_day import answer_pending_intake, run_plan_day
from app.usecases.planning.run.shown_plan_replies import (
    acceptance_edit_spec,
    contextual_reply,
    information_reply,
    proposal_reply,
    pure_acceptance,
    sunset_reply,
)
from app.usecases.prompts import SYSTEM_PROMPT

logger = logging.getLogger(__name__)


def read_history(ctx: TurnContext) -> None:
    """直前までの assistant・user の発話を turn に写し、出発地を欠く旧 snapshot では発話から拾う。"""
    turn, settings = ctx.turn, ctx.settings
    previous_messages = list(ctx.messages)
    if previous_messages and message_role(previous_messages[-1]) == "user":
        previous_messages = previous_messages[:-1]
    ctx.previous_messages = previous_messages
    turn.recent_assistant = [message_text(m) for m in previous_messages if message_role(m) == "assistant"][-3:]
    turn.prev_assistant = next(
        (message_text(m) for m in reversed(previous_messages) if message_role(m) == "assistant"), ""
    )
    turn.prev_user = next((message_text(m) for m in reversed(previous_messages) if message_role(m) == "user"), "")
    # 出発地を欠く旧 snapshot でも、ツールを呼ばなかった発話から拾う。
    origin = turn.current_state().origin
    if origin is None or origin.status == "device":
        turn.plan_state = remember_origin(
            turn.current_state(),
            [message_text(m) for m in previous_messages if message_role(m) == "user"],
            get_planning_data(settings),
            turn.lang,
        )
    ctx.shown = turn.plan_payload
    ctx.lang = answer_language(turn.user_text)


async def reply_with_followup_plan(ctx: TurnContext) -> AsyncIterator[dict]:
    """直前の案への返事（提案・日没・文脈）や、情報の問いへの答えを返す。"""
    turn, settings = ctx.turn, ctx.settings
    for reply in (proposal_reply, sunset_reply, contextual_reply):
        payload = None if ctx.force_question else reply(turn, settings)
        if payload:
            turn.payloads.append(payload)
            yield {"event": "plan", "data": plan_event_data(payload)}
            yield sse_event("token", TokenEvent(text=payload.change_note))
            yield done_event()
            return
    followup = information_reply(turn.user_text, ctx.shown, get_planning_data(settings), turn.lang)
    if followup:
        yield sse_event("token", TokenEvent(text=followup))
        yield done_event()


async def accept_offered_edit(ctx: TurnContext) -> AsyncIterator[dict]:
    """案（替える・延ばす・足す）が出ているときの「それで」は、最初の案を選んだのと同じに扱う。"""
    turn, settings, shown = ctx.turn, ctx.settings, ctx.shown
    accepted_spec = None if ctx.force_question else acceptance_edit_spec(turn.latest or shown, turn.user_text)
    if shown and shown.change_note and turn.prev_assistant and shown.change_note.strip() not in turn.prev_assistant:
        accepted_spec = None
    ctx.accepted_spec = accepted_spec
    if accepted_spec is not None:
        # 案（替える・延ばす・足す）が出ているときの「それで」は、最初の案を選んだのと同じ
        if turn.weather is None:
            turn.weather = await jma_client.fetch_weather_context(settings=settings)
        accepted = run_plan_edit([from_spec(accepted_spec)], turn, settings, user_text=turn.user_text)
        yield {"event": "plan", "data": plan_event_data(accepted)}
        accepted_text = plan_narration.chat_plan_text(accepted, turn, settings)
        if accepted_text:
            yield sse_event("token", TokenEvent(text=accepted_text))
        accepted_highlights: list[Any] = []
        try:
            accepted_highlights = compute_highlights(
                accepted_text, turn.user_text, lang=turn.lang, plan_mode=True, plan_payload=accepted
            )
        except Exception:
            logger.exception("highlights: computation failed")
        yield done_event(highlights=accepted_highlights)


def read_reply_shape(ctx: TurnContext) -> None:
    """雑談か・はい／いいえの選択か・編集への同意かを読む（聞き取りと雑談の振り分けに使う）。"""
    turn, shown = ctx.turn, ctx.shown
    talk = None if ctx.force_question else small_talk_kind(turn.user_text, ctx.lang)
    if not talk and not ctx.force_question:
        talk = (
            "feeling" if is_plan_reflection(turn.user_text) else None
        )  # 感想（ツール無しの生成が空になることがあった）
    ctx.talk = talk
    # 意味のある はい／いいえ の選択と、編集・夕方の提案への同意は残す
    short = short_reply(turn.user_text)
    ctx.choice = bool(
        shown
        and shown.question
        and short in (*YES, *NO, "ok", "okay")
        and (
            shown.question.key in SITUATIONAL_WORDS
            or shown.question.kind == "edit"
            or any(short_reply(o.label) == short for o in shown.question.options)
        )
    )
    ctx.consent = bool(edit_turn_requested(turn))


async def answer_pure_acceptance(ctx: TurnContext) -> AsyncIterator[dict]:
    """プランへの「それで」「OK」に、登録の案内で返す。"""
    turn, shown = ctx.turn, ctx.shown
    if shown and shown.status == "ok" and ctx.accepted_spec is None and pure_acceptance(turn.user_text):
        ask = shown.question
        if ask is not None and ask.kind == "edit" and ask.key == "visit_date" and shown.change_note:
            # 「来月のどの日にしますか？」への「はい」は答えではない。プランを確定したことにせず、同じ問いをもう一度出す
            yield sse_event("token", TokenEvent(text=shown.change_note))
            yield done_event()
            return
        yield sse_event(
            "token",
            TokenEvent(
                text=(
                    "Then this is your plan. You can save it with “Save this plan” in the sheet."
                    if turn.lang == "en"
                    else "では、このプランで。シートの「このプランを登録」で残せます。"
                )
            ),
        )
        yield done_event()


async def read_pending_intake(ctx: TurnContext) -> None:
    """聞き取りカードへの答え（ctx.intake_payload）と、保留していたプラン依頼の再開（ctx.resume）を読む。"""
    turn, settings, talk = ctx.turn, ctx.settings, ctx.talk
    ctx.resume = bool(not ctx.shown and resume_plan_request(turn.user_text, turn.prev_assistant, ctx.lang))
    # 感想・お礼は聞き取りの答えではない。「それで」「OK」「いつでも」などの進める返事だけは先に読む
    ctx.intake_payload = (
        None
        if ctx.force_question or (talk and not (proceed_reply(turn.user_text) or omakase_reply(turn.user_text)))
        else await answer_pending_intake(turn, settings)
    )


async def answer_clarification(ctx: TurnContext) -> AsyncIterator[dict]:
    """聞き取りの途中の説明の返事は、カードを維持して問いを返す（新しいプランは発行しない）。"""
    turn = ctx.turn
    clarified = (
        None
        if ctx.force_question or ctx.intake_payload or turn.intake_question
        else clarification_payload(ctx.shown, turn.user_text, turn.lang)
    )
    if clarified is not None:
        turn.payloads.append(clarified)
        # 聞き取りのカードを維持する。説明だけでは新しいプランを発行しない。
        # 直前の返事で言った問いの文（カードの見出し）は繰り返さない（「はい」で二重に見えるため）
        said = omit_repeated_pending_question(clarified.question.text, clarified, turn.prev_assistant, turn.lang)
        yield sse_event("token", TokenEvent(text=said or clarified.question.text))
        yield done_event()


async def reply_to_small_talk(ctx: TurnContext) -> AsyncIterator[dict]:
    """雑談・相づち・感想に、LLM を1回（重なったら言い換えで1回追加）呼んで返す。"""
    turn, settings, shown, messages = ctx.turn, ctx.settings, ctx.shown, ctx.messages
    talk, lang = ctx.talk, ctx.lang
    if ctx.dry_run:
        return
    delegated = bool(shown and shown.status.startswith("need_") and omakase_reply(turn.user_text))
    if talk and not ctx.intake_payload and not ctx.choice and not ctx.consent and not ctx.resume and not delegated:
        if re.fullmatch(r"[A-Za-z]+(?:\s+[A-Za-z]+){0,2}", turn.user_text.strip()):
            lang = answer_language(turn.prev_assistant) if turn.prev_assistant else turn.lang
            talk = small_talk_kind(turn.user_text, lang) or talk
        recent = assistant_texts(ctx.previous_messages)
        if (
            shown
            and shown.status == "ok"
            and small_talk_kind(turn.user_text, lang)
            and not is_weather_mood(turn.user_text)
        ):
            # プランを見ながらの相づち・お礼・感想は、決まった短い返事にする（LLM の自由文は、無い昼食や変わっていない点を語った）
            yield sse_event("token", TokenEvent(text=plan_ack(recent, lang, talk)))
            yield done_event()
            return
        model = ctx.llm if ctx.llm is not None else llm_factory.build_llm(settings)
        if hasattr(model, "bind"):
            model = model.bind(max_tokens=200)
        system_text = SYSTEM_PROMPT + "\n\n" + current_date_block(turn) + "\n\n" + small_talk_instruction(lang)
        text = ""
        for _attempt in range(2):
            reply = await model.ainvoke([SystemMessage(content=system_text), *to_lc_messages(messages)])
            text = re.sub(r"<think>.*?(?:</think>|$)", "", str(reply.content or ""), flags=re.S).strip()
            text = strip_history_markers(text, lang)
            text = grounded_ack(text, turn.user_text, recent, get_planning_data(settings))
            if text and not repeats_recent(text, recent):
                break
            # 相づちが続くと同じ返事・同じ締めになりやすい。1回だけ言い換えさせ、だめなら重なる文を落とす
            system_text = (
                SYSTEM_PROMPT
                + "\n\n"
                + small_talk_instruction(lang)
                + "\n\n"
                + small_talk_retry_instruction(recent[-1] if recent else "", lang)
            )
        if repeats_recent(text, recent):
            text = drop_recent_sentences(text, recent)
            if not text or any(reply_key(text) == reply_key(old) for old in recent[-3:]):
                text = minimal_ack(recent, lang, talk)
        if settings.answer_check_enabled:
            checked = await answer_repair.repair_turn_answer(
                text,
                turn_sources([], turn.user_text, messages, settings),
                data=get_planning_data(settings),
                rewrite_llm=ctx.rewrite_llm or ctx.llm,
                settings=settings,
                empty_text=NO_GROUNDED_ANSWER_EN if lang == EN else NO_GROUNDED_ANSWER,
            )
            if checked is not None:
                text = checked[0]
        text = grounded_ack(text, turn.user_text, recent, get_planning_data(settings))
        text = dedupe_confirmation(answer_repair.dedupe_repeated_answer(text)).strip() or minimal_ack(
            recent, lang, talk
        )
        yield sse_event("token", TokenEvent(text=text))
        yield done_event()


async def read_pending_values(ctx: TurnContext) -> None:
    """「価値観」の質問への答え、または保留中の聞き取りの答えを読み、プランの payload（ctx.payload）を決める。

    LLM が分類した価値観の答えや、対象を解けた「別のにして」もここで plan_day の検証に通す。
    """
    turn, settings, shown = ctx.turn, ctx.settings, ctx.shown
    force_question = ctx.force_question
    pending_values = bool(
        shown and shown.status == "need_question" and shown.question and shown.question.key == "values"
    )
    if ctx.intake_payload is None and ctx.talk:
        ctx.intake_payload = await answer_pending_intake(turn, settings)
    payload = ctx.intake_payload or (
        await answer_pending_values(turn, settings) if pending_values and not force_question else None
    )
    if (
        not force_question
        and not ctx.dry_run
        and payload is None
        and pending_values
        and pending_values_answer_guard(turn)
    ):
        model = ctx.llm if ctx.llm is not None else llm_factory.build_llm(settings)
        classified = await value_answer.classify_values_answer(model, turn.user_text, turn.lang)
        if classified is not None and classified[0]:
            likes, dislikes = classified
            payload = await apply_pending_values_answer(
                turn, settings, PlanAction(kind="set_condition", key="values", value=",".join(likes)), dislikes
            )
    # 人数の聞き直し（言い直しで決められなかった）への「大人3人です」は、LLM を通さず人数に反映する（約40秒かかっていた）
    if not force_question and payload is None and shown and shown.status == "ok" and turn.lang == "ja":
        size = adults_only_reply(turn.user_text) if tr("answer.party_restated", "ja") in turn.prev_assistant else None
        if (
            size and size != turn.current_state().conditions.party_size.value
        ):  # 同じ人数への答えは、これまでどおり LLM が読む
            payload = await run_plan_day(
                PlanDayArgs(party_size=PartyArg(value=size, evidence=turn.user_text)), turn, settings
            )
    # 対象を解けた「別のにして」は LLM に操作を再解釈させず、同じ plan_day の検証を通す。
    if not force_question and payload is None and shown and shown.status == "ok":
        edits = edit_read.ops_from_text(turn.user_text, turn)
        if edits and (
            all(op.op == "replace" and op.target and op.kind == "other" for op in edits)
            or (
                len(edits) == 1
                and edits[0].op == "more"
                and edits[0].when in ("morning", "afternoon")
                and not edits[0].kind
            )
        ):
            payload = await run_plan_day(PlanDayArgs(), turn, settings)
    ctx.payload = payload


async def answer_with_plan(ctx: TurnContext) -> AsyncIterator[dict]:
    """ここまでの段でプラン（ctx.payload）が決まったときの返事。カード→説明文→done の順。"""
    payload, turn, settings = ctx.payload, ctx.turn, ctx.settings
    if payload is not None:
        yield {"event": "plan", "data": plan_event_data(payload)}
        text = plan_narration.chat_plan_text(payload, turn, settings)
        if text:
            yield sse_event("token", TokenEvent(text=text))
        highlights: list[Any] = []
        try:
            highlights = compute_highlights(text, turn.user_text, lang=turn.lang, plan_mode=True, plan_payload=payload)
        except Exception:
            logger.exception("highlights: computation failed")
        logger.info("highlights: %d", len(highlights))
        yield done_event(highlights=highlights)
