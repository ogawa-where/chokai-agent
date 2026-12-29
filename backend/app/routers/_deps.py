"""routers 層の共通の依存。

core 層は fastapi を import できないので、ログイン中の利用者を引く FastAPI 依存はここに置く。
routers は crud を直接 import しないので、行の型は usecases.accounts 経由で参照する。
"""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import Depends, Path, Request

from app.core.clock import utcnow
from app.core.errors import describe_failure, is_db_unavailable
from app.core.startup import get_repos
from app.routers._errors import NOT_LOGGED_IN, ApiError, db_unavailable
from app.schemas.limits import INT64_MAX  # id の入力は 1〜この値（超えると 422）
from app.usecases import accounts

logger = logging.getLogger(__name__)

SESSION_COOKIE = "session"


async def current_user(request: Request) -> accounts.UserRow:
    """Cookie `session` からログイン中の利用者を引く。無い・無効・期限切れなら 401。保存先が落ちていれば 503。"""
    try:
        user = await accounts.resolve_session(
            get_repos(), request.cookies.get(SESSION_COOKIE), utcnow()
        )
    except Exception as e:  # DB の停止は 500 でなく 503 にする
        if not is_db_unavailable(e):
            raise
        logger.error("セッションを引けなかった（保存先の停止）: %s", describe_failure(e))
        raise db_unavailable() from e
    if user is None:
        raise ApiError(401, NOT_LOGGED_IN, "unauthenticated")
    return user


async def current_session(request: Request) -> tuple[accounts.UserRow, accounts.SessionRow]:
    try:
        result = await accounts.resolve_current_session(get_repos(), request.cookies.get(SESSION_COOKIE), utcnow())
    except Exception as e:
        if not is_db_unavailable(e):
            raise
        raise db_unavailable() from e
    if result is None:
        raise ApiError(401, NOT_LOGGED_IN, "unauthenticated")
    return result


# ログイン中の利用者とそのセッションの組（管理者かどうかの判定にセッションが要る）
CurrentSession = Annotated[tuple[accounts.UserRow, accounts.SessionRow], Depends(current_session)]


async def require_admin(pair: CurrentSession) -> accounts.UserRow:
    user, session = pair
    if not accounts.session_is_admin(user, session):
        raise ApiError(403, "管理者のみ使えます", "admin_required")
    return user


# 引数の型に使う別名（`user: CurrentUser`、`conversation_id: ConversationId`）。
CurrentUser = Annotated[accounts.UserRow, Depends(current_user)]
CurrentAdmin = Annotated[accounts.UserRow, Depends(require_admin)]
# パスの id は int64 の正の範囲（0 以下・上限超えは 422）。
PathId = Annotated[int, Path(ge=1, le=INT64_MAX)]
ConversationId = PathId
SavedPlanId = PathId
UserId = PathId
