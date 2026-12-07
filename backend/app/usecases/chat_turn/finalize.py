"""エージェントが本文を流し終えたあとの整形（照合・裏取り・注意書き・言い回しの掃除）と、最後の done。

`finish_turn` が下の段を決まった順に走らせる。段は「イベントを返す async generator」か
「AgentRun を直す普通の関数」のどちらか。本文の差し替えは run.final（本文, 理由）に溜め、
最後に answer_replace 1件にして送る。
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator
from typing import Any, cast

from app.catalog.activity_store import get_planning_data
from app.schemas.chat import AnswerReplaceEvent, AnswerReplaceReason, DoneEvent, TokenEvent
from app.usecases import plan_day as plan_day_module
from app.usecases.answer_check import repair_absence
from app.usecases.answer_display import (
    clean_english_answer,
    clean_user_wording,
    has_answer_body,
    preserve_answer_body,
)
from app.usecases.chat_turn import answer_repair, caveat_notes, plan_narration, recheck, sources
from app.usecases.chat_turn.agent_run import AgentRun
from app.usecases.chat_turn.context import assistant_texts
from app.usecases.chat_turn.events import (
    EMPTY_ANSWER,
    EMPTY_ANSWER_EN,
    NO_GROUNDED_ANSWER,
    NO_GROUNDED_ANSWER_EN,
    sse_event,
    tool_start_event,
)
from app.usecases.chat_turn.tool_trace import extract_citations, grounding_text, summarize_tool_output
from app.usecases.conversation_memory import (
    activity_hint_known,
    dedupe_confirmation,
    drop_consecutive_repeats,
    drop_pending_prompt,
    drop_repeated_confirmation,
    drop_scope_intake,
    strip_history_markers,
)
from app.usecases.highlights import compute_highlights
from app.usecases.i18n import t
from app.usecases.lang import EN
from app.usecases.one_question import keep_first_question
from app.usecases.pending_reply import condition_change, default_plan_request, question, with_pending_card
from app.usecases.placeless import asks_back
from app.usecases.plan_day import asks_fact_beyond_plan, has_question_clause_after_request
from app.usecases.planning.edits import activities, title
from app.usecases.planning.origin import stated_origin
from app.usecases.question_writer import plan_event_data
from app.usecases.tools import SEARCH_TOOL_NAMES

logger = logging.getLogger(__name__)

# プランを変えていないのに「並べ直します」のように変えたと言う文（settle_plan_turn が止める）
CLAIMS_CHANGE = re.compile(
    r'(?:並べ直|入れ替え|入れ直|組み直|移(?:し|動)|替え|換え|変え|外し|入れ|足し|追加|更新|直し)(?:ます|ました|ますね|ておきます|ておきました)'
    r"|\b(?:I(?:'ll| will|'ve| have)?|Let me)\s+(?:re-?order|re-?arrange|move|swap|replace|remove|add|update|change|put)\b", re.I)


async def settle_plan_turn(run: AgentRun) -> AsyncIterator[dict]:
    """plan_day・edit_plan が走ったターン：説明文はコードが書く。LLM の本文は事実の段落だけ採る。"""
    if not run.plan_mode:
        return
    ctx = run.ctx
    turn, settings, lang = ctx.turn, ctx.settings, run.lang
    llm, rewrite_llm = ctx.llm, ctx.rewrite_llm
    runs = [r for r in run.held_order if r in run.held]
    llm_text = "".join(run.held[runs[-1]]) if runs else ""
    payload = turn.latest
    if payload is None:
        # plan_day が失敗した（プランが無い）。LLM の短いお詫びをそのまま流す
        # 計画71 第5周：行程が表示されていて、直しの記録が無いのに「並べ直します」「入れました」のように変えたと
        # 言う文は流さない（何もしていない）
        if (llm_text and turn.plan_payload is not None and turn.plan_payload.status == 'ok'
                and CLAIMS_CHANGE.search(llm_text)):
            llm_text = 'The plan remains unchanged.' if lang == EN else 'プランは変えていません。'
        if llm_text:
            run.answer.append(llm_text)
            yield sse_event("token", TokenEvent(text=llm_text))
        return
    fact = ""
    if payload.status != "need_question" and llm_text.strip() and (asks_fact_beyond_plan(turn.user_text)
                             or has_question_clause_after_request(turn.user_text)):
        fact = await answer_repair.fact_paragraph(llm_text, run.tool_texts, turn.user_text, ctx.messages,
                                                  rewrite_llm if rewrite_llm is not None else llm, settings, turn.lang)
    elif answer_repair.keeps_fact_before_question(payload, run.tools_used, run.text_before_plan):
        # 検索して答えを書いてから plan_day が日付・時刻を聞き返しただけ。答えを聞き返しの下に残す
        # （根拠の無い定型文になったら付けない。設計書 2026-10-18 §4.2・S044）
        fact = await answer_repair.fact_paragraph(run.text_before_plan, run.tool_texts, turn.user_text, ctx.messages,
                                                  rewrite_llm if rewrite_llm is not None else llm, settings, turn.lang)
        if fact == t("answer.fact_not_grounded", turn.lang):
            fact = ""
    elif llm_text.strip():
        logger.info("plan turn: LLM の本文を捨てた（プランの説明はコードが書く）")
    if run.preamble_leaked and run.plan_text_for is payload:
        # 前置きが流れている。説明文（＋事実の段落）だけに差し替える
        full = run.plan_text + ("\n\n" + fact if fact else "")
        yield sse_event("answer_replace", AnswerReplaceEvent(text=full, reasons=["plan_updated"]))
        run.answer = [full]
    elif run.plan_text_for is not payload:
        # 同じターンで plan_day が2回走った（または説明文をまだ流していない）。最新のプランで書き直す
        run.plan_text = run.prepared_plan_text
        full = run.plan_text + ("\n\n" + fact if fact else "")
        if run.plan_text_for is None:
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
    if not run.plan_mode and not "".join(run.answer).strip() and any(t.strip() for t in run.tool_texts):
        # ツール結果があるのに本文が空（思考だけ・ツールを呼ぼうとして終わった）。定型文で終えず、
        # ここまでのツール結果だけで書かせる（ツール無し・1回）
        salvaged = await answer_repair.salvage_answer((run.final_state or {}).get("messages") or [], run.hint,
                                                      ctx.llm, ctx.settings, run.plan_block, run.lang)
        if salvaged:
            run.answer.append(salvaged)
            yield sse_event("token", TokenEvent(text=salvaged))


async def recheck_absence(run: AgentRun) -> AsyncIterator[dict]:
    """「手元の資料では確認できませんでした」の裏取り（1ターン1回。fact_audit S005・E02）。"""
    ctx = run.ctx
    turn, settings = ctx.turn, ctx.settings
    absence = (recheck.recheck_needed("".join(run.answer), turn.user_text, run.tool_texts, run.final_state, settings, run.hint)
               if not run.plan_mode and "".join(run.answer).strip() else [])
    if not absence:
        return
    # 「手元の資料では確認できませんでした」の裏取り（1ターン1回。fact_audit S005・E02）
    t0 = time.monotonic()
    try:
        rc = recheck.run_recheck(turn.user_text, absence, run.tool_texts, settings, ctx.store, search_outputs=run.search_outputs)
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
    run.extra_calls = len(rc.calls)
    if rc.new_items:
        reply = await recheck.regenerate_with((run.final_state or {}).get("messages") or [], rc,
                                              ctx.llm, settings, run.plan_block, run.lang_block, absence)
        original = "".join(run.answer)
        # 答え全体は書き直さない。「無い」と述べた文だけを差し替える（fact_audit_r2 §4）
        repaired = repair_absence(original, reply, "\n".join(rc.outputs), "\n".join(run.tool_texts)) \
            if reply else None
        if repaired and repaired.strip() != original.strip():
            logger.info("recheck: 「無い」と述べた文を直した（%d字 → %d字・%dms）", len(original),
                        len(repaired), int((time.monotonic() - t0) * 1000))
            run.answer = [repaired]
            run.recheck_reasons = ["absence_recheck"]


async def check_answer(run: AgentRun) -> AsyncIterator[dict]:
    """流し終えた本文を照合する（21編 §17）。空なら定型文、違反があれば直した本文を run.final に置く。"""
    ctx = run.ctx
    turn, settings, lang, hint = ctx.turn, ctx.settings, run.lang, run.hint
    answer = run.answer
    if not "".join(answer).strip():
        logger.warning("LLM の本文が空のままターンが終わったため定型文を返した")
        empty = EMPTY_ANSWER_EN if lang == EN else EMPTY_ANSWER
        answer.append(empty)
        run.fallback = True
        yield sse_event("token", TokenEvent(text=empty))
    elif not run.plan_mode and settings.answer_check_enabled:
        # 21編 §17: 流し終えた本文を照合し、違反があれば差し替える
        streamed = "".join(answer)
        turn_sources = sources.turn_sources(run.tool_texts, turn.user_text, ctx.messages, settings)
        turn_sources.name_text = "\n".join(run.search_outputs)
        if run.sun_text:
            turn_sources.tool_texts = [*turn_sources.tool_texts, run.sun_text]
        no_grounded = NO_GROUNDED_ANSWER_EN if lang == EN else NO_GROUNDED_ANSWER
        try:
            replaced = await answer_repair.repair_turn_answer(
                streamed, turn_sources, data=get_planning_data(settings),
                rewrite_llm=ctx.rewrite_llm if ctx.rewrite_llm is not None else ctx.llm, settings=settings,
                empty_text=no_grounded)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 照合の失敗で会話を止めない
            logger.warning("answer_check(turn): 照合に失敗した")
            run.answer_check_failed = True
            replaced = None
        if replaced is not None and replaced[0] == no_grounded:
            run.fallback = True
        if hint is not None and not hint.from_plan:
            # 場所を聞き返す1文が無ければ足す（流した本文は差し替えず、続けて流す）
            current = replaced[0] if replaced is not None else streamed
            if not asks_back(current):
                run.exclude_from = len(current)
                tail = "\n\n" + hint.clarification(lang)
                if replaced is not None:
                    replaced = (current + tail, replaced[1])
                else:
                    answer.append(tail)
                    yield sse_event("token", TokenEvent(text=tail))
        if replaced is None and run.recheck_reasons:
            replaced = (streamed, [])
        if replaced is not None:
            text, reasons = replaced
            run.final = (text, sorted(set(run.recheck_reasons) | set(reasons)))
    elif run.recheck_reasons:
        run.final = ("".join(answer), list(run.recheck_reasons))


def append_caveats(run: AgentRun) -> None:
    """fact_audit 3章: 問いの場所・行為に合う安全上の注意（規則の文のまま、最大2件）を末尾に足す。"""
    ctx = run.ctx
    turn, settings, lang = ctx.turn, ctx.settings, run.lang
    if not run.plan_mode and not run.fallback and settings.caveats_enabled and caveat_notes.caveats_apply(
            turn.user_text, run.tools_used, run.hint, run.tool_texts, settings):
        # fact_audit 3章: 問いの場所・行為に合う安全上の注意（規則の文のまま、最大2件）を末尾に足す
        current = run.final[0] if run.final is not None else "".join(run.answer)
        caveat_history = assistant_texts(ctx.previous_messages)
        block = (caveat_notes.caveat_block(turn.user_text, current, turn.now, settings, lang, history=caveat_history)
                 if caveat_history else caveat_notes.caveat_block(turn.user_text, current, turn.now, settings, lang))
        if block:
            if run.exclude_from is None:
                run.exclude_from = len(current.rstrip())
            run.final = (current.rstrip() + "\n\n" + block,
                         sorted(set(run.final[1] if run.final is not None else []) | {"caveat"}))


def append_shown_activity_hint(run: AgentRun) -> None:
    """計画71-C：名指しの追加依頼に限り、すでに行程にあることを伝える。"""
    ctx = run.ctx
    turn, settings, lang = ctx.turn, ctx.settings, run.lang
    if not run.plan_mode and turn.plan_payload and turn.plan_payload.status == 'ok':
        current = run.final[0] if run.final is not None else ''.join(run.answer)
        addition = plan_day_module.shown_activity_hint(current, turn.user_text, turn.plan_payload,
                                                     get_planning_data(settings), turn.now, lang)
        if addition:
            names = [title(slot, get_planning_data(settings), lang) for slot in activities(turn.plan_payload).values()]
            if activity_hint_known(addition, turn.user_text, assistant_texts(ctx.previous_messages), names):
                addition = ''
        if addition:
            if run.exclude_from is None:
                run.exclude_from = len(current)
            run.final = (current + '\n\n' + addition, run.final[1] if run.final else [])


async def append_question_hints(run: AgentRun) -> AsyncIterator[dict]:
    """質問のターンの補足（turn.hints）を末尾に足す。本文が確定していなければ続けて流す。"""
    turn = run.ctx.turn
    if turn.question and turn.hints:
        if run.exclude_from is None:
            run.exclude_from = len(run.final[0] if run.final is not None else "".join(run.answer))
        tail = "".join("\n\n" + item for item in turn.hints)
        if run.final is not None:
            run.final = (run.final[0] + tail, run.final[1])
        else:
            run.answer.append(tail)
            yield sse_event("token", TokenEvent(text=tail))


def clean_final_text(run: AgentRun) -> str:
    """最終本文の言い回しを掃除し（英語・口癖・重複・保留の問い）、変わったら run.final に置く。掃除前の本文を返す。"""
    ctx = run.ctx
    turn, lang, shown, plan_mode = ctx.turn, run.lang, ctx.shown, run.plan_mode
    # Grounding/repairs above must see the original Japanese names. This final
    # replacement also reaches the router's saved message and plan narration.
    current = run.final[0] if run.final is not None else "".join(run.answer)
    cleaned = dedupe_confirmation(answer_repair.dedupe_repeated_answer(strip_history_markers(clean_user_wording(clean_english_answer(current)), lang)))
    cleaned = preserve_answer_body(current, cleaned)
    if shown and shown.status.startswith('need_') and not plan_mode:
        if question(turn.user_text) and not condition_change(turn.user_text):
            cleaned = drop_pending_prompt(cleaned, shown, lang)
    if not turn.plan_payload and 'scope_note' in run.tools_used:
        cleaned = drop_scope_intake(cleaned, lang)
    cleaned = preserve_answer_body(cleaned, drop_repeated_confirmation(cleaned, assistant_texts(ctx.previous_messages)))
    cleaned = keep_first_question(cleaned, lang) if not plan_mode else cleaned
    if not plan_mode:
        # 計画54：直前の返事と同じ文（モデルが真似た口癖・同じ添え書き）を落とす。全部落ちるなら元のまま
        cleaned = preserve_answer_body(cleaned, drop_consecutive_repeats(cleaned, turn.prev_assistant) or cleaned)
    if not plan_mode and not ctx.talk and current.strip() and not has_answer_body(cleaned):
        cleaned = current if has_answer_body(current) else ("I could not confirm this in the available materials." if lang == EN else "手元の資料では確認できませんでした。")
    if run.exclude_from is not None and cleaned != current:
        run.exclude_from = min(run.exclude_from, len(cleaned))
    if cleaned != current:
        run.final = (cleaned, list(dict.fromkeys(
            (run.final[1] if run.final is not None else []) + ["language_cleanup"])))
    return current


async def rescue_dead_end(run: AgentRun, current: str) -> AsyncIterator[dict]:
    """計画60追補：最終本文で行き止まり（聞き取りを約束しただけ等）なら、plan_day を呼んで聞き取りカードを出す。

    検索・雑談・安全応答と予算枯渇は除く。
    """
    ctx = run.ctx
    turn, settings, shown = ctx.turn, ctx.settings, ctx.shown
    state = run.final_state or {}
    origin_without_plan = bool(stated_origin(turn.user_text, get_planning_data(settings), turn.lang)
        and default_plan_request(turn.user_text, turn.lang, (turn.now or plan_day_module.datetime.now(plan_day_module.JST)).date()))
    if (not shown and not turn.latest and 'plan_day' not in run.tools_used and not ctx.talk
            and not run.extra_calls and not any(name in SEARCH_TOOL_NAMES for name in run.tools_used)
            and not state.get('forced')
            and int(state.get('tool_call_count', run.tool_calls_seen)) < settings.loop_max_tool_calls
            and int(state.get('context_chars_used', 0)) < settings.turn_budget_chars
            and (answer_repair.empty_intake_promise(current) or origin_without_plan)):
        payload = await plan_day_module.run_plan_day(plan_day_module.PlanDayArgs(), turn, settings)
        if (payload.status.startswith('need_') and payload.question) or origin_without_plan:
            yield {"event": "plan", "data": plan_event_data(payload)}
            run.final = (plan_narration.chat_plan_text(payload, turn, settings), ['plan_updated'])
            run.plan_mode = True
            run.extra_calls += 1
            run.exclude_from = None


def append_pending_prompt(run: AgentRun) -> None:
    """質問待ちのカードがあるときは、本文の後ろにその問いを続ける。"""
    ctx = run.ctx
    turn, shown = ctx.turn, ctx.shown
    if turn.intake_question and shown:
        pending = with_pending_card(shown)
        if pending.question:
            prompt = pending.question.text
            prefix = 'Next, ' if turn.lang == 'en' else '続けて、'
            body = run.final[0] if run.final is not None else "".join(run.answer)
            run.final = (body.rstrip() + '\n' + prefix + prompt,
                         run.final[1] if run.final is not None else [])


async def emit_final_events(run: AgentRun) -> AsyncIterator[dict]:
    """差し替えがあれば answer_replace を送り、強調（highlights）を計算して done を返す。"""
    ctx = run.ctx
    turn = ctx.turn
    if run.final is not None:
        run.answer = [run.final[0]]
        yield sse_event("answer_replace", AnswerReplaceEvent(text=run.final[0], reasons=cast(list[AnswerReplaceReason], run.final[1])))

    highlights: list[Any] = []
    try:
        if not run.fallback:
            highlights = compute_highlights("".join(run.answer), turn.user_text, lang=run.lang,
                tool_texts=run.tool_texts, exclude_from=run.exclude_from,
                plan_mode=run.plan_mode, plan_payload=turn.latest if run.plan_mode else None)
    except Exception:  # Display metadata must never interrupt a reply.
        logger.exception("highlights: computation failed")
    logger.info("highlights: %d", len(highlights))
    state = run.final_state or {}
    yield sse_event(
        "done",
        DoneEvent(
            highlights=highlights,
            answer_check_failed=run.answer_check_failed,
            finish_reason="budget" if state.get("forced") else "stop",
            citations=extract_citations("".join(run.answer), run.trace),
            tool_calls=int(state.get("tool_call_count", run.tool_calls_seen)) + run.extra_calls,
            context_chars_used=int(state.get("context_chars_used", 0)),
        ),
    )


async def finish_turn(run: AgentRun) -> AsyncIterator[dict]:
    """流し終えたあとの段を、決まった順に走らせる。"""
    async for ev in settle_plan_turn(run):
        yield ev
    async for ev in salvage_empty_answer(run):
        yield ev
    async for ev in recheck_absence(run):
        yield ev
    async for ev in check_answer(run):
        yield ev
    append_caveats(run)
    append_shown_activity_hint(run)
    async for ev in append_question_hints(run):
        yield ev
    current = clean_final_text(run)
    async for ev in rescue_dead_end(run, current):
        yield ev
    append_pending_prompt(run)
    async for ev in emit_final_events(run):
        yield ev
