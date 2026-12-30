"""SSE を返すルート（chat・plan）が共有する、ヘッダ・整形・error イベントの組み立て。"""

from __future__ import annotations

import json

from app.routers._errors import problem_of
from app.schemas.chat import ErrorEvent
from app.schemas.errors import SseErrorCode, is_sse_code

# SSE を途中で溜めさせないためのヘッダ（nginx のバッファも切る）
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}


def format_sse(event: dict) -> str:
    return f"event: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"


def sse_error(code: SseErrorCode, message: str, recoverable: bool = False) -> dict:
    """error イベント。形は ErrorEvent の 1 つだけ（{message, recoverable, code}）。"""
    return {"event": "error", "data": ErrorEvent(message=message, recoverable=recoverable, code=code).model_dump()}


def sse_error_for(exc: Exception) -> dict | None:
    """routers/_errors.py の対応表にある例外を error イベントにする（HTTP の detail と同じ文面）。
    表に無い、または SSE に載せない code なら None（呼び出し側が generic にする）。"""
    problem = problem_of(exc)
    if problem is None or not is_sse_code(problem.code):
        return None
    detail = problem.detail
    message = (
        detail
        if isinstance(detail, str)
        else str(detail.get("message", problem.code))
        if isinstance(detail, dict)
        else str(detail)
    )
    return sse_error(problem.code, message, problem.recoverable)
