"""Repos の in-memory 実装（テスト・DB なしの起動用）。

dict と連番で持つ。プロセスを閉じると消える。期限切れの判定はここではしない（セッションは持つだけ）。
PgRepos と同じく、login_id の重複と削除していない登録の内容（ハッシュ）の重複は ValueError、
返す dict（meta・payload・state・action）は毎回の複製。
外部キー（利用者・会話・スナップショットの存在）、sessions の token の重複、
CHECK 制約（role・title_source・trigger・proposal_no）も PgRepos と同じ種類（sqlalchemy の IntegrityError）で失敗させる。
メソッドの並びは repos.py の Protocol と同じ。
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, NoReturn, cast, get_args

from sqlalchemy.exc import IntegrityError

from app.core.clock import utcnow as _now  # テストが app.crud.repos_memory._now を差し替える
from app.crud.repos import (
    PLAN_NOTE_KIND,
    AdminUserRow,
    ConversationItemRow,
    ConversationRow,
    DuplicateTurn,
    EventRow,
    MessageRow,
    Repos,
    Role,
    SavedPlanRow,
    SessionRow,
    SnapshotRow,
    UserRow,
)

TITLE_SOURCES = ("temporary", "answer", "plan", "manual")  # ck_conversations_title_source_valid と同じ


def _foreign_key_violation(constraint: str) -> NoReturn:
    """PgRepos が参照先の無い id で出す IntegrityError と同じ種類の失敗（制約名は models.py の規則どおり）。"""
    raise IntegrityError(
        "(memory)", None, Exception(f'insert or update violates foreign key constraint "{constraint}"')
    )


def _check_violation(table: str, constraint: str) -> NoReturn:
    """PgRepos が CHECK 制約（alembic 0005）に違反する値で出す IntegrityError と同じ種類の失敗。"""
    raise IntegrityError(
        "(memory)", None, Exception(f'new row for relation "{table}" violates check constraint "{constraint}"')
    )


def _meta_text(meta: dict, key: str) -> str | None:
    """PostgreSQL の meta->>'key' と同じ文字列（文字列はそのまま、数値などは JSON の表記、無い・null は None）。"""
    value = meta.get(key)
    if value is None:
        return None
    return value if isinstance(value, str) else json.dumps(value)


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


class _MemoryTx:
    """transaction() が渡す tx。MemoryRepos の公開メソッドをそのまま呼ぶが、外側の repos 経由の呼び出しとは区別される。"""

    def __init__(self, repos: MemoryRepos) -> None:
        self._repos = repos

    def __getattr__(self, name: str) -> Any:
        method: Any = object.__getattribute__(self._repos, name)
        if name == "transaction" or not callable(method):
            return method
        target = cast("Callable[..., Awaitable[Any]]", method)

        async def call(*args: Any, **kwargs: Any) -> Any:
            self._repos._via_tx += 1
            try:
                return await target(*args, **kwargs)
            finally:
                self._repos._via_tx -= 1

        return call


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
        self._tx_owners: list[asyncio.Task | None] = []  # 開いている transaction() を使っているタスク
        self._via_tx = 0  # tx 経由の呼び出しの最中は 0 でない

    def __getattribute__(self, name: str) -> Any:
        """transaction() のブロックの中で、外側の repos（self）を直接使ったら失敗させる。

        PgRepos ではブロックの外側の repos は別の接続になり、書き込みがトランザクションの外に出る。MemoryRepos でも
        同じ誤りに気づけるようにする。ブロックの中のタスクが、tx を通さず self の公開メソッドを呼ぶと RuntimeError。
        """
        value = object.__getattribute__(self, name)
        if not name.startswith("_") and name != "transaction" and callable(value):
            owners = object.__getattribute__(self, "_tx_owners")
            if owners and asyncio.current_task() in owners and not object.__getattribute__(self, "_via_tx"):
                raise RuntimeError(f"transaction() の中で外側の repos.{name} を呼んだ（tx を使う）")
        return value

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[Repos]:
        """ブロックが例外で終わったら、中の書き込みを元に戻す（連番の id は PostgreSQL と同じく戻さない）。

        ブロックには self そのものではなく _MemoryTx を渡す（外側の repos の誤用を __getattribute__ が検出する）。
        """
        saved = (
            dict(self._users),
            dict(self._sessions),
            dict(self._prefs),
            dict(self._convs),
            dict(self._messages),
            dict(self._snapshots),
            dict(self._saved),
            list(self._events),
            dict(self._settings),
        )
        self._tx_owners.append(asyncio.current_task())
        try:
            yield cast("Repos", _MemoryTx(self))
        # 失敗でも取り消しでも保存前の状態へ戻すため、広く捕まえて再送出する
        except BaseException:
            (
                self._users,
                self._sessions,
                self._prefs,
                self._convs,
                self._messages,
                self._snapshots,
                self._saved,
                self._events,
                self._settings,
            ) = saved
            raise
        finally:
            self._tx_owners.pop()

    def _id(self, kind: str) -> int:
        self._next[kind] = self._next.get(kind, 0) + 1
        return self._next[kind]

    async def create_user(self, login_id: str, display_name: str, lang: str) -> UserRow:
        """利用者を作って返す。login_id が重複していれば ValueError。"""
        if await self.get_user_by_login(login_id) is not None:
            raise ValueError(f"login_id が重複: {login_id}")
        row = UserRow(self._id("user"), login_id, display_name, lang, _now())
        self._users[row.id] = row
        return row

    async def get_user_by_login(self, login_id: str) -> UserRow | None:
        """login_id の利用者を返す。無ければ None。"""
        return next((u for u in self._users.values() if u.login_id == login_id), None)

    async def get_user(self, user_id: int) -> UserRow | None:
        """id の利用者を返す。無ければ None。"""
        return self._users.get(user_id)

    async def set_user_lang(self, user_id: int, lang: str) -> None:
        """利用者の表示言語を変える。id が無ければ KeyError。"""
        self._users[user_id] = dataclasses.replace(self._users[user_id], lang=lang)

    async def set_user_role(self, user_id: int, role: Role) -> None:
        """利用者の role を変える。id が無ければ KeyError。admin・member 以外なら IntegrityError（ck_users_role_valid）。"""
        user = self._users[user_id]
        if role not in get_args(Role):
            _check_violation("users", "ck_users_role_valid")
        self._users[user_id] = dataclasses.replace(user, role=role)

    async def set_roles_for_login_ids(self, login_ids: list[str], role: Role) -> None:
        """login_ids に当たる利用者すべての role を変える。当たらない login_id は無視する。"""
        for user in list(self._users.values()):
            if user.login_id in login_ids:
                await self.set_user_role(user.id, role)

    async def count_admins(self) -> int:
        """role が admin の利用者の数を返す。"""
        return sum(u.role == "admin" for u in self._users.values())

    async def list_admin_users(self) -> list[AdminUserRow]:
        """管理画面用の利用者一覧を、登録の新しい順（同時刻は id 降順）で返す。最終アクティブと、発話のある会話の数つき。"""
        rows = []
        for u in sorted(self._users.values(), key=lambda u: (u.created_at, u.id), reverse=True):
            convs = [c for c in self._convs.values() if c.user_id == u.id]
            times = [c.last_at for c in convs] + [s.created_at for s in self._sessions.values() if s.user_id == u.id]
            count = sum(any(m.conversation_id == c.id for m in self._messages.values()) for c in convs)
            rows.append(
                AdminUserRow(u.id, u.login_id, u.display_name, u.role, u.created_at, max(times, default=None), count)
            )
        return rows

    async def create_session(
        self, token: str, user_id: int, expires_at: datetime, is_admin: bool = False
    ) -> SessionRow:
        """セッションを作って返す（expires_at は呼び出し側が決める）。同じ token があれば、利用者が無ければ IntegrityError（PgRepos と同じ）。"""
        if user_id not in self._users:
            _foreign_key_violation("sessions_user_id_fkey")
        if token in self._sessions:
            raise IntegrityError(
                "(memory)", None, Exception('duplicate key value violates unique constraint "sessions_pkey"')
            )
        row = SessionRow(token, user_id, _now(), expires_at, None, is_admin)
        self._sessions[token] = row
        return row

    async def get_session(self, token: str) -> SessionRow | None:
        """token のセッションを返す。無ければ None（期限・失効の判定はしない）。"""
        return self._sessions.get(token)

    async def revoke_session(self, token: str, at: datetime) -> None:
        """セッションの revoked_at を at にする。token が無ければ何もしない。"""
        if token in self._sessions:
            self._sessions[token] = dataclasses.replace(self._sessions[token], revoked_at=at)

    async def get_preferences(self, user_id: int) -> dict | None:
        """利用者の嗜好の状態を返す。未保存なら None。"""
        state = self._prefs.get(user_id)
        return None if state is None else copy.deepcopy(state)

    async def lock_preferences(self, user_id: int) -> None:
        """何もしない（lock_conversation と同じ。単一のイベントループで、読みから書きの間に割り込まれない）。"""

    async def set_preferences(self, user_id: int, state: dict) -> None:
        """利用者の嗜好の状態を上書きする（未保存なら作る）。利用者が無ければ IntegrityError。"""
        if user_id not in self._users:
            _foreign_key_violation("preferences_user_id_fkey")
        self._prefs[user_id] = copy.deepcopy(state)

    async def create_conversation(self, user_id: int, title: str) -> ConversationRow:
        """空の会話を作って返す（started_at と last_at は作成時刻）。利用者が無ければ IntegrityError。"""
        if user_id not in self._users:
            _foreign_key_violation("conversations_user_id_fkey")
        now = _now()
        row = ConversationRow(self._id("conv"), user_id, now, now, title)
        self._convs[row.id] = row
        return row

    async def get_conversation(self, conversation_id: int) -> ConversationRow | None:
        """id の会話を返す（削除済みも含む）。無ければ None。"""
        return self._convs.get(conversation_id)

    async def latest_conversation(self, user_id: int) -> ConversationRow | None:
        """利用者の削除していない会話のうち last_at が最も新しいもの（同時刻は id が大きいもの）。無ければ None。"""
        mine = [c for c in await self.list_conversations(user_id) if c.deleted_at is None]
        return max(mine, key=lambda c: (c.last_at, c.id), default=None)

    async def list_conversations(self, user_id: int) -> list[ConversationRow]:
        """利用者の会話を、削除済みも含めて id 昇順で返す。"""
        return sorted((c for c in self._convs.values() if c.user_id == user_id), key=lambda c: c.id)

    async def list_conversation_items(self, user_id: int, limit: int = 50) -> list[ConversationItemRow]:
        """一覧用。発話のある削除していない会話を、固定・last_at・id の新しい順に limit 件返す。has_plan は payload.status が ok のスナップショットがあるか。"""
        with_messages = {m.conversation_id for m in self._messages.values()}
        with_plans = {s.conversation_id for s in self._snapshots.values() if s.payload.get("status") == "ok"}
        rows = sorted(
            (
                c
                for c in self._convs.values()
                if c.user_id == user_id and c.deleted_at is None and c.id in with_messages
            ),
            key=lambda c: (c.pinned, c.last_at, c.id),
            reverse=True,
        )
        return [
            ConversationItemRow(c.id, c.title, c.started_at, c.last_at, c.id in with_plans, c.pinned)
            for c in rows[:limit]
        ]

    async def update_conversation(self, conversation_id: int, **values: Any) -> None:
        """削除していない会話の列を values で更新する。expected_source（title_source の候補の並び）を渡したときは、現在の title_source がその中のときだけ更新する。
        条件に合わなければ何もしない（id が無いときも、削除済みと同じく何もしない）。"""
        expected = values.pop("expected_source", None)
        row = self._convs.get(conversation_id)
        if row is not None and row.deleted_at is None and (expected is None or row.title_source in expected):
            if "title_source" in values and values["title_source"] not in TITLE_SOURCES:
                _check_violation("conversations", "ck_conversations_title_source_valid")
            self._convs[conversation_id] = dataclasses.replace(row, **values)

    async def lock_conversation(self, conversation_id: int) -> None:
        """何もしない。単一のイベントループで、履歴の読みから書きの間に await で割り込まれないので、PgRepos のようなロックは要らない。"""

    async def restore_conversation(self, conversation_id: int) -> None:
        """会話の削除を取り消す（deleted_at を None に）。id が無ければ KeyError。"""
        self._convs[conversation_id] = dataclasses.replace(self._convs[conversation_id], deleted_at=None)

    async def touch_conversation(self, conversation_id: int, at: datetime) -> None:
        """会話の last_at を at にする。id が無ければ KeyError。"""
        self._convs[conversation_id] = dataclasses.replace(self._convs[conversation_id], last_at=at)

    async def add_message(self, conversation_id: int, role: str, content: str, meta: dict) -> MessageRow:
        """発話を追加して返す（meta は複製して保存する）。利用者の発話で meta に turn_scope と client_turn_id があり、同じ組の発話が保存済みなら DuplicateTurn。
        会話が無ければ IntegrityError。"""
        if conversation_id not in self._convs:
            _foreign_key_violation("messages_conversation_id_fkey")
        if role not in ("user", "assistant"):
            _check_violation("messages", "ck_messages_role_valid")
        turn = (_meta_text(meta, "turn_scope"), _meta_text(meta, "client_turn_id"))
        if (
            role == "user"
            and None not in turn
            and any(
                m.role == "user" and (_meta_text(m.meta, "turn_scope"), _meta_text(m.meta, "client_turn_id")) == turn
                for m in self._messages.values()
            )
        ):
            raise DuplicateTurn(f"同じ発話を保存済み: {turn[1]}")
        row = MessageRow(self._id("msg"), conversation_id, role, content, _now(), copy.deepcopy(meta))
        self._messages[row.id] = row
        return _msg_out(row)

    async def find_message_by_client_turn_id(self, user_id: int, client_turn_id: str) -> MessageRow | None:
        """利用者の会話の発話のうち meta.client_turn_id が一致する最も古いものを返す。無ければ None。"""
        for msg in sorted(self._messages.values(), key=lambda m: m.id):
            conv = self._convs.get(msg.conversation_id)
            if (
                conv is not None
                and conv.user_id == user_id
                and _meta_text(msg.meta, "client_turn_id") == client_turn_id
            ):
                return _msg_out(msg)
        return None

    async def find_sent_turn(self, turn_scope: str, client_turn_id: str) -> MessageRow | None:
        """利用者の発話で meta.turn_scope と meta.client_turn_id が一致するものを返す。無ければ None。"""
        for msg in sorted(self._messages.values(), key=lambda m: m.id):
            if (
                msg.role == "user"
                and _meta_text(msg.meta, "turn_scope") == turn_scope
                and _meta_text(msg.meta, "client_turn_id") == client_turn_id
            ):
                return _msg_out(msg)
        return None

    async def delete_unanswered_user_message(self, conversation_id: int, message_id: int) -> bool:
        """会話の最後の 1 件が message_id の利用者の発話で、プランの案内（plan_note）でなければ消して True、それ以外は False。

        回答が付かなかったターンの質問だけを取り下げられるようにするため。PgRepos と同じ条件
        （理由は repos_pg.py の同名メソッド）。
        """
        last = max(
            (m for m in self._messages.values() if m.conversation_id == conversation_id),
            key=lambda m: m.id,
            default=None,
        )
        if last is None or last.id != message_id or last.role != "user" or last.meta.get("kind") == PLAN_NOTE_KIND:
            return False
        del self._messages[last.id]
        return True

    async def list_messages(self, conversation_id: int) -> list[MessageRow]:
        """会話の発話を id 昇順で返す。"""
        return [
            _msg_out(m)
            for m in sorted(
                (m for m in self._messages.values() if m.conversation_id == conversation_id),
                key=lambda m: m.id,
            )
        ]

    async def add_snapshot(
        self,
        conversation_id: int,
        payload: dict,
        state: dict,
        action: dict | None,
        trigger: str,
        undo_of: int | None,
    ) -> SnapshotRow:
        """スナップショットを追加して返す。seq は同じ会話の前の最大+1、proposal_no は payload の proposal_no（無ければ 1）。
        会話・undo_of のスナップショットが無ければ IntegrityError。"""
        if conversation_id not in self._convs:
            _foreign_key_violation("plan_snapshots_conversation_id_fkey")
        if undo_of is not None and undo_of not in self._snapshots:
            _foreign_key_violation("plan_snapshots_undo_of_fkey")
        if trigger not in ("chat", "plan", "undo"):
            _check_violation("plan_snapshots", "ck_plan_snapshots_trigger_valid")
        if payload.get("proposal_no", 1) < 1:
            _check_violation("plan_snapshots", "ck_plan_snapshots_proposal_no_positive")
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
        """会話の seq が最大のスナップショットを返す。無ければ None。"""
        rows = await self.list_snapshots(conversation_id)
        return rows[-1] if rows else None

    async def list_snapshots(self, conversation_id: int) -> list[SnapshotRow]:
        """会話のスナップショットを seq 昇順で返す。"""
        return [
            _snap_out(s)
            for s in sorted(
                (s for s in self._snapshots.values() if s.conversation_id == conversation_id),
                key=lambda s: s.seq,
            )
        ]

    async def get_snapshot(self, snapshot_id: int) -> SnapshotRow | None:
        """id のスナップショットを返す。無ければ None。"""
        row = self._snapshots.get(snapshot_id)
        return None if row is None else _snap_out(row)

    async def save_plan(
        self, user_id: int, conversation_id: int, snapshot_id: int, title: str, content_hash: str
    ) -> SavedPlanRow:
        """プランを登録して返す。同じ利用者・同じ content_hash の削除していない登録があれば ValueError。利用者・会話・スナップショットが無ければ IntegrityError。"""
        if user_id not in self._users:
            _foreign_key_violation("saved_plans_user_id_fkey")
        if conversation_id not in self._convs:
            _foreign_key_violation("saved_plans_conversation_id_fkey")
        if snapshot_id not in self._snapshots:
            _foreign_key_violation("saved_plans_snapshot_id_fkey")
        if await self.find_saved_by_hash(user_id, content_hash) is not None:
            raise ValueError(f"同じ内容のプランが登録済み: {content_hash}")
        row = SavedPlanRow(
            self._id("saved"),
            user_id,
            conversation_id,
            snapshot_id,
            _now(),
            title,
            None,
            content_hash,
        )
        self._saved[row.id] = row
        return row

    async def find_saved_by_hash(self, user_id: int, content_hash: str) -> SavedPlanRow | None:
        """利用者の削除していない登録のうち content_hash が一致するものを返す。無ければ None。"""
        return next(
            (
                p
                for p in self._saved.values()
                if p.user_id == user_id and p.content_hash == content_hash and p.deleted_at is None
            ),
            None,
        )

    async def list_saved(self, user_id: int) -> list[SavedPlanRow]:
        """利用者の削除していない登録を、saved_at 降順（同時刻は id 降順）で返す。"""
        return sorted(
            (p for p in self._saved.values() if p.user_id == user_id and p.deleted_at is None),
            key=lambda p: (p.saved_at, p.id),
            reverse=True,
        )

    async def get_saved(self, saved_id: int) -> SavedPlanRow | None:
        """id の登録を返す（削除済みも含む）。無ければ None。"""
        return self._saved.get(saved_id)

    async def delete_saved(self, saved_id: int, at: datetime) -> None:
        """登録を論理削除する（deleted_at を at に）。id が無ければ何もしない。"""
        if saved_id in self._saved:
            self._saved[saved_id] = dataclasses.replace(self._saved[saved_id], deleted_at=at)

    async def restore_saved(self, saved_id: int) -> None:
        """登録の削除を取り消す（deleted_at を None に）。id が無ければ KeyError。"""
        self._saved[saved_id] = dataclasses.replace(self._saved[saved_id], deleted_at=None)

    async def rename_saved(self, saved_id: int, title: str) -> None:
        """登録の題を変える。id が無ければ KeyError。"""
        self._saved[saved_id] = dataclasses.replace(self._saved[saved_id], title=title)

    async def add_event(self, user_id: int, conversation_id: int | None, kind: str, data: dict) -> None:
        """実験のイベントを 1 行足す（時刻は書き込み時）。利用者・会話が無ければ IntegrityError。"""
        if user_id not in self._users:
            _foreign_key_violation("events_user_id_fkey")
        if conversation_id is not None and conversation_id not in self._convs:
            _foreign_key_violation("events_conversation_id_fkey")
        self._events.append(EventRow(self._id("event"), user_id, conversation_id, kind, copy.deepcopy(data), _now()))

    async def get_setting(self, key: str) -> dict | None:
        """key のアプリ設定（dict）を返す。未設定なら None。"""
        return copy.deepcopy(self._settings.get(key))

    async def set_setting(self, key: str, value: dict) -> None:
        """key のアプリ設定を上書きする（未設定なら作る）。"""
        self._settings[key] = copy.deepcopy(value)

    async def list_users(
        self, since: datetime | None, until: datetime | None, login_ids: list[str] | None
    ) -> list[UserRow]:
        """作成日時 since 以上 until 未満・ログインIDで絞り、作成日時昇順。"""
        return sorted(
            (
                u
                for u in self._users.values()
                if (since is None or u.created_at >= since)
                and (until is None or u.created_at < until)
                and (login_ids is None or u.login_id in login_ids)
            ),
            key=lambda u: (u.created_at, u.id),
        )

    async def list_events(self, user_id: int) -> list[EventRow]:
        """利用者のイベントを id 昇順で複製して返す。"""
        return [
            dataclasses.replace(e, data=copy.deepcopy(e.data))
            for e in sorted(self._events, key=lambda e: e.id)
            if e.user_id == user_id
        ]

    async def list_user_snapshots(self, user_id: int) -> list[SnapshotRow]:
        """利用者の全会話のスナップショットを id 昇順で返す。"""
        conv_ids = {c.id for c in self._convs.values() if c.user_id == user_id}
        return [
            _snap_out(s) for s in sorted(self._snapshots.values(), key=lambda s: s.id) if s.conversation_id in conv_ids
        ]

    async def list_user_saved(self, user_id: int) -> list[SavedPlanRow]:
        """利用者の登録を削除済みも含め id 昇順で返す。"""
        return sorted(
            (p for p in self._saved.values() if p.user_id == user_id),
            key=lambda p: p.id,
        )
