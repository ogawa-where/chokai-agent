"""例外の分類（vLLM 不達・時間切れ）。error イベントの code を決める。"""
from __future__ import annotations

import logging
from typing import Literal

logger = logging.getLogger(__name__)


def looks_unreachable(exc: BaseException) -> bool:
    """vLLM 不達か（04編 §5: recoverable: false で返す）。"""
    names = {type(e).__name__ for e in _causes(exc)}
    return bool(names & {"APIConnectionError", "APITimeoutError", "ConnectError",
                         "ConnectTimeout", "ConnectionError"})


def error_code(exc: BaseException) -> Literal["llm_timeout", "llm_unreachable"]:
    """不達のうち、時間切れは llm_timeout、ほかは llm_unreachable（ErrorEvent.code。最終レビュー I3）。"""
    names = {type(e).__name__ for e in _causes(exc)}
    return "llm_timeout" if names & {"APITimeoutError", "ConnectTimeout"} else "llm_unreachable"


def _causes(exc: BaseException) -> list[BaseException]:
    out: list[BaseException] = []
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        out.append(cur)
        cur = cur.__cause__ or cur.__context__
    return out
