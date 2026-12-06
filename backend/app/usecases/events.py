"""画面上の操作の記録（所有確認つき）。routers/events.py から使う。"""
from __future__ import annotations

from app.usecases import conversations
from app.usecases.conversations import Repos


async def record_ui_event(repos: Repos, user: conversations.UserRow, conversation_id: int | None,
                          kind: str, data: dict) -> None:
    """会話が指定されていれば本人のものか確かめ（他人・無ければ ConversationNotFound）、操作を 1 件記録する。"""
    if conversation_id is not None:
        await conversations.get_own_conversation(repos, user, conversation_id)
    await repos.add_event(user.id, conversation_id, kind, data)
