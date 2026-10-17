"""routers 層の共通の依存（docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1）。

core 層は fastapi を import できないので、ログイン中の利用者を引く FastAPI 依存はここに置く。
routers は crud を直接 import しないので、行の型は usecases.accounts 経由で参照する。
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, Request

from app.core.startup import get_repos
from app.usecases import accounts

SESSION_COOKIE = "session"


def utcnow() -> datetime:
    """現在時刻（UTC）。テストは期限切れを確かめるためにこれを差し替える。"""
    return datetime.now(timezone.utc)


async def current_user(request: Request) -> accounts.UserRow:
    """Cookie `session` からログイン中の利用者を引く。無い・無効・期限切れなら 401。"""
    user = await accounts.resolve_session(
        get_repos(), request.cookies.get(SESSION_COOKIE), utcnow()
    )
    if user is None:
        raise HTTPException(status_code=401, detail="ログインしていません")
    return user
