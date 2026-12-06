"""SSE を返すルート（chat・plan）が共有する、ヘッダ・整形・生成枠のエラー変換。"""
from __future__ import annotations

import json

from fastapi import HTTPException

from app.usecases.chat_limit import ChatBusy, ChatCapacity

# 04編 §4.5-5: この3つは必須
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}
# SSE を開く前のエラーの識別子（too_long・conversation_not_found）。detail の文は日本語のまま、画面は
# この code から利用者の言語の文を選ぶ（最終レビュー I3・設計書 2026-10-17 §7.1）
ERROR_CODE_HEADER = "X-Error-Code"


def admission_error(exc: ChatBusy | ChatCapacity) -> HTTPException:
    """生成枠に入れなかった（同じ利用者が生成中なら 409、待機期限超過なら 503）ときの HTTP 応答。SSE を開く前に返す。"""
    code = "chat_busy" if isinstance(exc, ChatBusy) else "chat_capacity"
    return HTTPException(status_code=409 if code == "chat_busy" else 503, detail=code,
                         headers={ERROR_CODE_HEADER: code})


def format_sse(event: dict) -> str:
    return f"event: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
