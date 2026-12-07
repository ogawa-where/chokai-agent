"""LLM（vLLM の OpenAI 互換）の組み立て。LLM を知るのは usecases 層だけ（R11）。"""
from __future__ import annotations

import logging
from typing import Any

from app.core.settings import Settings
from app.usecases.llm_pool import build_endpoint_model

logger = logging.getLogger(__name__)


def build_llm(settings: Settings):
    """vLLM（OpenAI互換）へ接続する ChatModel。LLM を知るのは usecases 層だけ（R11）。"""

    return build_endpoint_model(settings,
        temperature=settings.llm_temperature,
        top_p=settings.llm_top_p,
        presence_penalty=settings.llm_presence_penalty,
        max_tokens=settings.llm_max_tokens,
        timeout=settings.llm_timeout_s,
        streaming=True,
        extra_body=llm_extra_body(settings),
    )


def build_rewrite_llm(settings: Settings):
    """照合に落ちた本文の書き直し用（21編 §17。温度0・短い出力枠・流さない）。"""

    return build_endpoint_model(settings,
        temperature=0.0,
        max_tokens=settings.answer_rewrite_max_tokens,
        timeout=settings.answer_rewrite_timeout_s,
        streaming=False,
        extra_body=llm_extra_body(settings),
    )


def build_writer_llm(settings: Settings):
    """問いを選び言う短い呼び出し。思考とストリーミングは使わない。"""
    return build_endpoint_model(settings,
        temperature=settings.question_writer_temperature,
        max_tokens=200, timeout=settings.question_writer_timeout_s, streaming=False,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )


def llm_extra_body(settings: Settings) -> dict:
    """vLLM 固有の生成パラメータ（OpenAI 標準にないもの）。

    `chat_template_kwargs.enable_thinking` は Qwen3 系のチャットテンプレートが解釈する。
    thinking を持たないモデルのテンプレートでは無視されるため、常に送ってよい。
    """
    body: dict[str, Any] = {
        "top_k": settings.llm_top_k,
        "chat_template_kwargs": {"enable_thinking": settings.llm_enable_thinking},
    }
    if settings.llm_enable_thinking and settings.llm_reasoning_effort:
        body["reasoning_effort"] = settings.llm_reasoning_effort
    return body
