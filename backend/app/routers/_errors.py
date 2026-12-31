"""エラー応答の対応表（例外 → HTTP のステータス・code・detail）と、その例外ハンドラ。

HTTP のエラーはすべて `{"detail": <文面>, "code": <ErrorCode>}` と `X-Error-Code: <code>` で返す。
detail の文面と形は変えず、code を足しただけ（古い画面は detail とステータスで読める）。
usecases の例外は HTTP を知らないので、ステータスと code はこのファイルの表だけで決める。
SSE の error イベントも同じ表から作る（routers/_sse.py の sse_error_for）。
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, get_args

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.utils import is_body_allowed_for_status_code
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse, Response

from app.core.errors import DB_ERRORS, DB_UNAVAILABLE, is_db_unavailable
from app.schemas.errors import ErrorCode, ErrorResponse, ValidationErrorResponse
from app.usecases.accounts import accounts, admin
from app.usecases.accounts.accounts import LoginCode
from app.usecases.accounts.admin import RoleCode
from app.usecases.backends import llm_profile
from app.usecases.backends.chat_limit import ChatBusy, ChatCapacity
from app.usecases.backends.voice import VoiceKey
from app.usecases.records import conversations, saved_plans

logger = logging.getLogger(__name__)

# 応答ヘッダーにも同じ code を載せる（画面は SSE を開く前の失敗を、本文を読まずにこれで分ける）
ERROR_CODE_HEADER = "X-Error-Code"


# OpenAPI に出すエラー応答。ルート（認証が要るルーターは router 全体）が実際に返しうるステータスだけを
# `responses=errors(401, 404)` のように宣言する（tests/api/test_error_openapi.py が実際の応答と突き合わせる）。
# 422 は FastAPI が検証エラーの形で自動で足すが、本文に code が無いので、ここで {detail の配列, code} の形に差し替える。
# "default" や "4XX" は使わない（自動の 422 が消えるだけで、返らない状態も並ぶ）
_STATUS_TEXT = {
    400: "リクエストが不正",
    401: "ログインしていない",
    403: "管理者のみ",
    404: "見つからない",
    409: "競合・実行中",
    413: "大きすぎる",
    415: "対応していない形式",
    422: "入力の誤り",
    429: "回数の上限",
    503: "一時的に使えない",
}


def errors(*statuses: int, plain_422: bool = False) -> dict[int | str, dict[str, Any]]:
    """ルートの `responses=` に渡す、そのルートが返しうるエラーの宣言。

    plain_422 は、422 が検証エラーの配列のほかに文字列の detail（invalid_action・not_savable・stt_failed）でも
    返るルート。本文は汎用の ErrorResponse になる。
    """
    out: dict[int | str, dict[str, Any]] = {}
    for status in statuses:
        model = ValidationErrorResponse if status == 422 and not plain_422 else ErrorResponse
        out[status] = {"model": model, "description": _STATUS_TEXT[status]}
    return out


@dataclass(frozen=True)
class Problem:
    """エラー 1 件の応答の中身。recoverable は SSE の error イベントだけが使う（もう一度送れば通りうるか）。"""

    status: int
    code: ErrorCode
    detail: Any
    headers: Mapping[str, str] = field(default_factory=dict)
    recoverable: bool = False


class ApiError(HTTPException):
    """例外の表に載らない（文面や状態がその場で決まる）エラー。code を必ず付けて投げる。"""

    def __init__(
        self, status_code: int, detail: Any, code: ErrorCode, headers: Mapping[str, str] | None = None
    ) -> None:
        super().__init__(status_code=status_code, detail=detail, headers=dict(headers) if headers else None)
        self.code: ErrorCode = code


NOT_LOGGED_IN = "ログインしていません"
CONVERSATION_NOT_FOUND = "会話が見つかりません"
SNAPSHOT_NOT_FOUND = "プランが見つかりません"
SAVED_PLAN_NOT_FOUND = "登録したプランが見つかりません"
DUPLICATE_SAVED_PLAN = "同じ内容のプランが登録済みです"
TURN_ALREADY_SENT = "同じ発話はもう送ってあります"

# 例外が持つ code・key から (ステータス, code) を引く 3 つの表（形は同じ）。キーは例外側の Literal で、
# 全値が表にあることを取り込み時に確かめる（足し忘れは 500 でなく起動の失敗で気づく）
_Row = tuple[int, ErrorCode]
_LOGIN_PROBLEMS: Mapping[LoginCode, _Row] = {
    "password_required": (401, "password_required"),
    "password_wrong": (401, "password_wrong"),
    "too_many_attempts": (429, "too_many_attempts"),
}
_ROLE_PROBLEMS: Mapping[RoleCode, _Row] = {"user_not_found": (404, "user_not_found"), "last_admin": (409, "last_admin")}
# 音声入力は文面が呼び出し側の言語に依るので、ルートが ApiError にする（例外の表 _PROBLEMS には載せない）
VOICE_PROBLEMS: Mapping[VoiceKey, _Row] = {
    "too_many": (429, "stt_too_many"),
    "unavailable": (503, "stt_unavailable"),
    "failed": (422, "stt_failed"),
    "too_long": (413, "stt_too_long"),
    "too_large": (413, "stt_too_large"),
}
for _table, _keys in ((_LOGIN_PROBLEMS, LoginCode), (_ROLE_PROBLEMS, RoleCode), (VOICE_PROBLEMS, VoiceKey)):
    assert set(_table) == set(get_args(_keys)), (_keys, set(get_args(_keys)) ^ set(_table))

# usecases の例外 → 応答。文面が呼び出し側の言語に依るもの（登録の重複・音声入力）はルートが ApiError にする
_PROBLEMS: Mapping[type[Exception], Callable[[Any], Problem]] = {
    conversations.ConversationNotFound: lambda e: Problem(404, "conversation_not_found", CONVERSATION_NOT_FOUND),
    conversations.SnapshotNotFound: lambda e: Problem(404, "snapshot_not_found", SNAPSHOT_NOT_FOUND),
    conversations.TurnCancelled: lambda e: Problem(409, "cancelled", {"code": "cancelled"}),
    conversations.TurnAlreadySent: lambda e: Problem(409, "turn_already_sent", TURN_ALREADY_SENT),
    saved_plans.SavedPlanNotFound: lambda e: Problem(404, "saved_plan_not_found", SAVED_PLAN_NOT_FOUND),
    saved_plans.DuplicateSavedPlan: lambda e: Problem(409, "duplicate_saved_plan", DUPLICATE_SAVED_PLAN),
    saved_plans.NotSavable: lambda e: Problem(422, "not_savable", str(e)),
    llm_profile.ProfileConflict: lambda e: Problem(409, "profile_conflict", str(e)),
    admin.RoleError: lambda e: Problem(*_ROLE_PROBLEMS[e.code], e.message),
    accounts.LoginFailure: lambda e: Problem(*_LOGIN_PROBLEMS[e.code], e.detail),
    ChatBusy: lambda e: Problem(409, "chat_busy", "chat_busy"),
    ChatCapacity: lambda e: Problem(503, "chat_capacity", "chat_capacity", recoverable=True),
}

_STATUS_CODES: Mapping[int, ErrorCode] = {404: "not_found", 405: "method_not_allowed"}


def problem_of(exc: Exception) -> Problem | None:
    """例外に対応する応答。表に無い例外は None（500 のまま見せる）。"""
    if isinstance(exc, StarletteHTTPException):
        code = exc.code if isinstance(exc, ApiError) else _STATUS_CODES.get(exc.status_code, "http_error")
        return Problem(exc.status_code, code, exc.detail, exc.headers or {})
    for cls in type(exc).__mro__:
        if cls in _PROBLEMS:
            return _PROBLEMS[cls](exc)
    return None


def _response(problem: Problem) -> Response:
    headers = {ERROR_CODE_HEADER: problem.code, **problem.headers}
    if not is_body_allowed_for_status_code(problem.status):
        return Response(status_code=problem.status, headers=headers)
    return JSONResponse({"detail": problem.detail, "code": problem.code}, status_code=problem.status, headers=headers)


async def _problem_handler(request: Request, exc: Exception) -> Response:
    problem = problem_of(exc)
    assert problem is not None  # 登録した型だけがここに来る
    return _response(problem)


def _safe(value: Any) -> Any:
    """拒否した非有限値・サロゲート単体をエラー本文へ再掲するときも、JSON の 422 を保つ。"""
    if isinstance(value, str):
        return value.encode("utf-8", "replace").decode("utf-8")
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: _safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_safe(item) for item in value]
    return value


async def _validation_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, RequestValidationError)
    return _response(Problem(422, "validation_error", _safe(jsonable_encoder(exc.errors()))))


async def _db_unavailable_handler(request: Request, exc: Exception) -> Response:
    """どの経路でも保存先の停止は 503 で同じ文面にする。停止でない DB の失敗（制約違反・データの誤り）は 500。"""
    if not is_db_unavailable(exc):
        logger.error("DB の想定外の失敗: %s %s", request.method, request.url.path, exc_info=exc)
        return _response(Problem(500, "internal_error", "Internal Server Error"))
    logger.error("保存先の停止: %s %s: %s", request.method, request.url.path, exc)
    return _response(Problem(503, "db_unavailable", DB_UNAVAILABLE))


async def _internal_error_handler(request: Request, exc: Exception) -> Response:
    """想定外の例外。本文を JSON にそろえる（例外は Starlette がこのあと再送出してログに残す）。"""
    return _response(Problem(500, "internal_error", "Internal Server Error"))


def db_unavailable() -> ApiError:
    """保存先（Repos）が例外を投げたときの 503（SSE を開く前に JSON で返す）。"""
    return ApiError(503, DB_UNAVAILABLE, "db_unavailable")


def install_error_handlers(app: FastAPI) -> None:
    """表の例外・HTTPException・検証エラー・保存先の停止・想定外の例外に、上の形のハンドラを付ける。"""
    for exc_type in _PROBLEMS:
        app.add_exception_handler(exc_type, _problem_handler)
    app.add_exception_handler(StarletteHTTPException, _problem_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    for exc_type in (DBAPIError, *DB_ERRORS):  # ハンドラの引きは例外の型ごと。DBAPIError は停止かどうかをハンドラが見る
        app.add_exception_handler(exc_type, _db_unavailable_handler)
    app.add_exception_handler(Exception, _internal_error_handler)
