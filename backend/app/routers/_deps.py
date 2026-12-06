"""routers 層の共通の依存（docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1）。

core 層は fastapi を import できないので、ログイン中の利用者を引く FastAPI 依存はここに置く。
routers は crud を直接 import しないので、行の型は usecases.accounts 経由で参照する。
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Path, Request

from app.core.errors import DB_ERRORS, DB_UNAVAILABLE
from app.core.startup import get_repos
from app.usecases import accounts

logger = logging.getLogger(__name__)

SESSION_COOKIE = "session"
# int64 の上限（id の入力は 1〜この値。超えると 422）。
INT64_MAX = 2**63 - 1


def db_unavailable() -> HTTPException:
    """保存先（Repos）が例外を投げたときの 503（§4.4。SSE を開く前に JSON で返す）。"""
    return HTTPException(status_code=503, detail=DB_UNAVAILABLE)


def utcnow() -> datetime:
    """現在時刻（UTC）。テストは期限切れを確かめるためにこれを差し替える。"""
    return datetime.now(UTC)


async def current_user(request: Request) -> accounts.UserRow:
    """Cookie `session` からログイン中の利用者を引く。無い・無効・期限切れなら 401。保存先が落ちていれば 503。"""
    try:
        user = await accounts.resolve_session(
            get_repos(), request.cookies.get(SESSION_COOKIE), utcnow()
        )
    except DB_ERRORS as e:  # DB の停止は 500 でなく 503 にする
        logger.exception("セッションを引けなかった（保存先の停止）")
        raise db_unavailable() from e
    if user is None:
        raise HTTPException(status_code=401, detail="ログインしていません")
    return user


async def current_session(request: Request) -> tuple[accounts.UserRow, accounts.SessionRow]:
    try:
        result = await accounts.resolve_current_session(get_repos(), request.cookies.get(SESSION_COOKIE), utcnow())
    except DB_ERRORS as e:
        raise db_unavailable() from e
    if result is None:
        raise HTTPException(status_code=401, detail="ログインしていません")
    return result


async def require_admin(pair: tuple[accounts.UserRow, accounts.SessionRow] = Depends(current_session)) -> accounts.UserRow:
    user, session = pair
    if not accounts.session_is_admin(user, session):
        raise HTTPException(status_code=403, detail="管理者のみ使えます")
    return user


# 引数の型に使う別名（`user: CurrentUser`、`conversation_id: ConversationId`）。
CurrentUser = Annotated[accounts.UserRow, Depends(current_user)]
# パスの id は int64 の正の範囲（0 以下・上限超えは 422）。
ConversationId = Annotated[int, Path(ge=1, le=INT64_MAX)]
SavedPlanId = Annotated[int, Path(ge=1, le=INT64_MAX)]
