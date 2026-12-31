"""エージェントが本文を流し終えたあとの整形（照合・裏取り・注意書き・言い回しの掃除）と、最後の done。

`finish_turn` が STREAMING_STAGES・FINAL_STAGES の 2 つの表を順に走らせる（順序はこの 2 つの表が唯一の定義）。
本文を流しながら足す段（STREAMING_STAGES）はイベントを返す async generator。最終本文を決める段
（FINAL_STAGES）は `FinalBody`（差し替え本文＋強調の除外位置）を受け取って新しい値とイベントを返し、
最後に answer_replace 1件にして送る。
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, NamedTuple

from app.catalog.activity_store import get_planning_data
from app.schemas.chat import AnswerReplaceEvent, DoneEvent, TokenEvent
from app.usecases.answer_check import repair_absence
from app.usecases.answers.answer_display import (
    clean_english_answer,
    clean_user_wording,
    has_answer_body,
    preserve_answer_body,
)
from app.usecases.answers.facility_questions import asks_back
from app.usecases.answers.highlights import compute_highlights
from app.usecases.chat_turn import answer_repair, caveat_notes, plan_narration, recheck, sources
from app.usecases.chat_turn.agent_run import AgentRun
from app.usecases.chat_turn.context import assistant_texts
from app.usecases.chat_turn.sse_events import (
    EMPTY_ANSWER,
    EMPTY_ANSWER_EN,
    NO_GROUNDED_ANSWER,
    NO_GROUNDED_ANSWER_EN,
    sse_event,
    tool_start_event,
)
from app.usecases.chat_turn.tool_trace import extract_citations, grounding_text, summarize_tool_output
from app.usecases.dialogue.first_question_only import keep_first_question
from app.usecases.dialogue.plan_day_routing import condition_change, default_plan_request, question, with_pending_card
from app.usecases.dialogue.question_writer import plan_event_data
from app.usecases.dialogue.reply_guards import (
    activity_hint_known,
    dedupe_confirmation,
    drop_consecutive_repeats,
    drop_option_bullets,
    drop_pending_prompt,
    drop_plan_claims,
    drop_repeated_confirmation,
    drop_scope_intake,
    strip_history_markers,
)
from app.usecases.i18n import t
from app.usecases.lang import EN
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.origin import stated_origin
from app.usecases.planning.core.plan_view import activities, title
from app.usecases.planning.core.turn_args import PlanDayArgs
from app.usecases.planning.read.request_kind import asks_fact_beyond_plan, has_question_clause_after_request
from app.usecases.planning.run.run_plan_day import run_plan_day
from app.usecases.planning.write.answer_text import shown_activity_hint
from app.usecases.text import follow_on
from app.usecases.tools import SEARCH_TOOL_NAMES

logger = logging.getLogger(__name__)

# プランを変えていないのに「並べ直します」のように変えたと言う文（settle_plan_turn が止める）
CLAIMS_CHANGE = re.compile(
    r"(?:並べ直|入れ替え|入れ直|組み直|移(?:し|動)|替え|換え|変え|外し|入れ|足し|追加|更新|直し)(?:ます|ました|ますね|ておきます|ておきました)"
    r"|\b(?:I(?:'ll| will|'ve| have)?|Let me)\s+(?:re-?order|re-?arrange|move|swap|replace|remove|add|update|change|put)\b",
    re.I,
)


@dataclass(frozen=True)
class Replacement:
    """answer_replace で送る本文と理由。"""

    text: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class FinalBody:
    """最終本文の確定状態。FINAL_STAGES の各段が受け取り、新しい値を返す。

    replacement が None なら、流した本文（run.answer）のまま。exclude_from は強調（highlights）の計算から
    外す先頭位置（段が足した注意書き・補足の手前。None なら全文）。pre_cleanup は clean_final_text が
    置く「言い回しの掃除の前の本文」（rescue_dead_end が使う）。
    """

    replacement: Replacement | None = None
    exclude_from: int | None = None
    pre_cleanup: str | None = None

    def text(self, answer: list[str]) -> str:
        """いまの最終本文（差し替えがあればそれ、なければ流した本文）。"""
        return self.replacement.text if self.replacement is not None else "".join(answer)

    @property
    def reasons(self) -> tuple[str, ...]:
        return self.replacement.reasons if self.replacement is not None else ()

    def replaced_by(self, text: str, reasons: Iterable[str]) -> FinalBody:
        return replace(self, replacement=Replacement(text, tuple(reasons)))

    def excluding_from(self, position: int) -> FinalBody:
        """除外位置がまだ無いときだけ position にする（最初に足した位置が残る）。"""
        return self if self.exclude_from is not None else replace(self, exclude_from=position)


class Staged(NamedTuple):
    """最終本文を決める段の結果: 新しい FinalBody と、その段が返すイベント。"""

    body: FinalBody
    events: list[dict]


FinalStage = Callable[[AgentRun, FinalBody], Awaitable[Staged]]


async def settle_plan_turn(run: AgentRun) -> AsyncIterator[dict]:
    """plan_day・edit_plan が走ったターン：説明文はコードが書く。LLM の本文は事実の段落だけ採る。"""
    if not run.hold.plan_mode:
        return
    ctx = run.ctx
    turn, settings, lang = ctx.turn, ctx.settings, run.inputs.lang
    llm, rewrite_llm = ctx.llm, ctx.rewrite_llm
    runs = [r for r in run.hold.held_order if r in run.hold.held]
    llm_text = "".join(run.hold.held[runs[-1]]) if runs else ""
    payload = turn.latest
    if payload is None:
        # plan_day が失敗した（プランが無い）。LLM の短いお詫びをそのまま流す
        # 行程が表示されていて、直しの記録が無いのに「並べ直します」「入れました」のように変えたと
        # 言う文は流さない（何もしていない）
        if (
            llm_text
            and turn.plan_payload is not None
            and turn.plan_payload.status == "ok"
            and CLAIMS_CHANGE.search(llm_text)
        ):
            llm_text = "The plan remains unchanged." if lang == EN else "プランは変えていません。"
        if llm_text:
            run.answer.append(llm_text)
            yield sse_event("token", TokenEvent(text=llm_text))
        return
    fact = ""
    if (
        payload.status != "need_question"
        and llm_text.strip()
        and (asks_fact_beyond_plan(turn.user_text) or has_question_clause_after_request(turn.user_text))
    ):
        fact = await answer_repair.fact_paragraph(
            llm_text,
            run.tool_texts,
            turn.user_text,
            ctx.messages,
            rewrite_llm if rewrite_llm is not None else llm,
            settings,
            turn.lang,
        )
    elif answer_repair.keeps_fact_before_question(payload, run.tools_used, run.hold.text_before_plan):
        # 検索して答えを書いてから plan_day が日付・時刻を聞き返しただけ。答えを聞き返しの下に残す
        # （根拠の無い定型文になったら付けない）
        fact = await answer_repair.fact_paragraph(
            run.hold.text_before_plan,
            run.tool_texts,
            turn.user_text,
            ctx.messages,
            rewrite_llm if rewrite_llm is not None else llm,
            settings,
            turn.lang,
        )
        if fact == t("answer.fact_not_grounded", turn.lang):
            fact = ""
    elif llm_text.strip():
        logger.info("plan turn: LLM の本文を捨てた（プランの説明はコードが書く）")
    if run.hold.preamble_leaked and run.hold.plan_text_for is payload:
        # 前置きが流れている。説明文（＋事実の段落）だけに差し替える
        full = run.hold.plan_text + ("\n\n" + fact if fact else "")
        yield sse_event("answer_replace", AnswerReplaceEvent(text=full, reasons=["plan_updated"]))
        run.answer = [full]
    elif run.hold.plan_text_for is not payload:
        # 同じターンで plan_day が2回走った（または説明文をまだ流していない）。最新のプランで書き直す
        run.hold.plan_text = run.hold.prepared_plan_text
        full = run.hold.plan_text + ("\n\n" + fact if fact else "")
        if run.hold.plan_text_for is None:
            yield sse_event("token", TokenEvent(text=full))
        else:
            yield sse_event("answer_replace", AnswerReplaceEvent(text=full, reasons=["plan_updated"]))
        run.answer = [full]
    elif fact:
        run.answer.append("\n\n" + fact)
        yield sse_event("token", TokenEvent(text="\n\n" + fact))


async def salvage_empty_answer(run: AgentRun) -> AsyncIterator[dict]:
    """ツール結果があるのに本文が空のとき、ここまでのツール結果だけで書かせる（ツール無し・1回）。"""
    ctx = run.ctx
    if not run.hold.plan_mode and not "".join(run.answer).strip() and any(t.strip() for t in run.tool_texts):
        # ツール結果があるのに本文が空（思考だけ・ツールを呼ぼうとして終わった）。定型文で終えず、
        # ここまでのツール結果だけで書かせる（ツール無し・1回）
        salvaged = await answer_repair.salvage_answer(
            (run.final_state or {}).get("messages") or [],
            run.inputs.hint,
            ctx.llm,
            ctx.settings,
            run.inputs.plan_block,
            run.inputs.lang,
        )
        if salvaged:
            run.answer.append(salvaged)
            yield sse_event("token", TokenEvent(text=salvaged))


async def recheck_absence(run: AgentRun) -> AsyncIterator[dict]:
    """「手元の資料では確認できませんでした」の裏取り（1ターン1回）。"""
    ctx = run.ctx
    turn, settings = ctx.turn, ctx.settings
    absence = (
        recheck.recheck_needed(
            "".join(run.answer), turn.user_text, run.tool_texts, run.final_state, settings, run.inputs.hint
        )
        if not run.hold.plan_mode and "".join(run.answer).strip()
        else []
    )
    if not absence:
        return
    # 「手元の資料では確認できませんでした」の裏取り（1ターン1回）
    t0 = time.monotonic()
    try:
        rc = recheck.run_recheck(
            turn.user_text, absence, run.tool_texts, settings, ctx.store, search_outputs=run.search_outputs
        )
    except asyncio.CancelledError:
        raise
    except Exception:  # 裏取りに失敗しても流した本文のまま
        logger.exception("recheck: 裏取りに失敗した")
        rc = None
    if rc is None:
        return
    elapsed = int((time.monotonic() - t0) * 1000)
    for call, out in zip(rc.calls, rc.outputs):
        yield sse_event("tool_start", tool_start_event(call["id"], call["name"], call["args"]))
        yield sse_event("tool_end", summarize_tool_output(call["name"], call["id"], out, elapsed, run.trace))
        run.tool_texts.append(grounding_text(out))
        if call["name"] == "search_knowledge":
            run.search_outputs.append(out)
    run.notes.extra_calls = len(rc.calls)
    if rc.new_items:
        reply = await recheck.regenerate_with(
            (run.final_state or {}).get("messages") or [],
            rc,
            ctx.llm,
            settings,
            run.inputs.plan_block,
            run.inputs.lang_block,
            absence,
        )
        original = "".join(run.answer)
        # 答え全体は書き直さない。「無い」と述べた文だけを差し替える
        repaired = repair_absence(original, reply, "\n".join(rc.outputs), "\n".join(run.tool_texts)) if reply else None
        if repaired and repaired.strip() != original.strip():
            logger.info(
                "recheck: 「無い」と述べた文を直した（%d字 → %d字・%dms）",
                len(original),
                len(repaired),
                int((time.monotonic() - t0) * 1000),
            )
            run.answer = [repaired]
            run.notes.recheck_reasons = ["absence_recheck"]


async def check_answer(run: AgentRun, body: FinalBody) -> Staged:
    """流し終えた本文を照合する。空なら定型文、違反があれば直した本文を body の差し替えに置く。"""
    ctx = run.ctx
    turn, settings, lang, hint = ctx.turn, ctx.settings, run.inputs.lang, run.inputs.hint
    answer = run.answer
    events: list[dict] = []
    if not "".join(answer).strip():
        logger.warning("LLM の本文が空のままターンが終わったため定型文を返した")
        empty = EMPTY_ANSWER_EN if lang == EN else EMPTY_ANSWER
        answer.append(empty)
        run.notes.fallback = True
        events.append(sse_event("token", TokenEvent(text=empty)))
    elif not run.hold.plan_mode and settings.answer_check_enabled:
        # 流し終えた本文を照合し、違反があれば差し替える
        streamed = "".join(answer)
        turn_sources = sources.turn_sources(run.tool_texts, turn.user_text, ctx.messages, settings)
        turn_sources.name_text = "\n".join(run.search_outputs)
        if turn.plan_payload is not None:
            turn_sources.plan_text = turn.plan_payload.model_dump_json()
        if run.inputs.sun_text:
            turn_sources.tool_texts = [*turn_sources.tool_texts, run.inputs.sun_text]
        no_grounded = NO_GROUNDED_ANSWER_EN if lang == EN else NO_GROUNDED_ANSWER
        try:
            replaced = await answer_repair.repair_turn_answer(
                streamed,
                turn_sources,
                data=get_planning_data(settings),
                rewrite_llm=ctx.rewrite_llm if ctx.rewrite_llm is not None else ctx.llm,
                settings=settings,
                empty_text=no_grounded,
            )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 照合の失敗で会話を止めない
            logger.warning("answer_check(turn): 照合に失敗した")
            run.notes.answer_check_failed = True
            replaced = None
        if replaced is not None and replaced[0] == no_grounded:
            run.notes.fallback = True
        if hint is not None and not hint.from_plan:
            # 場所を聞き返す1文が無ければ足す（流した本文は差し替えず、続けて流す）
            current = replaced[0] if replaced is not None else streamed
            if not asks_back(current):
                body = replace(body, exclude_from=len(current))
                tail = "\n\n" + hint.clarification(lang)
                if replaced is not None:
                    replaced = (current + tail, replaced[1])
                else:
                    answer.append(tail)
                    events.append(sse_event("token", TokenEvent(text=tail)))
        if replaced is None and run.notes.recheck_reasons:
            replaced = (streamed, [])
        if replaced is not None:
            text, reasons = replaced
            body = body.replaced_by(text, sorted(set(run.notes.recheck_reasons) | set(reasons)))
    elif run.notes.recheck_reasons:
        body = body.replaced_by("".join(answer), run.notes.recheck_reasons)
    return Staged(body, events)


async def append_caveats(run: AgentRun, body: FinalBody) -> Staged:
    """問いの場所・行為に合う安全上の注意（規則の文のまま、最大2件）を末尾に足す。"""
    ctx = run.ctx
    turn, settings, lang = ctx.turn, ctx.settings, run.inputs.lang
    if (
        not run.hold.plan_mode
        and not run.notes.fallback
        and settings.caveats_enabled
        and caveat_notes.caveats_apply(turn.user_text, run.tools_used, run.inputs.hint, run.tool_texts, settings)
    ):
        # 問いの場所・行為に合う安全上の注意（規則の文のまま、最大2件）を末尾に足す
        current = body.text(run.answer)
        caveat_history = assistant_texts(ctx.previous_messages)
        block = (
            caveat_notes.caveat_block(turn.user_text, current, turn.now, settings, lang, history=caveat_history)
            if caveat_history
            else caveat_notes.caveat_block(turn.user_text, current, turn.now, settings, lang)
        )
        if block:
            body = body.excluding_from(len(current.rstrip())).replaced_by(
                current.rstrip() + "\n\n" + block, sorted({*body.reasons, "caveat"})
            )
    return Staged(body, [])


async def append_shown_activity_hint(run: AgentRun, body: FinalBody) -> Staged:
    """名指しの追加依頼に限り、すでに行程にあることを伝える。"""
    ctx = run.ctx
    turn, settings, lang = ctx.turn, ctx.settings, run.inputs.lang
    if not run.hold.plan_mode and turn.plan_payload and turn.plan_payload.status == "ok":
        current = body.text(run.answer)
        addition = shown_activity_hint(
            current, turn.user_text, turn.plan_payload, get_planning_data(settings), turn.now, lang
        )
        if addition:
            names = [title(slot, get_planning_data(settings), lang) for slot in activities(turn.plan_payload).values()]
            if activity_hint_known(addition, turn.user_text, assistant_texts(ctx.previous_messages), names):
                addition = ""
        if addition:
            body = body.excluding_from(len(current)).replaced_by(current + "\n\n" + addition, body.reasons)
    return Staged(body, [])


async def append_question_hints(run: AgentRun, body: FinalBody) -> Staged:
    """質問のターンの補足（turn.hints）を末尾に足す。本文が確定していなければ続けて流す。"""
    turn = run.ctx.turn
    events: list[dict] = []
    if turn.question and turn.hints:
        body = body.excluding_from(len(body.text(run.answer)))
        tail = "".join("\n\n" + item for item in turn.hints)
        if body.replacement is not None:
            body = body.replaced_by(body.replacement.text + tail, body.reasons)
        else:
            run.answer.append(tail)
            events.append(sse_event("token", TokenEvent(text=tail)))
    return Staged(body, events)


async def clean_final_text(run: AgentRun, body: FinalBody) -> Staged:
    """最終本文の言い回しを掃除し（英語・口癖・重複・保留の問い）、変わったら差し替えに置く。掃除前の本文は body.pre_cleanup に残す。"""
    ctx = run.ctx
    turn, lang, shown, plan_mode = ctx.turn, run.inputs.lang, ctx.shown, run.hold.plan_mode
    # 上の照合・直しは元の日本語の名前を見る必要がある。この最後の置き換えは
    # router が保存する本文とプランの説明文にも及ぶ
    current = body.text(run.answer)
    cleaned = dedupe_confirmation(
        answer_repair.dedupe_repeated_answer(
            strip_history_markers(clean_user_wording(clean_english_answer(current)), lang)
        )
    )
    cleaned = preserve_answer_body(current, cleaned)
    if shown and shown.status.startswith("need_") and not plan_mode:
        cleaned = preserve_answer_body(
            cleaned, drop_option_bullets(cleaned, shown)
        )  # ボタンの選択肢を本文でも箇条書きにして二重に出さない
        if question(turn.user_text) and not condition_change(turn.user_text):
            cleaned = drop_pending_prompt(cleaned, shown, lang)
    if (
        not plan_mode
        and not (turn.latest and turn.latest.status == "ok")
        and not (shown and shown.status == "ok")
        and not (turn.plan_payload and turn.plan_payload.status == "ok")
    ):
        cleaned = drop_plan_claims(cleaned, lang)  # プランが 1 つも出ていないのに「組みました」「確定します」と言わない
    if not turn.plan_payload and "scope_note" in run.tools_used:
        cleaned = drop_scope_intake(cleaned, lang)
    cleaned = preserve_answer_body(cleaned, drop_repeated_confirmation(cleaned, assistant_texts(ctx.previous_messages)))
    cleaned = keep_first_question(cleaned, lang) if not plan_mode else cleaned
    if not plan_mode and not set(run.tools_used) & SEARCH_TOOL_NAMES:
        # 直前の返事と同じ文（モデルが真似た口癖・同じ添え書き）を落とす。全部落ちるなら元のまま。
        # 検索して答えたターンは落とさない（聞き直しで、前と同じ事実の文まで落ちて「確認できません」だけが残った）
        cleaned = preserve_answer_body(cleaned, drop_consecutive_repeats(cleaned, turn.prev_assistant) or cleaned)
    if not plan_mode and not ctx.talk and current.strip() and not has_answer_body(cleaned):
        cleaned = (
            current
            if has_answer_body(current)
            else (
                "I could not confirm this in the available materials."
                if lang == EN
                else "手元の資料では確認できませんでした。"
            )
        )
    body = replace(body, pre_cleanup=current)
    if cleaned != current:
        if body.exclude_from is not None:
            body = replace(body, exclude_from=min(body.exclude_from, len(cleaned)))
        body = body.replaced_by(cleaned, list(dict.fromkeys([*body.reasons, "language_cleanup"])))
    return Staged(body, [])


async def rescue_dead_end(run: AgentRun, body: FinalBody) -> Staged:
    """最終本文（掃除前）で行き止まり（聞き取りを約束しただけ等）なら、plan_day を呼んで聞き取りカードを出す。

    検索・雑談・安全応答と予算枯渇は除く。
    """
    ctx = run.ctx
    turn, settings, shown = ctx.turn, ctx.settings, ctx.shown
    current = body.pre_cleanup or ""
    state = run.final_state or {}
    events: list[dict] = []
    origin_without_plan = bool(
        stated_origin(turn.user_text, get_planning_data(settings), turn.lang)
        and default_plan_request(turn.user_text, turn.lang, (turn.now or datetime.now(JST)).date())
    )
    if (
        not shown
        and not turn.latest
        and "plan_day" not in run.tools_used
        and not ctx.talk
        and not run.notes.extra_calls
        and not any(name in SEARCH_TOOL_NAMES for name in run.tools_used)
        and not state.get("forced")
        and int(state.get("tool_call_count", run.tool_calls_seen)) < settings.loop_max_tool_calls
        and int(state.get("context_chars_used", 0)) < settings.turn_budget_chars
        and (answer_repair.empty_intake_promise(current) or origin_without_plan)
    ):
        payload = await run_plan_day(PlanDayArgs(), turn, settings)
        if (payload.status.startswith("need_") and payload.question) or origin_without_plan:
            events.append({"event": "plan", "data": plan_event_data(payload)})
            body = replace(
                body.replaced_by(plan_narration.chat_plan_text(payload, turn, settings), ["plan_updated"]),
                exclude_from=None,
            )
            run.hold.plan_mode = True
            run.notes.extra_calls += 1
    return Staged(body, events)


async def append_pending_prompt(run: AgentRun, body: FinalBody) -> Staged:
    """質問待ちのカードがあるときは、本文の後ろにその問いを続ける。"""
    ctx = run.ctx
    turn, shown = ctx.turn, ctx.shown
    if turn.intake_question and shown:
        pending = with_pending_card(shown)
        if pending.question:
            body = body.replaced_by(
                body.text(run.answer).rstrip() + "\n" + follow_on(turn.lang, pending.question.text), body.reasons
            )
    return Staged(body, [])


async def emit_final_events(run: AgentRun, body: FinalBody) -> AsyncIterator[dict]:
    """差し替えがあれば answer_replace を送り、強調（highlights）を計算して done を返す。"""
    ctx = run.ctx
    turn = ctx.turn
    if body.replacement is not None:
        run.answer = [body.replacement.text]
        # 理由は照合側の文字列（schema の Literal に無い値があれば、ここで検証に落ちる）
        yield sse_event(
            "answer_replace",
            AnswerReplaceEvent.model_validate(
                {"text": body.replacement.text, "reasons": list(body.replacement.reasons)}
            ),
        )

    highlights: list[Any] = []
    try:
        if not run.notes.fallback:
            highlights = compute_highlights(
                "".join(run.answer),
                turn.user_text,
                lang=run.inputs.lang,
                tool_texts=run.tool_texts,
                exclude_from=body.exclude_from,
                plan_mode=run.hold.plan_mode,
                plan_payload=turn.latest if run.hold.plan_mode else None,
            )
    except Exception:  # 表示用の付加情報で返事を止めない
        logger.exception("highlights: computation failed")
    logger.info("highlights: %d", len(highlights))
    state = run.final_state or {}
    yield sse_event(
        "done",
        DoneEvent(
            highlights=highlights,
            answer_check_failed=run.notes.answer_check_failed,
            finish_reason="budget" if state.get("forced") else "stop",
            citations=extract_citations("".join(run.answer), run.trace),
            tool_calls=int(state.get("tool_call_count", run.tool_calls_seen)) + run.notes.extra_calls,
            context_chars_used=int(state.get("context_chars_used", 0)),
        ),
    )


# 整形の順序（上から順に走る。この表が順序の唯一の定義）
# 流しながら本文を足す段: イベントを順に返し、最終本文（FinalBody）には触らない
STREAMING_STAGES: tuple[Callable[[AgentRun], AsyncIterator[dict]], ...] = (
    settle_plan_turn,
    salvage_empty_answer,
    recheck_absence,
)
# 最終本文を決める段: FinalBody を受け取って新しい FinalBody とイベントを返す。
# check_answer が差し替えと除外位置を作り、以後の段が足す・掃除する。rescue_dead_end は掃除前の本文を使う
FINAL_STAGES: tuple[FinalStage, ...] = (
    check_answer,
    append_caveats,
    append_shown_activity_hint,
    append_question_hints,
    clean_final_text,
    rescue_dead_end,
    append_pending_prompt,
)


async def finish_turn(run: AgentRun) -> AsyncIterator[dict]:
    """流し終えたあとの段を、STREAMING_STAGES・FINAL_STAGES の順に走らせ、差し替えと done を返す。"""
    for streaming in STREAMING_STAGES:
        async for ev in streaming(run):
            yield ev
    body = FinalBody()
    for final_stage in FINAL_STAGES:
        body, events = await final_stage(run, body)
        for ev in events:
            yield ev
    async for ev in emit_final_events(run, body):
        yield ev
