"""1 ターンの入口 `stream_chat_turn`（SSE イベントを順に返す async generator）。

流れ: 文脈を作る（prepare_context）→ コードだけで返せる経路（ROUTE の表。イベントを返した段でターンが
終わる）→ LLM のエージェントを走らせる（agent_run）→ 流し終えた本文の整形（finalize）。
コードだけの経路の順序は `ROUTE` の 1 か所に書く。
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any

from app.core.settings import Settings, get_settings
from app.schemas.chat import TokenEvent
from app.schemas.plan import PlanPayload, PlanState
from app.usecases.chat_turn import (
    dialogue_replies,
    edit_confirm_stages,
    intent_stage,
    plan_reference,
    rule_answers,
    unread_note,
)
from app.usecases.chat_turn.agent_run import start_agent_run, stream_agent_events
from app.usecases.chat_turn.context import TurnContext, history_char_count, last_user_text
from app.usecases.chat_turn.finalize import finish_turn
from app.usecases.chat_turn.sse_events import sse_event
from app.usecases.lang import EN, JA, answer_language
from app.usecases.planning.core.turn_args import PlanTurn

logger = logging.getLogger(__name__)

Stage = Callable[[TurnContext], AsyncIterator[dict]]


@dataclass(frozen=True)
class Prepare:
    """下ごしらえ。ctx に値を書くだけで、イベントは返さない（`read_*`・`settle_*`・`strip_*`）。"""

    fn: Callable[[TurnContext], Awaitable[None] | None]


@dataclass(frozen=True)
class Notice:
    """イベントを流すが、ターンは終わらない判定（意図の食い違いの通知）。"""

    stage: Stage


@dataclass(frozen=True)
class Reply:
    """答える段の組。順に試し、最初にイベントを返した段でターンが終わる（ctx.answered）。"""

    stages: tuple[Stage, ...]


Step = Prepare | Notice | Reply

# コードだけで返せる経路の順序（上から順に走る。Reply が答えたらそこで終わる）
ROUTE: tuple[Step, ...] = (
    # プランを変えない確認と、お昼の場所の指定（LLM の意図判定・自由文より前に、決まった文で返す）
    Reply(
        (
            edit_confirm_stages.accept_date,
            edit_confirm_stages.decline_pending,
            edit_confirm_stages.undo_last,
            edit_confirm_stages.answer_revert,
            edit_confirm_stages.refuse_removal_without_plan,
            edit_confirm_stages.confirm_removal,
            edit_confirm_stages.leave_as_is,
            edit_confirm_stages.refuse_lunch_time,
            edit_confirm_stages.decline_overnight,
            edit_confirm_stages.apply_lunch_place,
            edit_confirm_stages.ask_what_to_change,
        )
    ),
    Prepare(
        rule_answers.strip_leading_reaction
    ),  # 「楽しそう、お昼は軽くして」の相づちを外して、頼みを読む（意図の判定より前）
    Notice(intent_stage.judge_intent),
    Reply((rule_answers.adopt_preferences,)),
    Prepare(intent_stage.settle_question_mode),
    # 履歴を読む前の段（好みの採用のあと、質問か否かが決まってから走る）
    Reply(
        (
            plan_reference.resolve_plan_kind,
            rule_answers.answer_from_shown_plan,
            rule_answers.apply_area_request,
            rule_answers.answer_area_help,
            rule_answers.answer_about_agent,
            rule_answers.rebuild_for_rain,
            rule_answers.apply_light_meal,
            rule_answers.answer_direct_question,
        )
    ),
    Prepare(rule_answers.strip_leading_filler),
    # 先頭の相づちを外したあとの段
    Reply(
        (
            rule_answers.answer_from_catalog,
            rule_answers.recall_previous_plan,
            rule_answers.reuse_previous_plan,
            rule_answers.answer_travel_time,
            rule_answers.explain_shown_plan,
        )
    ),
    # 履歴を読んだあとの段（ctx.shown・ctx.lang・ctx.previous_messages はここから有効）
    Prepare(dialogue_replies.read_history),
    Reply((dialogue_replies.reply_with_followup_plan, dialogue_replies.accept_offered_edit)),
    Prepare(dialogue_replies.read_reply_shape),
    Reply((dialogue_replies.answer_pure_acceptance,)),
    Prepare(dialogue_replies.read_pending_intake),
    Reply((dialogue_replies.answer_clarification, dialogue_replies.reply_to_small_talk)),
    Prepare(dialogue_replies.read_pending_values),
    Reply((dialogue_replies.answer_with_plan,)),
)


async def run_stages(ctx: TurnContext, stages: Iterable[Stage]) -> AsyncIterator[dict]:
    """段を順に走らせ、最初にイベントを返した段でやめる（ctx.answered を立てる）。"""
    for stage in stages:
        async for event in stage(ctx):
            ctx.answered = True
            yield event
        if ctx.answered:
            return


def prepare_context(
    messages: Iterable[Any],
    *,
    llm: Any,
    settings: Settings | None,
    store: Any,
    graph: Any,
    plan_state: PlanState | None,
    plan_turn: PlanTurn | None,
    rewrite_llm: Any,
    plan_payload: PlanPayload | None,
) -> TurnContext:
    """履歴の長さに合わせて予算を絞り、PlanTurn に表示中のプランと発話を載せて TurnContext にする。"""
    settings = settings or get_settings()
    messages = list(messages)
    # 履歴の分だけ初期予算を減らす。設定値を超えず検索用に最低2,000字を残す。
    base = settings.turn_budget_chars
    settings = settings.model_copy(
        update={
            "context_char_budget": min(base, max(2_000, base - history_char_count(messages))),
        }
    )

    turn = plan_turn or PlanTurn(intake_agent_questions=settings.intake_agent_questions)
    if plan_state is not None:
        turn.plan_state = plan_state
    if plan_payload is not None:
        turn.plan_payload = plan_payload
    if turn.plan_payload is not None and turn.plan_payload.question and turn.plan_payload.question.key == "values":
        turn.user_text = turn.user_text or last_user_text(messages)
    # prepare_turn がすでに利用者の吹き出しを保存したので、次の問いは通常の plan/answer イベントとして出し、
    # router がその吹き出しの後ろに保存できるようにする
    turn.user_text = turn.user_text or last_user_text(messages)
    return TurnContext(
        messages=messages, settings=settings, turn=turn, llm=llm, rewrite_llm=rewrite_llm, store=store, graph=graph
    )


async def route_turn(ctx: TurnContext) -> AsyncIterator[dict]:
    """ROUTE を上から走らせる。どれかが答えたら ctx.answered が立ち、そこで終わる。"""
    for step in ROUTE:
        if isinstance(step, Prepare):
            pending = step.fn(ctx)
            if pending is not None:
                await pending
        elif isinstance(step, Notice):
            async for event in step.stage(ctx):
                yield event
        else:
            async for event in run_stages(ctx, step.stages):
                yield event
            if ctx.answered:
                return


async def stream_chat_turn(
    messages: Iterable[Any],
    *,
    llm=None,
    settings: Settings | None = None,
    store: Any | None = None,
    graph=None,
    plan_state: PlanState | None = None,
    plan_turn: PlanTurn | None = None,
    rewrite_llm=None,
    plan_payload: PlanPayload | None = None,
) -> AsyncIterator[dict]:
    """1ターンを実行し、SSE イベントを `{"event", "data"}` で順に返す。

    クライアント切断時は呼び出し側でこのジェネレータを閉じる（asyncio のキャンセルが
    LangGraph と vLLM への生成要求に伝播する）。
    `plan_turn` はテスト用（現在時刻・気象を固定する）。普段は plan_state から作る。
    `rewrite_llm` は照合に落ちた本文の書き直しに使う（既定: `llm` を渡されていればそれ、
    無ければ温度0・短い出力枠の ChatOpenAI）。
    `plan_payload` は表示中のプラン（会話の最新 snapshot の payload。無ければ None）。「現在のプラン」の
    要約・場所の書かれていない問いの場所・変化の1行はこれから作り、天気や時刻で組み直さない
    （参加者が見たものと一致させる）。None なら要約は足さない（plan_state が嗜好だけで入っていても）。
    """
    ctx = prepare_context(
        messages,
        llm=llm,
        settings=settings,
        store=store,
        graph=graph,
        plan_state=plan_state,
        plan_turn=plan_turn,
        rewrite_llm=rewrite_llm,
        plan_payload=plan_payload,
    )
    pre = unread_note.snapshot(ctx.turn)  # 読み残しの検出の基準（ターンの始めの表示中のプランと発話）
    pre_messages = list(ctx.messages)
    held: list[dict] = []  # 末尾の answer_replace・done。読み残しの一言を、本文が確定してから足す
    async for event in _turn_events(ctx):
        if event.get("event") in ("answer_replace", "done"):
            held.append(event)
            continue
        yield event
        if event.get("event") == "token":
            ctx.said.append(event["data"].get("text", ""))
    if held:
        for event in await _with_unread_note(ctx, pre, pre_messages, held):
            yield event


async def _turn_events(ctx: TurnContext) -> AsyncIterator[dict]:
    async for event in route_turn(ctx):
        yield event
    if ctx.answered:
        return
    run = await start_agent_run(ctx)
    async for event in stream_agent_events(run):
        yield event
    if run.finished:
        return
    async for event in finish_turn(run):
        yield event


async def _with_unread_note(ctx: TurnContext, pre: PlanTurn, messages: list, held: list[dict]) -> list[dict]:
    """返事の最後に、読まれなかった頼みの節を引用して言う（返事がすでに読めなかったと言っているときは言わない）。"""
    replace = next((e for e in held if e["event"] == "answer_replace"), None)
    final = replace["data"].get("text", "") if replace else "".join(ctx.said)
    if (
        unread_note.already_honest(final) or ctx.turn.latest is None or not any(e["event"] == "done" for e in held)
    ):  # プランを組む・直す経路が走らなかった（LLM が事実に答えただけ）ターンには言わない
        return held
    pre.prev_assistant, pre.prev_user = (
        ctx.turn.prev_assistant,
        ctx.turn.prev_user,
    )  # 履歴を読む段のあとの値（「学習館」のような短い名指しは、直前の返事の名前で決まる）
    pre.recent_assistant = list(ctx.turn.recent_assistant)
    try:
        lang = EN if EN in (ctx.lang, ctx.turn.lang, answer_language(pre.user_text)) else JA
        parts = await unread_note.unread_parts(
            pre, messages, ctx.settings, ctx.turn.read_evidence, lang, ctx.turn.latest, final
        )
    except Exception:
        logger.debug("読み残しの検出に失敗した", exc_info=True)
        return held
    parts = unread_note.not_yet_said(parts, final)  # 返事がすでに引用して言った節（反映していません）は言い直さない
    if not parts:
        return held
    note = unread_note.note_for(parts, lang)
    if replace is not None:
        replace["data"] = {**replace["data"], "text": final.rstrip() + "\n\n" + note}
        return held
    return [sse_event("token", TokenEvent(text="\n\n" + note)), *held]
