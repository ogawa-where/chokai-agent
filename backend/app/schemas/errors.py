"""エラーの code の一覧と、エラー応答の本文のモデル（HTTP の本文と SSE の error イベントで共通。docs/04_api.md §6）。

依存の終点。code は機械が読む変わらない名前で、利用者に見せる文は detail（HTTP）・message（SSE）に入れる。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ErrorCode = Literal[
    # 認証・権限
    "unauthenticated", "admin_required",
    "password_required", "password_wrong", "too_many_attempts", "name_taken", "name_not_found",
    # 入力
    "validation_error", "invalid_action", "too_long", "not_savable",
    "unsupported_media_type", "empty_body", "invalid_content_length",
    "stt_too_many", "stt_unavailable", "stt_failed", "stt_too_long", "stt_too_large",
    # 見つからない・競合
    "not_found", "conversation_not_found", "snapshot_not_found", "saved_plan_not_found", "source_not_found",
    "user_not_found", "last_admin", "duplicate_saved_plan", "profile_conflict", "cancelled",
    # 混雑・停止
    "chat_busy", "chat_capacity", "model_switching", "db_unavailable",
    # LLM（SSE の error イベントだけ）
    "llm_unreachable", "llm_timeout",
    # 上のどれでもないもの
    "method_not_allowed", "http_error", "internal_error", "generic",
]


class ErrorResponse(BaseModel):
    """HTTP のエラー応答の本文。detail は今までの文面・形のまま（文字列・{code, message}・検証エラーの配列）。"""

    detail: Any = Field(description="利用者に見せる文。ログイン失敗は {code, message}、422 は FastAPI の検証エラーの配列")
    code: ErrorCode = Field(description="機械が読む安定した名前。同じ値を X-Error-Code ヘッダーにも載せる")
