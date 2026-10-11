"""POST /chat — SSE 配信のみ（routers層 / 04編 §2）。ロジックは持たない。"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import AsyncIterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.core.settings import Settings, get_settings
from app.schemas.chat import ChatRequest
from app.usecases.chat_turn import stream_chat_turn

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])

# 04編 §4.5-5: この3つは必須
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}


def validate_request(payload: ChatRequest, settings: Settings) -> None:
    """04編 §2.1 の上限。role の検証は Pydantic（user/assistant のみ → 422）。"""
    if len(payload.messages) > settings.max_request_messages:
        raise HTTPException(
            status_code=413,  # Content Too Large
            detail=f"メッセージ数の上限（{settings.max_request_messages}件）を超えています",
        )
    total = sum(len(m.content) for m in payload.messages)
    if total > settings.max_request_chars:
        raise HTTPException(
            status_code=413,  # Content Too Large
            detail=f"合計文字数の上限（{settings.max_request_chars}字）を超えています",
        )


def format_sse(event: dict) -> str:
    return f"event: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"


async def _sse_stream(payload: ChatRequest, settings: Settings) -> AsyncIterator[str]:
    try:
        async for event in stream_chat_turn(payload.messages, settings=settings,
                                            plan_state=payload.plan_state):
            yield format_sse(event)
    except asyncio.CancelledError:  # クライアント切断（04編 §2.3）
        logger.info("クライアント切断によりターンをキャンセルした")
        raise
    except GeneratorExit:
        logger.info("クライアント切断によりストリームを閉じた")
        raise


@router.post("/chat")
async def chat(payload: ChatRequest, request: Request) -> StreamingResponse:
    """チャット1ターン。バリデーション失敗は SSE を開く前に 4xx で返す（04編 §5）。"""
    settings = get_settings()
    validate_request(payload, settings)
    return StreamingResponse(
        _sse_stream(payload, settings),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
