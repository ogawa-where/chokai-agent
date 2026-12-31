"""発話の意図の判定（ルーティングの最初）。

好みの発話か（規則と LLM の判定）、質問として扱うか（UI の ask_only・注記の引用・LLM の判定）を決めて
TurnContext に置く。規則と LLM が食い違ったときは intent_disagreement を流す（ターンは続く）。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from app.catalog.activity_store import get_planning_data
from app.usecases.chat_turn.context import TurnContext
from app.usecases.dialogue import intent_router
from app.usecases.planning.read.condition_mentions import companion_statement
from app.usecases.planning.read.edit_parse import edit_answer, quoted_question
from app.usecases.planning.read.edit_request import ops_from_text
from app.usecases.planning.read.lunch_place import lunch_place_noun, lunch_spot_ids
from app.usecases.planning.run.preference_feedback import eligible, read_preferences


def _lunch_ask(turn) -> bool:
    """お昼の頼み（お弁当・場所・料理の種類。「お昼はそばがいい」）か。好み（地元の味）の発話にしない。"""
    data = get_planning_data()
    return bool(
        lunch_spot_ids(turn.user_text, data)
        or lunch_place_noun(turn.user_text)
        or any(o.op == "set_lunch" for o in ops_from_text(turn.user_text, turn))
    )


async def judge_intent(ctx: TurnContext) -> AsyncIterator[dict]:
    """好みの発話か・質問かを判定する（ctx.preference_keys・ctx.llm_question）。食い違いは intent_disagreement で流す。"""
    turn, settings = ctx.turn, ctx.settings
    shown_feedback = turn.latest or turn.plan_payload
    feedback_available = bool(
        shown_feedback
        and shown_feedback.status == "ok"
        and not turn.ask_only
        and eligible(turn.user_text)
        and not _lunch_ask(turn)
    )
    preference_keys = read_preferences(turn.user_text) if feedback_available else []
    llm_question = False
    if settings.intent_llm_enabled and not preference_keys:
        rule = intent_router.rule_intent(turn)
        shown_intent = turn.plan_payload
        context = {
            "state": ("shown_plan" if shown_intent.status == "ok" else "intake") if shown_intent else "empty",
            "question": shown_intent.question.text if shown_intent and shown_intent.question else None,
        }
        result = await intent_router.classify_intent(turn.user_text, context, settings=settings)
        selected, disagreement = intent_router.resolve_intent(rule, result)
        if disagreement:
            yield {"event": "intent_disagreement", "data": disagreement}
        llm_question = (
            selected == "question"
            and rule != selected
            and not (shown_intent and edit_answer(shown_intent, turn.user_text))
        )  # 聞き返しの候補への答えは、質問に変えない
        if (
            feedback_available
            and not companion_statement(turn.user_text)
            and result
            and result.intent == "feedback"
            and result.preference != "none"
            and result.confidence >= 0.7
        ):
            preference_keys = [result.preference]
            yield {
                "event": "intent_disagreement",
                "data": dict(
                    rule="none",
                    llm=result.preference,
                    confidence=result.confidence,
                    selected=result.preference,
                    adopted="llm",
                ),
            }
    ctx.preference_keys = preference_keys
    ctx.llm_question = llm_question


def settle_question_mode(ctx: TurnContext) -> None:
    """UI の ask_only と注記引用は、LLM の失敗・無効時も質問経路を保つ。"""
    turn = ctx.turn
    ctx.force_question = bool(turn.ask_only or quoted_question(turn.user_text) or ctx.llm_question)
    if ctx.force_question:
        turn.ask_only = True
        turn.intake_question = bool(turn.plan_payload and turn.plan_payload.status.startswith("need_"))
