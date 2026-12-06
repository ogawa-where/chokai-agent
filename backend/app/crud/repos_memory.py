"""Repos の in-memory 実装（テスト・DB なしの起動用。docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

dict と連番で持つ。プロセスを閉じると消える。期限切れの判定はここではしない（セッションは持つだけ）。
PgRepos と同じく、login_id の重複と削除していない登録の内容（ハッシュ）の重複は ValueError、返す dict（meta・payload・state・action）は毎回の複製。
"""
from __future__ import annotations

import copy
import dataclasses
from datetime import UTC, datetime
from typing import Any

from app.crud.repos import (
    PLAN_NOTE_KIND,
    AdminUserRow,
    ConversationItemRow,
    ConversationRow,
    EventRow,
    MessageRow,
    SavedPlanRow,
    SessionRow,
    SnapshotRow,
    UserRow,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _msg_out(row: MessageRow) -> MessageRow:
    """保存した dict を呼び出し側に渡さない（書き換えられても保存側が変わらないように）。"""
    return dataclasses.replace(row, meta=copy.deepcopy(row.meta))


def _snap_out(row: SnapshotRow) -> SnapshotRow:
    return dataclasses.replace(
        row,
        payload=copy.deepcopy(row.payload),
        state=copy.deepcopy(row.state),
        action=copy.deepcopy(row.action),
    )


class MemoryRepos:
    def __init__(self) -> None:
        self._users: dict[int, UserRow] = {}
        self._sessions: dict[str, SessionRow] = {}
        self._prefs: dict[int, dict] = {}
        self._convs: dict[int, ConversationRow] = {}
        self._messages: dict[int, MessageRow] = {}
        self._snapshots: dict[int, SnapshotRow] = {}
        self._saved: dict[int, SavedPlanRow] = {}
        self._events: list[EventRow] = []
        self._settings: dict[str, dict] = {}
        self._next: dict[str, int] = {}

    def _id(self, kind: str) -> int:
        self._next[kind] = self._next.get(kind, 0) + 1
        return self._next[kind]

    # --- users（利用者） ---
    async def create_user(self, login_id: str, display_name: str, lang: str) -> UserRow:
        if await self.get_user_by_login(login_id) is not None:
            raise ValueError(f"login_id が重複: {login_id}")
        row = UserRow(self._id("user"), login_id, display_name, lang, _now())
        self._users[row.id] = row
        return row

    async def get_user_by_login(self, login_id: str) -> UserRow | None:
        return next((u for u in self._users.values() if u.login_id == login_id), None)

    async def get_user(self, user_id: int) -> UserRow | None:
        return self._users.get(user_id)

    async def set_user_lang(self, user_id: int, lang: str) -> None:
        self._users[user_id] = dataclasses.replace(self._users[user_id], lang=lang)

    async def set_user_role(self, user_id: int, role: str) -> None:
        self._users[user_id] = dataclasses.replace(self._users[user_id], role=role)

    async def set_roles_for_login_ids(self, login_ids: list[str], role: str) -> None:
        for user in list(self._users.values()):
            if user.login_id in login_ids:
                await self.set_user_role(user.id, role)

    async def count_admins(self) -> int:
        return sum(u.role == "admin" for u in self._users.values())

    async def list_admin_users(self) -> list[AdminUserRow]:
        rows = []
        for u in sorted(self._users.values(), key=lambda u: (u.created_at, u.id), reverse=True):
            convs = [c for c in self._convs.values() if c.user_id == u.id]
            times = [c.last_at for c in convs] + [s.created_at for s in self._sessions.values() if s.user_id == u.id]
            count = sum(any(m.conversation_id == c.id for m in self._messages.values()) for c in convs)
            rows.append(AdminUserRow(u.id, u.login_id, u.display_name, u.role, u.created_at, max(times, default=None), count))
        return rows

    # --- sessions（ログインのセッション） ---
    async def create_session(self, token: str, user_id: int, expires_at: datetime, is_admin: bool = False) -> SessionRow:
        row = SessionRow(token, user_id, _now(), expires_at, None, is_admin)
        self._sessions[token] = row
        return row

    async def get_session(self, token: str) -> SessionRow | None:
        return self._sessions.get(token)

    async def revoke_session(self, token: str, at: datetime) -> None:
        if token in self._sessions:
            self._sessions[token] = dataclasses.replace(self._sessions[token], revoked_at=at)

    # --- preferences（嗜好） ---
    async def get_preferences(self, user_id: int) -> dict | None:
        state = self._prefs.get(user_id)
        return None if state is None else copy.deepcopy(state)

    async def set_preferences(self, user_id: int, state: dict) -> None:
        self._prefs[user_id] = copy.deepcopy(state)

    # --- conversations（会話） ---
    async def create_conversation(self, user_id: int, title: str) -> ConversationRow:
        now = _now()
        row = ConversationRow(self._id("conv"), user_id, now, now, title)
        self._convs[row.id] = row
        return row

    async def get_conversation(self, conversation_id: int) -> ConversationRow | None:
        return self._convs.get(conversation_id)

    async def latest_conversation(self, user_id: int) -> ConversationRow | None:
        mine = [c for c in await self.list_conversations(user_id) if c.deleted_at is None]
        return max(mine, key=lambda c: (c.last_at, c.id), default=None)

    async def list_conversations(self, user_id: int) -> list[ConversationRow]:
        return sorted(
            (c for c in self._convs.values() if c.user_id == user_id), key=lambda c: c.id
        )

    async def list_conversation_items(self, user_id: int, limit: int = 50) -> list[ConversationItemRow]:
        with_messages = {m.conversation_id for m in self._messages.values()}
        with_plans = {
            s.conversation_id for s in self._snapshots.values()
            if s.payload.get("status") == "ok"
        }
        rows = sorted(
            (c for c in self._convs.values() if c.user_id == user_id and c.deleted_at is None and c.id in with_messages),
            key=lambda c: (c.pinned, c.last_at, c.id), reverse=True,
        )
        return [
            ConversationItemRow(c.id, c.title, c.started_at, c.last_at, c.id in with_plans, c.pinned)
            for c in rows[:limit]
        ]

    async def set_conversation_title(self, conversation_id: int, title: str) -> None:
        self._convs[conversation_id] = dataclasses.replace(
            self._convs[conversation_id], title=title
        )

    async def update_conversation(self, conversation_id: int, **values: Any) -> None:
        expected = values.pop("expected_source", None)
        row = self._convs[conversation_id]
        if row.deleted_at is None and (expected is None or row.title_source in expected):
            self._convs[conversation_id] = dataclasses.replace(row, **values)

    async def restore_conversation(self, conversation_id: int) -> None:
        self._convs[conversation_id] = dataclasses.replace(self._convs[conversation_id], deleted_at=None)

    async def touch_conversation(self, conversation_id: int, at: datetime) -> None:
        self._convs[conversation_id] = dataclasses.replace(
            self._convs[conversation_id], last_at=at
        )

    # --- messages（発話） ---
    async def add_message(
        self, conversation_id: int, role: str, content: str, meta: dict
    ) -> MessageRow:
        row = MessageRow(
            self._id("msg"), conversation_id, role, content, _now(), copy.deepcopy(meta)
        )
        self._messages[row.id] = row
        return _msg_out(row)

    async def find_message_by_client_turn_id(self, user_id: int, client_turn_id: str) -> MessageRow | None:
        for msg in sorted(self._messages.values(), key=lambda m: m.id):
            conv = self._convs.get(msg.conversation_id)
            if conv is not None and conv.user_id == user_id and msg.meta.get("client_turn_id") == client_turn_id:
                return _msg_out(msg)
        return None

    async def delete_unanswered_user_message(self, conversation_id: int, message_id: int) -> bool:
        """会話の最後の 1 件が message_id の利用者の発話で、プランの案内（plan_note）でなければ消して True、それ以外は False。

        回答が付かなかったターンの質問だけを取り下げられるようにするため。PgRepos と同じ条件
        （理由は repos_pg.py の同名メソッド）。
        """
        last = max((m for m in self._messages.values() if m.conversation_id == conversation_id),
                   key=lambda m: m.id, default=None)
        if (last is None or last.id != message_id or last.role != "user"
                or last.meta.get("kind") == PLAN_NOTE_KIND):
            return False
        del self._messages[last.id]
        return True

    async def list_messages(self, conversation_id: int) -> list[MessageRow]:
        return [
            _msg_out(m)
            for m in sorted(
                (m for m in self._messages.values() if m.conversation_id == conversation_id),
                key=lambda m: m.id,
            )
        ]

    # --- snapshots（プランの履歴） ---
    async def add_snapshot(
        self,
        conversation_id: int,
        payload: dict,
        state: dict,
        action: dict | None,
        trigger: str,
        undo_of: int | None,
    ) -> SnapshotRow:
        last = await self.latest_snapshot(conversation_id)
        row = SnapshotRow(
            self._id("snap"),
            conversation_id,
            (last.seq if last else 0) + 1,
            _now(),
            copy.deepcopy(payload),
            copy.deepcopy(state),
            copy.deepcopy(action),
            trigger,
            undo_of,
            payload.get("proposal_no", 1),
        )
        self._snapshots[row.id] = row
        return _snap_out(row)

    async def latest_snapshot(self, conversation_id: int) -> SnapshotRow | None:
        rows = await self.list_snapshots(conversation_id)
        return rows[-1] if rows else None

    async def list_snapshots(self, conversation_id: int) -> list[SnapshotRow]:
        return [
            _snap_out(s)
            for s in sorted(
                (s for s in self._snapshots.values() if s.conversation_id == conversation_id),
                key=lambda s: s.seq,
            )
        ]

    async def get_snapshot(self, snapshot_id: int) -> SnapshotRow | None:
        row = self._snapshots.get(snapshot_id)
        return None if row is None else _snap_out(row)

    # --- saved plans（登録したプラン） ---
    async def save_plan(
        self, user_id: int, conversation_id: int, snapshot_id: int, title: str, content_hash: str
    ) -> SavedPlanRow:
        if await self.find_saved_by_hash(user_id, content_hash) is not None:
            raise ValueError(f"同じ内容のプランが登録済み: {content_hash}")
        row = SavedPlanRow(
            self._id("saved"), user_id, conversation_id, snapshot_id, _now(), title, None,
            content_hash,
        )
        self._saved[row.id] = row
        return row

    async def find_saved_by_hash(self, user_id: int, content_hash: str) -> SavedPlanRow | None:
        return next(
            (
                p
                for p in self._saved.values()
                if p.user_id == user_id
                and p.content_hash == content_hash
                and p.deleted_at is None
            ),
            None,
        )

    async def list_saved(self, user_id: int) -> list[SavedPlanRow]:
        return sorted(
            (p for p in self._saved.values() if p.user_id == user_id and p.deleted_at is None),
            key=lambda p: (p.saved_at, p.id),
            reverse=True,
        )

    async def get_saved(self, saved_id: int) -> SavedPlanRow | None:
        return self._saved.get(saved_id)

    async def delete_saved(self, saved_id: int, at: datetime) -> None:
        if saved_id in self._saved:
            self._saved[saved_id] = dataclasses.replace(self._saved[saved_id], deleted_at=at)

    async def restore_saved(self, saved_id: int) -> None:
        self._saved[saved_id] = dataclasses.replace(self._saved[saved_id], deleted_at=None)

    async def rename_saved(self, saved_id: int, title: str) -> None:
        self._saved[saved_id] = dataclasses.replace(self._saved[saved_id], title=title)

    # --- events（実験のイベント） ---
    async def add_event(
        self, user_id: int, conversation_id: int | None, kind: str, data: dict
    ) -> None:
        self._events.append(
            EventRow(
                self._id("event"), user_id, conversation_id, kind, copy.deepcopy(data), _now()
            )
        )

    # --- settings（アプリ設定） ---
    async def get_setting(self, key: str) -> dict | None:
        return copy.deepcopy(self._settings.get(key))

    async def set_setting(self, key: str, value: dict) -> None:
        self._settings[key] = copy.deepcopy(value)

    # --- 実験データの書き出し ---
    async def list_users(
        self, since: datetime | None, until: datetime | None, login_ids: list[str] | None
    ) -> list[UserRow]:
        """作成日時 since 以上 until 未満・ログインIDで絞り、作成日時昇順（設計書 2026-10-18 §3.3）。"""
        return sorted(
            (
                u for u in self._users.values()
                if (since is None or u.created_at >= since)
                and (until is None or u.created_at < until)
                and (login_ids is None or u.login_id in login_ids)
            ),
            key=lambda u: (u.created_at, u.id),
        )

    async def list_events(self, user_id: int) -> list[EventRow]:
        """利用者のイベントを id 昇順で複製して返す（設計書 2026-10-18 §3.3）。"""
        return [
            dataclasses.replace(e, data=copy.deepcopy(e.data))
            for e in sorted(self._events, key=lambda e: e.id)
            if e.user_id == user_id
        ]

    async def list_user_snapshots(self, user_id: int) -> list[SnapshotRow]:
        """利用者の全会話のスナップショットを id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        conv_ids = {c.id for c in self._convs.values() if c.user_id == user_id}
        return [
            _snap_out(s)
            for s in sorted(self._snapshots.values(), key=lambda s: s.id)
            if s.conversation_id in conv_ids
        ]

    async def list_user_saved(self, user_id: int) -> list[SavedPlanRow]:
        """利用者の登録を削除済みも含め id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        return sorted(
            (p for p in self._saved.values() if p.user_id == user_id),
            key=lambda p: p.id,
        )
