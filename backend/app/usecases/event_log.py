"""events の書き込みの補助（usecases層）。"""
from __future__ import annotations

import logging

from app.crud.repos import Repos


async def add_event_quietly(repos: Repos, log: logging.Logger, message: str, user_id: int,
                            conversation_id: int | None, kind: str, data: dict) -> None:
    """events に1件。書けなくても呼び出し元は止めず、log へ warning（message % 例外）を残す。"""
    try:
        await repos.add_event(user_id, conversation_id, kind, data)
    except Exception as e:  # noqa: BLE001 - 記録の失敗で本来の処理を止めない
        log.warning(message, e)
