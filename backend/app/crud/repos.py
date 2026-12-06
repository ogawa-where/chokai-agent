"""永続化の口（crud層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

行の dataclass と、PostgreSQL 実装・in-memory 実装が共に満たす Repos の Protocol を定める。
全メソッドは async。この層は LLM・上位層を一切知らない（標準ライブラリのみ）。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

# プランの案内として会話に入れる発話の meta["kind"]。usecases/conversations.py の PLAN_NOTE_KIND と同じ値
# （crud は上位層を import できないので、ここに持つ）。利用者の質問ではないため、取り下げの対象にしない
PLAN_NOTE_KIND = "plan_note"


@dataclass(frozen=True)
class UserRow:
    id: int
    login_id: str
    display_name: str
    lang: str
    created_at: datetime
    role: str = "member"


@dataclass(frozen=True)
class AdminUserRow:
    id: int
    login_id: str
    display_name: str
    role: str
    created_at: datetime
    last_active_at: datetime | None
    conversation_count: int


@dataclass(frozen=True)
class SessionRow:
    token: str
    user_id: int
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    is_admin: bool = False


@dataclass(frozen=True)
class ConversationRow:
    id: int
    user_id: int
    started_at: datetime
    last_at: datetime
    title: str
    pinned: bool = False
    title_source: str = "temporary"
    deleted_at: datetime | None = None


@dataclass(frozen=True)
class ConversationItemRow:
    """一覧用。発話のある会話だけ。"""
    id: int
    title: str
    started_at: datetime
    last_at: datetime
    has_plan: bool
    pinned: bool = False


@dataclass(frozen=True)
class MessageRow:
    id: int
    conversation_id: int
    role: str
    content: str
    created_at: datetime
    meta: dict


@dataclass(frozen=True)
class SnapshotRow:
    id: int
    conversation_id: int
    seq: int
    created_at: datetime
    payload: dict
    state: dict
    action: dict | None
    trigger: str
    undo_of: int | None
    proposal_no: int = 1


@dataclass(frozen=True)
class SavedPlanRow:
    id: int
    user_id: int
    conversation_id: int
    snapshot_id: int
    saved_at: datetime
    title: str
    deleted_at: datetime | None
    content_hash: str


@dataclass(frozen=True)
class EventRow:
    """実験データのイベント行（設計書 2026-10-18 §3.3）。"""

    id: int
    user_id: int
    conversation_id: int | None
    kind: str
    data: dict
    created_at: datetime


class Repos(Protocol):
    # --- users（利用者） ---
    async def create_user(self, login_id: str, display_name: str, lang: str) -> UserRow: ...
    async def get_user_by_login(self, login_id: str) -> UserRow | None: ...
    async def get_user(self, user_id: int) -> UserRow | None: ...
    async def set_user_lang(self, user_id: int, lang: str) -> None: ...
    async def set_user_role(self, user_id: int, role: str) -> None: ...
    async def set_roles_for_login_ids(self, login_ids: list[str], role: str) -> None: ...
    async def count_admins(self) -> int: ...
    async def list_admin_users(self) -> list[AdminUserRow]: ...

    # --- sessions（ログインのセッション） ---
    async def create_session(self, token: str, user_id: int, expires_at: datetime, is_admin: bool = False) -> SessionRow: ...
    async def get_session(self, token: str) -> SessionRow | None: ...
    async def revoke_session(self, token: str, at: datetime) -> None: ...

    # --- preferences（嗜好） ---
    async def get_preferences(self, user_id: int) -> dict | None: ...
    async def set_preferences(self, user_id: int, state: dict) -> None: ...

    # --- conversations（会話） ---
    async def create_conversation(self, user_id: int, title: str) -> ConversationRow: ...
    async def get_conversation(self, conversation_id: int) -> ConversationRow | None: ...
    async def latest_conversation(self, user_id: int) -> ConversationRow | None: ...
    async def list_conversations(self, user_id: int) -> list[ConversationRow]: ...
    async def list_conversation_items(self, user_id: int, limit: int = 50) -> list[ConversationItemRow]: ...
    async def set_conversation_title(self, conversation_id: int, title: str) -> None: ...
    async def update_conversation(self, conversation_id: int, **values: Any) -> None: ...
    async def restore_conversation(self, conversation_id: int) -> None: ...
    async def touch_conversation(self, conversation_id: int, at: datetime) -> None: ...

    # --- messages（発話） ---
    async def add_message(
        self, conversation_id: int, role: str, content: str, meta: dict
    ) -> MessageRow: ...

    async def find_message_by_client_turn_id(self, user_id: int, client_turn_id: str) -> MessageRow | None: ...
    async def delete_unanswered_user_message(self, conversation_id: int, message_id: int) -> bool: ...
    async def list_messages(self, conversation_id: int) -> list[MessageRow]: ...

    # --- snapshots（プランの履歴） ---
    async def add_snapshot(
        self,
        conversation_id: int,
        payload: dict,
        state: dict,
        action: dict | None,
        trigger: str,
        undo_of: int | None,
    ) -> SnapshotRow: ...  # seq は同じ会話の前の最大+1

    async def latest_snapshot(self, conversation_id: int) -> SnapshotRow | None: ...
    async def list_snapshots(self, conversation_id: int) -> list[SnapshotRow]: ...  # seq 昇順
    async def get_snapshot(self, snapshot_id: int) -> SnapshotRow | None: ...

    # --- saved plans（登録したプラン） ---
    async def save_plan(
        self, user_id: int, conversation_id: int, snapshot_id: int, title: str, content_hash: str
    ) -> SavedPlanRow: ...

    async def find_saved_by_hash(self, user_id: int, content_hash: str) -> SavedPlanRow | None: ...  # 削除済みを除く
    async def list_saved(self, user_id: int) -> list[SavedPlanRow]: ...  # 削除済みを除く、saved_at 降順
    async def get_saved(self, saved_id: int) -> SavedPlanRow | None: ...
    async def delete_saved(self, saved_id: int, at: datetime) -> None: ...
    async def restore_saved(self, saved_id: int) -> None: ...
    async def rename_saved(self, saved_id: int, title: str) -> None: ...

    # --- events（実験のイベント） ---
    async def add_event(
        self, user_id: int, conversation_id: int | None, kind: str, data: dict
    ) -> None: ...

    # --- settings（アプリ設定） ---
    async def get_setting(self, key: str) -> dict | None: ...
    async def set_setting(self, key: str, value: dict) -> None: ...

    # --- 実験データの書き出し ---
    async def list_users(
        self, since: datetime | None, until: datetime | None, login_ids: list[str] | None
    ) -> list[UserRow]:
        """作成日時 since 以上 until 未満・ログインIDで絞り、作成日時昇順（設計書 2026-10-18 §3.3）。"""
        ...

    async def list_events(self, user_id: int) -> list[EventRow]:
        """利用者のイベントを id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        ...

    async def list_user_snapshots(self, user_id: int) -> list[SnapshotRow]:
        """利用者の全会話のスナップショットを id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        ...

    async def list_user_saved(self, user_id: int) -> list[SavedPlanRow]:
        """利用者の登録を削除済みも含め id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        ...
