"""1 ターンの入口 `stream_chat_turn`（SSE イベントを順に返す async generator）。

流れ: 文脈を作る（prepare_context）→ コードだけで返せる経路（shortcuts・followups の段。イベントを返した
段でターンが終わる）→ LLM のエージェントを走らせる（agent_run）→ 流し終えた本文の整形（finalize）。
"""
from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterable
from typing import Any

from app.core.settings import Settings, get_settings
from app.schemas.plan import PlanPayload, PlanState
from app.usecases.chat_turn import followups, intent, shortcuts
from app.usecases.chat_turn.agent_run import start_agent_run, stream_agent_events
from app.usecases.chat_turn.context import TurnContext, history_char_count, last_user_text
from app.usecases.chat_turn.events import sse_event  # noqa: F401
from app.usecases.chat_turn.finalize import finish_turn
from app.usecases.plan_day import PlanTurn

Stage = Callable[[TurnContext], AsyncIterator[dict]]

# 履歴を読む前の段（好みの採用のあと、質問か否かが決まってから走る）
SHORTCUT_STAGES: tuple[Stage, ...] = (
    shortcuts.answer_from_shown_plan,
    shortcuts.rebuild_for_area_change,
    shortcuts.answer_area_help,
    shortcuts.answer_about_agent,
    shortcuts.rebuild_for_rain,
    shortcuts.apply_light_meal,
    shortcuts.answer_direct_question,
)
# 先頭の相づちを外したあとの段
LOOKUP_STAGES: tuple[Stage, ...] = (
    shortcuts.answer_from_catalog,
    shortcuts.recall_previous_plan,
    shortcuts.reuse_previous_plan,
    shortcuts.answer_travel_time,
    shortcuts.explain_shown_plan,
)
# 履歴を読んだあとの段
FOLLOWUP_STAGES: tuple[Stage, ...] = (
    followups.reply_with_followup_plan,
    followups.accept_offered_edit,
)


async def run_stages(ctx: TurnContext, stages: Iterable[Stage]) -> AsyncIterator[dict]:
    """段を順に走らせ、最初にイベントを返した段でやめる（ctx.answered を立てる）。"""
    for stage in stages:
        async for event in stage(ctx):
            ctx.answered = True
            yield event
        if ctx.answered:
            return


def prepare_context(messages: Iterable[Any], *, llm: Any, settings: Settings | None, store: Any,
                    graph: Any, plan_state: PlanState | None, plan_turn: PlanTurn | None,
                    rewrite_llm: Any, plan_payload: PlanPayload | None) -> TurnContext:
    """履歴の長さに合わせて予算を絞り、PlanTurn に表示中のプランと発話を載せて TurnContext にする。"""
    settings = settings or get_settings()
    messages = list(messages)
    # 全体レビュー A-I1: 履歴の分だけ初期予算を減らす。設定値を超えず検索用に最低2,000字を残す。
    base = settings.turn_budget_chars
    settings = settings.model_copy(update={
        "context_char_budget": min(base, max(2_000, base - history_char_count(messages))),
    })

    turn = plan_turn or PlanTurn(intake_agent_questions=settings.intake_agent_questions)
    if plan_state is not None:
        turn.plan_state = plan_state
    if plan_payload is not None:
        turn.plan_payload = plan_payload
    if turn.plan_payload is not None and turn.plan_payload.question and turn.plan_payload.question.key == "values":
        turn.user_text = turn.user_text or last_user_text(messages)
    # prepare_turn has already saved the user bubble; emit the next question through
    # the normal plan/answer events so the router persists it after that bubble.
    turn.user_text = turn.user_text or last_user_text(messages)
    return TurnContext(messages=messages, settings=settings, turn=turn, llm=llm, rewrite_llm=rewrite_llm,
                       store=store, graph=graph)


async def route_turn(ctx: TurnContext) -> AsyncIterator[dict]:
    """コードだけで返せる経路を順に試す。どれかが返したら ctx.answered が立つ。"""
    async for event in intent.read_intent(ctx):
        yield event
    async for event in run_stages(ctx, (shortcuts.adopt_preferences,)):
        yield event
    if ctx.answered:
        return
    intent.settle_question_mode(ctx)
    async for event in run_stages(ctx, SHORTCUT_STAGES):
        yield event
    if ctx.answered:
        return
    shortcuts.strip_leading_filler(ctx)
    async for event in run_stages(ctx, LOOKUP_STAGES):
        yield event
    if ctx.answered:
        return
    followups.read_history(ctx)
    async for event in run_stages(ctx, FOLLOWUP_STAGES):
        yield event
    if ctx.answered:
        return
    followups.read_reply_shape(ctx)
    async for event in run_stages(ctx, (followups.answer_pure_acceptance,)):
        yield event
    if ctx.answered:
        return
    await followups.read_pending_intake(ctx)
    async for event in run_stages(ctx, (followups.answer_clarification, followups.reply_to_small_talk)):
        yield event
    if ctx.answered:
        return
    await followups.read_pending_values(ctx)
    async for event in run_stages(ctx, (followups.answer_with_plan,)):
        yield event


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
    """1ターンを実行し、04編 §2.2 の SSE イベントを `{"event", "data"}` で順に返す。

    クライアント切断時は呼び出し側でこのジェネレータを閉じる（asyncio のキャンセルが
    LangGraph と vLLM への生成要求に伝播する。04編 §2.3）。
    `plan_turn` はテスト用（現在時刻・気象を固定する）。普段は plan_state から作る。
    `rewrite_llm` は照合に落ちた本文の書き直しに使う（既定: `llm` を渡されていればそれ、
    無ければ温度0・短い出力枠の ChatOpenAI。21編 §17）。
    `plan_payload` は表示中のプラン（会話の最新 snapshot の payload。無ければ None）。「現在のプラン」の
    要約・場所の書かれていない問いの場所・変化の1行はこれから作り、天気や時刻で組み直さない（設計書 §4.3：
    参加者が見たものと一致させる）。None なら要約は足さない（plan_state が嗜好だけで入っていても）。
    """
    ctx = prepare_context(messages, llm=llm, settings=settings, store=store, graph=graph, plan_state=plan_state,
                          plan_turn=plan_turn, rewrite_llm=rewrite_llm, plan_payload=plan_payload)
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
