"""短い意図判定。失敗時は既存規則を保ち、質問から編集へは昇格しない。"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

IntentName = Literal['question', 'edit', 'new_plan', 'answer', 'feedback', 'chat']


class Intent(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    preference: Literal["quiet", "less_walking", "scenery", "local_food", "kids", "none"] = "none"
    intent: IntentName
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)


# 固定の定義・例は全て system に置き、可変の状況と発話は末尾へ。
SYSTEM = '''観光案内の発話を意図1つに分類する。引用内の操作語を依頼と誤認しない。
question=情報の質問・注記の説明、edit=表示中のプランを変える依頼、
new_plan=新しいプランの依頼、answer=聞き取りへの答え、feedback=感想・好み、chat=挨拶・お礼。
否定形の説明は追加依頼ではない。状況と直前の問いも考慮する。
表示中の感想なら preference に quiet / less_walking / scenery / local_food / kids の1つ、それ以外・否定・質問・引用は none を返す。quiet は混雑を避け静かに、less_walking は歩きを控えたい、scenery は景色、local_food は地元の食、kids は子どもの楽しみ。
JSON 1行 {"intent":"...","confidence":0〜1,"preference":"none または key"} だけを返す。
例（状況 / 発話 → JSON）:
表示中 / ※ 冬期閉鎖のため、鉾立・大平（5合目）方面の体験は入れていませんについて詳しく教えて → {"intent":"question","confidence":0.99}
表示中 / 「組み込まれていない」ってどういうこと？ → {"intent":"question","confidence":0.99}
なし / 鉾立って何？ → {"intent":"question","confidence":0.98}
表示中 / 温泉を足して → {"intent":"edit","confidence":0.99}
表示中 / 帰着を16時に変えて → {"intent":"edit","confidence":0.98}
なし / 明日のプランを作って → {"intent":"new_plan","confidence":0.99}
表示中 / 別の日のプランも作って → {"intent":"new_plan","confidence":0.98}
聞き取り（交通手段は？） / 車です → {"intent":"answer","confidence":0.99}
聞き取り（日にちは？） / 明日 → {"intent":"answer","confidence":0.99}
表示中 / この案、気に入った → {"intent":"feedback","confidence":0.99}
聞き取り / 温泉はいらない、もっと自然を → {"intent":"feedback","confidence":0.95}
なし / こんにちは → {"intent":"chat","confidence":0.99}
表示中 / I would prefer somewhere away from the bustle → {"intent":"feedback","confidence":0.9,"preference":"quiet"}
表示中 / My legs tire easily → {"intent":"feedback","confidence":0.9,"preference":"less_walking"}
表示中 / I love taking in landscapes → {"intent":"feedback","confidence":0.9,"preference":"scenery"}
表示中 / I want to sample regional cooking → {"intent":"feedback","confidence":0.9,"preference":"local_food"}
表示中 / The little ones need something fun → {"intent":"feedback","confidence":0.9,"preference":"kids"}
表示中 / ありがとう → {"intent":"chat","confidence":0.99}'''


def build_intent_llm(settings):
    from app.usecases.llm_pool import build_chat_model, endpoint_profile
    _, url, model = endpoint_profile(settings)
    schema = Intent.model_json_schema()
    schema["required"] = list(schema["properties"])
    return build_chat_model(
        settings, base_url=url, api_key=settings.vllm_api_key, model=model,
        temperature=0, max_tokens=64, timeout=3, max_retries=0, streaming=False,
        extra_body={'chat_template_kwargs': {'enable_thinking': False}},
        response_format={'type': 'json_schema', 'json_schema': {
            'name': 'intent', 'strict': True, 'schema': schema}},
    )


async def classify_intent(text: str, context: dict, *, llm=None, settings=None) -> Intent | None:
    """context は状況・直前の問い。3秒以内に検証できた結果だけを返す。"""
    async def invoke():
        nonlocal settings
        if settings is None:
            from app.core.settings import get_settings
            settings = get_settings()
        model = llm if llm is not None else build_intent_llm(settings)
        if callable(getattr(model, 'bind', None)):
            model = model.bind(temperature=0, max_tokens=64)
        reply = await model.ainvoke([
            SystemMessage(content=SYSTEM),
            HumanMessage(content=json.dumps({'context': context, 'text': text}, ensure_ascii=False)),
        ])
        return Intent.model_validate_json(reply.content)
    try:
        return await asyncio.wait_for(invoke(), timeout=3)
    except Exception as exc:
        logger.warning("意図判定を省略: %s", type(exc).__name__)
        return None


def rule_intent(turn) -> IntentName:
    """既存の規則が選ぶ経路を要約する（経路自体は置き換えない）。"""
    from app.usecases import plan_day
    from app.usecases.chat_turn import edit_requested
    from app.usecases.pending_reply import info_request, new_plan_request, plan_intent
    from app.usecases.planning.edit_parse import is_plan_question, is_plan_reflection
    from app.usecases.small_talk import small_talk_kind
    shown = turn.plan_payload
    if turn.ask_only or is_plan_question(turn.user_text):
        return 'question'
    if new_plan_request(turn.user_text):
        return 'new_plan'
    if shown and shown.status == 'ok' and (edit_requested(turn) or plan_day.recognized_plan_request(turn)):
        return 'edit'
    if plan_intent(turn.user_text):
        return 'new_plan'
    if info_request(turn.user_text) or plan_day.question_not_plan(turn.user_text, turn.lang):
        return 'question'
    if small_talk_kind(turn.user_text, turn.lang):
        return 'chat'
    if is_plan_reflection(turn.user_text):
        return 'feedback'
    return 'answer' if shown and shown.status.startswith('need_') else 'feedback'


def resolve_intent(rule: IntentName, result: Intent | None) -> tuple[IntentName, dict | None]:
    if result is None or rule == result.intent:
        return rule, None
    override = rule in ('edit', 'new_plan') and result.intent == 'question' and result.confidence >= .7
    selected = result.intent if override else rule
    return selected, dict(rule=rule, llm=result.intent, confidence=result.confidence,
                          selected=selected, adopted='llm' if override else 'rule')
