"""短い意図判定。失敗時は既存規則を保ち、質問から編集へは昇格しない。"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field

from app.usecases.backends.llm_pool import build_endpoint_model
from app.usecases.dialogue.edit_requested import edit_requested
from app.usecases.dialogue.plan_day_routing import info_request, new_plan_request, plan_intent
from app.usecases.dialogue.question_intent import question_not_plan
from app.usecases.planning.read.edit_parse import is_plan_question, is_plan_reflection
from app.usecases.planning.run.plan_readers import recognized_plan_request
from app.usecases.prompts.intent import SYSTEM

logger = logging.getLogger(__name__)

# 意図判定の待ち時間（秒）。クライアントの時間切れと全体の打ち切りで同じ値を使う
INTENT_TIMEOUT_S = 3

IntentName = Literal["question", "edit", "new_plan", "answer", "feedback", "chat"]


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    preference: Literal["quiet", "less_walking", "scenery", "local_food", "kids", "none"] = "none"
    intent: IntentName
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)


def build_intent_llm(settings):
    schema = Intent.model_json_schema()
    schema["required"] = list(schema["properties"])
    return build_endpoint_model(
        settings,
        purpose="intent",
        temperature=0,
        max_tokens=64,
        timeout=INTENT_TIMEOUT_S,
        max_retries=0,
        streaming=False,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        # response_format は ChatOpenAI の既定の引数ではないので、model_kwargs で渡す（直接渡すと毎回 UserWarning が出る）
        model_kwargs={
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "intent", "strict": True, "schema": schema},
            }
        },
    )


async def classify_intent(text: str, context: dict, *, llm=None, settings=None) -> Intent | None:
    """context は状況・直前の問い。3秒以内に検証できた結果だけを返す。"""

    async def invoke():
        nonlocal settings
        if settings is None:
            from app.core.settings import get_settings

            settings = get_settings()
        model = llm if llm is not None else build_intent_llm(settings)
        if callable(getattr(model, "bind", None)):
            model = model.bind(temperature=0, max_tokens=64)
        reply = await model.ainvoke(
            [
                SystemMessage(content=SYSTEM),
                HumanMessage(content=json.dumps({"context": context, "text": text}, ensure_ascii=False)),
            ]
        )
        return Intent.model_validate_json(reply.content)

    try:
        return await asyncio.wait_for(invoke(), timeout=INTENT_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001 - 意図判定の失敗・時間切れは記録して None で続ける
        logger.warning("意図判定を省略: %s", type(exc).__name__)
        return None


def rule_intent(turn) -> IntentName:
    """既存の規則が選ぶ経路を要約する（経路自体は置き換えない）。"""
    from app.usecases.dialogue.small_talk_reply import small_talk_kind

    shown = turn.plan_payload
    if turn.ask_only or is_plan_question(turn.user_text):
        return "question"
    if new_plan_request(turn.user_text):
        return "new_plan"
    if shown and shown.status == "ok" and (edit_requested(turn) or recognized_plan_request(turn)):
        return "edit"
    if plan_intent(turn.user_text):
        return "new_plan"
    if info_request(turn.user_text) or question_not_plan(turn.user_text, turn.lang):
        return "question"
    if small_talk_kind(turn.user_text, turn.lang):
        return "chat"
    if is_plan_reflection(turn.user_text):
        return "feedback"
    return "answer" if shown and shown.status.startswith("need_") else "feedback"


def resolve_intent(rule: IntentName, result: Intent | None) -> tuple[IntentName, dict | None]:
    if result is None or rule == result.intent:
        return rule, None
    override = rule in ("edit", "new_plan") and result.intent == "question" and result.confidence >= 0.7
    selected = result.intent if override else rule
    return selected, dict(
        rule=rule,
        llm=result.intent,
        confidence=result.confidence,
        selected=selected,
        adopted="llm" if override else "rule",
    )
