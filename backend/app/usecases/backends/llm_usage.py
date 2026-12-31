"""LLM の呼び出しごとの使用量（トークン・キャッシュ命中・最初の応答までの時間）を集める。発話の本文は持たない。"""

from __future__ import annotations

import logging
import time
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

from app.core.settings import Settings
from app.usecases.backends.llm_pool import current

logger = logging.getLogger(__name__)

# モデルを作るとき tags に足す用途の接頭辞
PURPOSE_TAG = "llm_purpose:"


def _tool_names(params: dict) -> list[str]:
    """呼び出しに束ねたツールの名前の並び（束ねていなければ空）。"""
    names = []
    for tool in params.get("tools") or []:
        if isinstance(tool, dict):
            names.append(str((tool.get("function") or tool).get("name", "")))
    return names


def _purpose(tags: list[str] | None) -> str:
    for tag in tags or []:
        if tag.startswith(PURPOSE_TAG):
            return tag[len(PURPOSE_TAG) :]
    return "other"


def _usage_of(response) -> dict:
    """結果から入力・出力・キャッシュ命中のトークン数を読む。サーバーが返さない値は None のまま。"""
    for generations in response.generations:
        for generation in generations:
            usage = getattr(getattr(generation, "message", None), "usage_metadata", None)
            if usage:
                details = usage.get("input_token_details") or {}
                return {
                    "prompt_tokens": usage.get("input_tokens"),
                    "completion_tokens": usage.get("output_tokens"),
                    "cached_tokens": details.get("cache_read"),
                }
    token_usage = (response.llm_output or {}).get("token_usage") or {}
    details = token_usage.get("prompt_tokens_details") or {}
    return {
        "prompt_tokens": token_usage.get("prompt_tokens"),
        "completion_tokens": token_usage.get("completion_tokens"),
        "cached_tokens": details.get("cached_tokens"),
    }


class LlmUsageHandler(BaseCallbackHandler):
    """LangChain の呼び出しごとに 1 件、今のターンの llm_calls へ積む（ターン外ではログだけ）。"""

    # ターンの ContextVar を読むので、別スレッドへ逃がさずその場で動かす
    run_inline = True

    def __init__(self) -> None:
        self.open: dict[UUID, dict[str, Any]] = {}

    def on_chat_model_start(self, serialized, messages, *, run_id, tags=None, **kwargs) -> None:
        params = kwargs.get("invocation_params") or {}
        self.open[run_id] = {
            "purpose": _purpose(tags),
            "tools": _tool_names(params),
            "started": time.perf_counter(),
            "first": None,
        }

    def on_llm_new_token(self, token, *, run_id, **kwargs) -> None:
        state = self.open.get(run_id)
        if state is not None and state["first"] is None:
            state["first"] = time.perf_counter()

    def on_llm_end(self, response, *, run_id, **kwargs) -> None:
        self._finish(run_id, _usage_of(response), None)

    def on_llm_error(self, error, *, run_id, **kwargs) -> None:
        self._finish(run_id, {}, type(error).__name__)

    def _finish(self, run_id: UUID, usage: dict, error: str | None) -> None:
        state = self.open.pop(run_id, None)
        if state is None:
            return
        now = time.perf_counter()
        turn = current.get()
        call = {
            "purpose": state["purpose"],
            "tools": state["tools"],
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "cached_tokens": usage.get("cached_tokens"),
            "ttft_ms": None if state["first"] is None else round((state["first"] - state["started"]) * 1000),
            "total_ms": round((now - state["started"]) * 1000),
            "host": urlsplit(turn.url).hostname if turn is not None else None,
        }
        if error:
            call["error"] = error
        if turn is not None:
            turn.llm_calls.append(call)
        logger.info(
            "LLM call conversation_id=%s %s",
            turn.conversation_id if turn is not None else None,
            " ".join(f"{k}={'+'.join(v) if isinstance(v, list) else v}" for k, v in call.items()),
        )


handler = LlmUsageHandler()


def usage_kwargs(settings: Settings, purpose: str | None) -> dict:
    """ChatOpenAI に足す引数。無効の設定なら空（ストリームの usage も要求しない）。"""
    if not settings.llm_usage_log_enabled:
        return {}
    return {
        "stream_usage": True,
        "callbacks": [handler],
        "tags": [PURPOSE_TAG + (purpose or "other")],
    }


def turn_llm_calls() -> list[dict]:
    """今のターンで集めた呼び出しの要約（ターン外・無効のときは空）。"""
    turn = current.get()
    return list(turn.llm_calls) if turn is not None else []
