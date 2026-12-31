"""エラーの code の一覧と、エラー応答の本文のモデル（HTTP の本文と SSE の error イベントで共通）。

依存の終点。code は機械が読む変わらない名前で、利用者に見せる文は detail（HTTP）・message（SSE）に入れる。
"""

from __future__ import annotations

from typing import Any, Literal, TypeGuard, get_args

from pydantic import BaseModel, Field

ErrorCode = Literal[
    # 認証・権限（401・403・429）
    "unauthenticated",
    "admin_required",
    "password_required",
    "password_wrong",
    "too_many_attempts",
    # 入力の誤り（400・413・415・422）
    "validation_error",
    "invalid_action",
    "too_long",
    "not_savable",
    "unsupported_media_type",
    "empty_body",
    "invalid_content_length",
    "stt_failed",
    "stt_too_long",
    "stt_too_large",
    # 見つからない（404）
    "not_found",
    "conversation_not_found",
    "snapshot_not_found",
    "saved_plan_not_found",
    "source_not_found",
    "user_not_found",
    "name_not_found",
    # 競合（409）
    "name_taken",
    "last_admin",
    "duplicate_saved_plan",
    "profile_conflict",
    "cancelled",
    "chat_busy",
    "turn_already_sent",
    # 混雑・停止（429・503）
    "stt_too_many",
    "stt_unavailable",
    "chat_capacity",
    "model_switching",
    "db_unavailable",
    # LLM（SSE の error イベントだけ）
    "llm_unreachable",
    "llm_timeout",
    # 上のどれでもないもの（generic は SSE だけ）
    "method_not_allowed",
    "http_error",
    "internal_error",
    "generic",
]

# SSE の error イベントに載せる code（ErrorCode の部分集合）。HTTP の表（routers/_errors.py）にある例外のうち、
# 応答が始まった後に /chat・/plan の流れの中で起こりうるものと、流れの中で作る 3 つ（generic・llm_*）だけ。
# ここに無い code は SSE へは流さず generic にする（routers/_sse.py の sse_error_for）
SseErrorCode = Literal[
    "generic",
    "llm_unreachable",
    "llm_timeout",
    "chat_busy",
    "chat_capacity",
    "model_switching",
    "invalid_action",
    "conversation_not_found",
]
SSE_ERROR_CODES: tuple[str, ...] = get_args(SseErrorCode)


def is_sse_code(code: str) -> TypeGuard[SseErrorCode]:
    """code が SSE の error イベントに載せられるものか。"""
    return code in SSE_ERROR_CODES


class ErrorResponse(BaseModel):
    """HTTP のエラー応答の本文。detail は今までの文面・形のまま（文字列・{code, message}・検証エラーの配列）。"""

    detail: Any = Field(
        description="利用者に見せる文。ログイン失敗は {code, message}、422 は FastAPI の検証エラーの配列"
    )
    code: ErrorCode = Field(description="機械が読む安定した名前。同じ値を X-Error-Code ヘッダーにも載せる")


class ValidationIssue(BaseModel):
    """FastAPI の検証エラー 1 件（RequestValidationError.errors() の項目）。"""

    loc: list[str | int]
    msg: str
    type: str


class ValidationErrorResponse(BaseModel):
    """入力の形式違反（422）の本文。detail は検証エラーの配列、code は validation_error。"""

    detail: list[ValidationIssue]
    code: Literal["validation_error"]
