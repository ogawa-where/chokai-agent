"""Repos の PostgreSQL 実装（crud層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

1メソッド1トランザクション（async_sessionmaker.begin()）。行は repos.py の dataclass で返す
（ORM の物はこの層の外に出さない）。時刻の既定はサーバの now()。振る舞いは MemoryRepos と同じで、
tests/repo_contract.py が両方を同じ assert で確かめる（食い違いは各メソッドの docstring に書く）。
SQL は models.py の表を Core（`Model.__table__`）で組む。メソッドの並びは repos.py の Protocol と同じ。
"""
from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol, cast

from sqlalchemy import Table, delete, func, insert, literal, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.base import Executable

from app.crud.models import (
    AppSetting,
    Conversation,
    Event,
    Message,
    PlanSnapshot,
    Preference,
    SavedPlan,
    Session,
    User,
)
from app.crud.repos import (
    PLAN_NOTE_KIND,
    AdminUserRow,
    ConversationItemRow,
    ConversationRow,
    DuplicateTurn,
    EventRow,
    MessageRow,
    Role,
    SavedPlanRow,
    SessionRow,
    SnapshotRow,
    UserRow,
)

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

logger = logging.getLogger(__name__)


def _table(model: Any) -> Table:
    """ORM モデルの Table。__table__ は FromClause と型付けされ、insert/update/delete の引数に通らないため。"""
    return cast(Table, model.__table__)


_users = _table(User)
_sessions = _table(Session)
_prefs = _table(Preference)
_convs = _table(Conversation)
_messages = _table(Message)
_snapshots = _table(PlanSnapshot)
_saved = _table(SavedPlan)
_events = _table(Event)
_app_settings = _table(AppSetting)

_SEQ_CONSTRAINT = "uq_plan_snapshots_conversation_seq"
_LOGIN_CONSTRAINT = "uq_users_login_id"
_SAVED_HASH_CONSTRAINT = "uq_saved_plans_user_hash_active"
_CLIENT_TURN_CONSTRAINT = "uq_messages_client_turn"
# 同時に add_snapshot した数だけやり直しが起こりうる（毎回少なくとも1本は通る）
_SEQ_MAX_ATTEMPTS = 50


def _row[T: DataclassInstance](cls: type[T], m: RowMapping) -> T:
    return cls(**{k: m[k] for k in cls.__dataclass_fields__})


def _violates(exc: IntegrityError, constraint: str) -> bool:
    return constraint in str(exc.orig)


class _SessionSource(Protocol):
    """PgRepos が接続を得る口。普通は async_sessionmaker、transaction() の中では _JoinedSession。"""

    def begin(self) -> AbstractAsyncContextManager[AsyncSession]: ...


class _JoinedSession:
    """begin() が、開いているセッションの上に savepoint を張るだけの接続元（transaction() の中で使う）。

    PgRepos の各メソッドは `self._sm.begin()` を 1 回通るので、これを渡せばメソッドを書き換えずに
    同じトランザクションへ参加できる。失敗した文だけ savepoint まで戻り、外側のトランザクションは続けられる。
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @asynccontextmanager
    async def begin(self) -> AsyncIterator[AsyncSession]:
        async with self._session.begin_nested():
            yield self._session


class PgRepos:
    def __init__(self, sessionmaker: _SessionSource) -> None:
        self._sm = sessionmaker

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[PgRepos]:
        """ブロックの中の書き込みを 1 つのトランザクションにまとめる（例外で終われば全部戻る）。入れ子は savepoint。"""
        async with self._sm.begin() as session:
            yield PgRepos(_JoinedSession(session))

    async def _one[T: DataclassInstance](self, stmt: Executable, cls: type[T]) -> T | None:
        """1文を流して、1行（無ければ None）を cls で返す。"""
        async with self._sm.begin() as s:
            m = (await s.execute(stmt)).mappings().first()
        return None if m is None else _row(cls, m)

    async def _insert_one[T: DataclassInstance](self, stmt: Executable, cls: type[T]) -> T:
        """INSERT ... RETURNING の 1 行を cls で返す（必ず 1 行返る）。"""
        row = await self._one(stmt, cls)
        assert row is not None
        return row

    async def _all[T: DataclassInstance](self, stmt: Executable, cls: type[T]) -> list[T]:
        async with self._sm.begin() as s:
            return [_row(cls, m) for m in (await s.execute(stmt)).mappings().all()]

    async def _update_existing(self, stmt: Executable, key: int | str) -> None:
        """UPDATE ... RETURNING で1行も当たらなければ KeyError（MemoryRepos と同じ）。"""
        async with self._sm.begin() as s:
            if (await s.execute(stmt)).first() is None:
                raise KeyError(key)

    # --- users（利用者） ---
    async def create_user(self, login_id: str, display_name: str, lang: str) -> UserRow:
        """利用者を作って返す。login_id が重複していれば ValueError。"""
        stmt = (
            insert(_users)
            .values(login_id=login_id, display_name=display_name, lang=lang)
            .returning(*_users.c)
        )
        try:
            return await self._one(stmt, UserRow)
        except IntegrityError as e:
            if _violates(e, _LOGIN_CONSTRAINT):
                raise ValueError(f"login_id が重複: {login_id}") from e
            raise

    async def get_user_by_login(self, login_id: str) -> UserRow | None:
        """login_id の利用者を返す。無ければ None。"""
        return await self._one(select(_users).where(_users.c.login_id == login_id), UserRow)

    async def get_user(self, user_id: int) -> UserRow | None:
        """id の利用者を返す。無ければ None。"""
        return await self._one(select(_users).where(_users.c.id == user_id), UserRow)

    async def set_user_lang(self, user_id: int, lang: str) -> None:
        """利用者の表示言語を変える。id が無ければ KeyError。"""
        await self._update_existing(
            update(_users).where(_users.c.id == user_id).values(lang=lang).returning(_users.c.id),
            user_id,
        )

    async def set_user_role(self, user_id: int, role: Role) -> None:
        """利用者の role を変える。id が無ければ KeyError。"""
        await self._update_existing(update(_users).where(_users.c.id == user_id).values(role=role).returning(_users.c.id), user_id)

    async def set_roles_for_login_ids(self, login_ids: list[str], role: Role) -> None:
        """login_ids に当たる利用者すべての role を変える。当たらない login_id は無視する。"""
        async with self._sm.begin() as s:
            await s.execute(update(_users).where(_users.c.login_id.in_(login_ids)).values(role=role))

    async def count_admins(self) -> int:
        """role が admin の利用者の数を返す。"""
        async with self._sm.begin() as s:
            return await s.scalar(select(func.count()).select_from(_users).where(_users.c.role == "admin"))

    async def list_admin_users(self) -> list[AdminUserRow]:
        """管理画面の利用者一覧（登録の新しい順）。

        最終アクティブ = セッション作成と会話の last_at の遅いほう、会話数 = 発話のある会話の数
        （MemoryRepos と同じ定義）。
        """
        last_login = (
            select(func.max(_sessions.c.created_at))
            .where(_sessions.c.user_id == _users.c.id)
            .correlate(_users)
            .scalar_subquery()
        )
        last_talk = (
            select(func.max(_convs.c.last_at))
            .where(_convs.c.user_id == _users.c.id)
            .correlate(_users)
            .scalar_subquery()
        )
        has_messages = select(_messages.c.id).where(_messages.c.conversation_id == _convs.c.id).exists()
        conversation_count = (
            select(func.count())
            .select_from(_convs)
            .where(_convs.c.user_id == _users.c.id, has_messages)
            .correlate(_users)
            .scalar_subquery()
        )
        stmt = select(
            _users.c.id,
            _users.c.login_id,
            _users.c.display_name,
            _users.c.role,
            _users.c.created_at,
            func.greatest(last_login, last_talk).label("last_active_at"),
            conversation_count.label("conversation_count"),
        ).order_by(_users.c.created_at.desc(), _users.c.id.desc())
        return await self._all(stmt, AdminUserRow)

    # --- sessions（ログインのセッション） ---
    async def create_session(self, token: str, user_id: int, expires_at: datetime, is_admin: bool = False) -> SessionRow:
        """セッションを作って返す（expires_at は呼び出し側が決める）。"""
        stmt = (
            insert(_sessions)
            .values(token=token, user_id=user_id, expires_at=expires_at, is_admin=is_admin)
            .returning(*_sessions.c)
        )
        return await self._one(stmt, SessionRow)

    async def get_session(self, token: str) -> SessionRow | None:
        """token のセッションを返す。無ければ None（期限・失効の判定はしない）。"""
        return await self._one(select(_sessions).where(_sessions.c.token == token), SessionRow)

    async def revoke_session(self, token: str, at: datetime) -> None:
        """セッションの revoked_at を at にする。token が無ければ何もしない。"""
        async with self._sm.begin() as s:
            await s.execute(
                update(_sessions).where(_sessions.c.token == token).values(revoked_at=at)
            )

    # --- preferences（嗜好） ---
    async def get_preferences(self, user_id: int) -> dict | None:
        """利用者の嗜好の状態を返す。未保存なら None。"""
        async with self._sm.begin() as s:
            return await s.scalar(select(_prefs.c.state).where(_prefs.c.user_id == user_id))

    async def lock_preferences(self, user_id: int) -> None:
        """利用者の行を SELECT ... FOR NO KEY UPDATE でトランザクションの終わりまでロックする（transaction() の中で使う）。外部キーの確認（FOR KEY SHARE）とは衝突しない。"""
        async with self._sm.begin() as session:
            await session.execute(select(_users.c.id).where(_users.c.id == user_id).with_for_update(key_share=True))

    async def set_preferences(self, user_id: int, state: dict) -> None:
        """利用者の嗜好の状態を上書きする（未保存なら作る）。"""
        stmt = pg_insert(_prefs).values(user_id=user_id, state=state)
        stmt = stmt.on_conflict_do_update(
            index_elements=[_prefs.c.user_id],
            set_={"state": stmt.excluded.state, "updated_at": func.now()},
        )
        async with self._sm.begin() as s:
            await s.execute(stmt)

    # --- conversations（会話） ---
    async def create_conversation(self, user_id: int, title: str) -> ConversationRow:
        """空の会話を作って返す（started_at と last_at は作成時刻）。"""
        # started_at と last_at は同じ時刻（どちらもトランザクションの now()）
        stmt = insert(_convs).values(user_id=user_id, title=title).returning(*_convs.c)
        return await self._one(stmt, ConversationRow)

    async def get_conversation(self, conversation_id: int) -> ConversationRow | None:
        """id の会話を返す（削除済みも含む）。無ければ None。"""
        return await self._one(
            select(_convs).where(_convs.c.id == conversation_id), ConversationRow
        )

    async def latest_conversation(self, user_id: int) -> ConversationRow | None:
        """利用者の削除していない会話のうち last_at が最も新しいもの（同時刻は id が大きいもの）。無ければ None。"""
        stmt = (
            select(_convs)
            .where(_convs.c.user_id == user_id, _convs.c.deleted_at.is_(None))
            .order_by(_convs.c.last_at.desc(), _convs.c.id.desc())
            .limit(1)
        )
        return await self._one(stmt, ConversationRow)

    async def list_conversations(self, user_id: int) -> list[ConversationRow]:
        """利用者の会話を、削除済みも含めて id 昇順で返す。"""
        stmt = select(_convs).where(_convs.c.user_id == user_id).order_by(_convs.c.id)
        return await self._all(stmt, ConversationRow)

    async def list_conversation_items(self, user_id: int, limit: int = 50) -> list[ConversationItemRow]:
        """一覧用。発話のある削除していない会話を、固定・last_at・id の新しい順に limit 件返す。has_plan は payload.status が ok のスナップショットがあるか。"""
        has_messages = select(_messages.c.id).where(
            _messages.c.conversation_id == _convs.c.id
        ).exists()
        has_plan = select(_snapshots.c.id).where(
            _snapshots.c.conversation_id == _convs.c.id,
            _snapshots.c.payload["status"].as_string() == "ok",
        ).exists()
        stmt = (
            select(_convs.c.id, _convs.c.title, _convs.c.started_at, _convs.c.last_at,
                   has_plan.label("has_plan"), _convs.c.pinned)
            .where(_convs.c.user_id == user_id, _convs.c.deleted_at.is_(None), has_messages)
            .order_by(_convs.c.pinned.desc(), _convs.c.last_at.desc(), _convs.c.id.desc())
            .limit(limit)
        )
        return await self._all(stmt, ConversationItemRow)

    async def update_conversation(self, conversation_id: int, **values: Any) -> None:
        """削除していない会話の列を values で更新する。expected_source（title_source の候補の並び）を渡したときは、現在の title_source がその中のときだけ更新する。条件に合わなければ何もしない（id が無いときも、削除済みと同じく何もしない。無い会話の扱いは呼び出し側が先に決める）。"""
        expected = values.pop("expected_source", None)
        stmt = update(_convs).where(_convs.c.id == conversation_id, _convs.c.deleted_at.is_(None))
        if expected is not None:
            stmt = stmt.where(_convs.c.title_source.in_(expected))
        async with self._sm.begin() as session:
            await session.execute(stmt.values(**values))

    async def lock_conversation(self, conversation_id: int) -> None:
        """会話の行を SELECT ... FOR UPDATE でトランザクションの終わりまでロックする（transaction() の中で使う）。"""
        async with self._sm.begin() as session:
            await session.execute(select(_convs.c.id).where(_convs.c.id == conversation_id).with_for_update())

    async def restore_conversation(self, conversation_id: int) -> None:
        """会話の削除を取り消す（deleted_at を None に）。id が無ければ KeyError。"""
        await self._update_existing(update(_convs).where(_convs.c.id == conversation_id).values(deleted_at=None).returning(_convs.c.id), conversation_id)

    async def touch_conversation(self, conversation_id: int, at: datetime) -> None:
        """会話の last_at を at にする。id が無ければ KeyError。"""
        await self._update_existing(
            update(_convs)
            .where(_convs.c.id == conversation_id)
            .values(last_at=at)
            .returning(_convs.c.id),
            conversation_id,
        )

    # --- messages（発話） ---
    async def add_message(
        self, conversation_id: int, role: str, content: str, meta: dict
    ) -> MessageRow:
        """発話を追加して返す（meta は複製して保存する）。利用者の発話で meta に turn_scope と client_turn_id があり、同じ組の発話が保存済みなら DuplicateTurn。"""
        stmt = (
            insert(_messages)
            .values(conversation_id=conversation_id, role=role, content=content, meta=meta)
            .returning(*_messages.c)
        )
        try:
            return await self._insert_one(stmt, MessageRow)
        except IntegrityError as e:
            if _violates(e, _CLIENT_TURN_CONSTRAINT):
                raise DuplicateTurn(f"同じ発話を保存済み: {meta.get('client_turn_id')}") from e
            raise

    async def find_message_by_client_turn_id(self, user_id: int, client_turn_id: str) -> MessageRow | None:
        """利用者の会話の発話のうち meta.client_turn_id が一致する最も古いものを返す。無ければ None。"""
        # キーを bind 変数にすると部分索引 ix_messages_client_turn（meta->>'client_turn_id'）が使われない。式にリテラルで書く
        turn_id = _messages.c.meta.op("->>")(literal_column("'client_turn_id'"))
        stmt = (select(_messages).join(_convs, _messages.c.conversation_id == _convs.c.id)
                .where(_convs.c.user_id == user_id, turn_id == client_turn_id)
                .order_by(_messages.c.id).limit(1))
        return await self._one(stmt, MessageRow)

    async def find_sent_turn(self, turn_scope: str, client_turn_id: str) -> MessageRow | None:
        """利用者の発話で meta.turn_scope と meta.client_turn_id が一致するものを返す。無ければ None。"""
        # 一意索引 uq_messages_client_turn の式・条件に合わせる（キーはリテラル。bind 変数だと索引が使われない）
        scope = _messages.c.meta.op("->>")(literal_column("'turn_scope'"))
        turn_id = _messages.c.meta.op("->>")(literal_column("'client_turn_id'"))
        stmt = (select(_messages).where(_messages.c.role == "user", scope == turn_scope, turn_id == client_turn_id)
                .order_by(_messages.c.id).limit(1))
        return await self._one(stmt, MessageRow)

    async def delete_unanswered_user_message(self, conversation_id: int, message_id: int) -> bool:
        """会話の最後の 1 件が message_id の利用者の発話で、プランの案内（plan_note）でなければ消して True、それ以外は False。

        回答が付かなかったターンの質問だけを取り下げられるようにするため。回答の付いた発話や途中の発話を消すと
        やりとりの前後がずれ、plan_note は利用者の質問ではなくシステムが差し込んだ行なので対象にしない。
        MemoryRepos と同じ条件。最後の 1 件かどうかの判定と削除を 1 文で行い、並行する書き込みと競合しない。
        """
        async with self._sm.begin() as session:
            last_id = (select(_messages.c.id)
                       .where(_messages.c.conversation_id == conversation_id)
                       .order_by(_messages.c.id.desc()).limit(1).scalar_subquery())
            deleted = await session.execute(delete(_messages).where(
                _messages.c.id == last_id, _messages.c.id == message_id,
                _messages.c.conversation_id == conversation_id, _messages.c.role == "user",
                _messages.c.meta["kind"].astext.is_distinct_from(PLAN_NOTE_KIND)
            ).returning(_messages.c.id))
            return deleted.first() is not None

    async def list_messages(self, conversation_id: int) -> list[MessageRow]:
        """会話の発話を id 昇順で返す。"""
        stmt = (
            select(_messages)
            .where(_messages.c.conversation_id == conversation_id)
            .order_by(_messages.c.id)
        )
        return await self._all(stmt, MessageRow)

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
        """スナップショットを追加して返す。seq は同じ会話の前の最大+1、proposal_no は payload の proposal_no（無ければ 1）。"""
        # INSERT ... SELECT coalesce(max(seq),0)+1 を1文で。同時に書いて seq がぶつかったら
        # UNIQUE(conversation_id, seq) で片方が落ちるので、その側がやり直す（相手の commit 後の max を読む）
        next_seq = (
            select(
                literal(conversation_id).label("conversation_id"),
                (func.coalesce(func.max(_snapshots.c.seq), 0) + 1).label("seq"),
                literal(payload, _snapshots.c.payload.type).label("payload"),
                literal(state, _snapshots.c.state.type).label("state"),
                literal(action, _snapshots.c.action.type).label("action"),
                literal(trigger).label("trigger"),
                literal(payload.get("proposal_no", 1)).label("proposal_no"),
                literal(undo_of, _snapshots.c.undo_of.type).label("undo_of"),
            )
            .where(_snapshots.c.conversation_id == conversation_id)
        )
        stmt = (
            insert(_snapshots)
            .from_select(
                ["conversation_id", "seq", "payload", "state", "action", "trigger", "proposal_no", "undo_of"],
                next_seq,
            )
            .returning(*_snapshots.c)
        )
        for attempt in range(1, _SEQ_MAX_ATTEMPTS + 1):
            try:
                return await self._one(stmt, SnapshotRow)
            except IntegrityError as e:
                if not _violates(e, _SEQ_CONSTRAINT) or attempt == _SEQ_MAX_ATTEMPTS:
                    raise
                logger.debug("add_snapshot: seq が衝突（会話 %s、%d回目）", conversation_id, attempt)
                await asyncio.sleep(random.uniform(0, 0.005 * attempt))
        raise AssertionError("unreachable")

    async def latest_snapshot(self, conversation_id: int) -> SnapshotRow | None:
        """会話の seq が最大のスナップショットを返す。無ければ None。"""
        stmt = (
            select(_snapshots)
            .where(_snapshots.c.conversation_id == conversation_id)
            .order_by(_snapshots.c.seq.desc())
            .limit(1)
        )
        return await self._one(stmt, SnapshotRow)

    async def list_snapshots(self, conversation_id: int) -> list[SnapshotRow]:
        """会話のスナップショットを seq 昇順で返す。"""
        stmt = (
            select(_snapshots)
            .where(_snapshots.c.conversation_id == conversation_id)
            .order_by(_snapshots.c.seq)
        )
        return await self._all(stmt, SnapshotRow)

    async def get_snapshot(self, snapshot_id: int) -> SnapshotRow | None:
        """id のスナップショットを返す。無ければ None。"""
        return await self._one(select(_snapshots).where(_snapshots.c.id == snapshot_id), SnapshotRow)

    # --- saved plans（登録したプラン） ---
    async def save_plan(
        self, user_id: int, conversation_id: int, snapshot_id: int, title: str, content_hash: str
    ) -> SavedPlanRow:
        """プランを登録して返す。同じ利用者・同じ content_hash の削除していない登録があれば ValueError。"""
        stmt = (
            insert(_saved)
            .values(
                user_id=user_id,
                conversation_id=conversation_id,
                snapshot_id=snapshot_id,
                title=title,
                content_hash=content_hash,
            )
            .returning(*_saved.c)
        )
        try:
            return await self._one(stmt, SavedPlanRow)
        except IntegrityError as e:
            if _violates(e, _SAVED_HASH_CONSTRAINT):
                raise ValueError(f"同じ内容のプランが登録済み: {content_hash}") from e
            raise

    async def find_saved_by_hash(self, user_id: int, content_hash: str) -> SavedPlanRow | None:
        """利用者の削除していない登録のうち content_hash が一致するものを返す。無ければ None。"""
        stmt = select(_saved).where(
            _saved.c.user_id == user_id,
            _saved.c.content_hash == content_hash,
            _saved.c.deleted_at.is_(None),
        )
        return await self._one(stmt, SavedPlanRow)

    async def list_saved(self, user_id: int) -> list[SavedPlanRow]:
        """利用者の削除していない登録を、saved_at 降順（同時刻は id 降順）で返す。"""
        stmt = (
            select(_saved)
            .where(_saved.c.user_id == user_id, _saved.c.deleted_at.is_(None))
            .order_by(_saved.c.saved_at.desc(), _saved.c.id.desc())
        )
        return await self._all(stmt, SavedPlanRow)

    async def get_saved(self, saved_id: int) -> SavedPlanRow | None:
        """id の登録を返す（削除済みも含む）。無ければ None。"""
        return await self._one(select(_saved).where(_saved.c.id == saved_id), SavedPlanRow)

    async def delete_saved(self, saved_id: int, at: datetime) -> None:
        """登録を論理削除する（deleted_at を at に）。id が無ければ何もしない。"""
        async with self._sm.begin() as s:
            await s.execute(update(_saved).where(_saved.c.id == saved_id).values(deleted_at=at))

    async def restore_saved(self, saved_id: int) -> None:
        """登録の削除を取り消す（deleted_at を None に）。id が無ければ KeyError。"""
        await self._update_existing(update(_saved).where(_saved.c.id == saved_id).values(deleted_at=None).returning(_saved.c.id), saved_id)

    async def rename_saved(self, saved_id: int, title: str) -> None:
        """登録の題を変える。id が無ければ KeyError。"""
        await self._update_existing(update(_saved).where(_saved.c.id == saved_id).values(title=title).returning(_saved.c.id), saved_id)

    # --- events（実験のイベント） ---
    async def add_event(
        self, user_id: int, conversation_id: int | None, kind: str, data: dict
    ) -> None:
        """実験のイベントを 1 行足す（時刻は書き込み時）。"""
        async with self._sm.begin() as s:
            await s.execute(
                insert(_events).values(
                    user_id=user_id, conversation_id=conversation_id, kind=kind, data=data
                )
            )

    # --- settings（アプリ設定） ---
    async def get_setting(self, key: str) -> dict | None:
        """key のアプリ設定（dict）を返す。未設定なら None。"""
        async with self._sm.begin() as s:
            return await s.scalar(select(_app_settings.c.value).where(_app_settings.c.key == key))

    async def set_setting(self, key: str, value: dict) -> None:
        """key のアプリ設定を上書きする（未設定なら作る）。"""
        stmt = pg_insert(_app_settings).values(key=key, value=value)
        stmt = stmt.on_conflict_do_update(
            index_elements=[_app_settings.c.key], set_={"value": value, "updated_at": func.now()}
        )
        async with self._sm.begin() as s:
            await s.execute(stmt)

    # --- 実験データの書き出し ---
    async def list_users(
        self, since: datetime | None, until: datetime | None, login_ids: list[str] | None
    ) -> list[UserRow]:
        """作成日時 since 以上 until 未満・ログインIDで絞り、作成日時昇順（設計書 2026-10-18 §3.3）。"""
        stmt = select(_users)
        if since is not None:
            stmt = stmt.where(_users.c.created_at >= since)
        if until is not None:
            stmt = stmt.where(_users.c.created_at < until)
        if login_ids is not None:
            stmt = stmt.where(_users.c.login_id.in_(login_ids))
        return await self._all(stmt.order_by(_users.c.created_at, _users.c.id), UserRow)

    async def list_events(self, user_id: int) -> list[EventRow]:
        """利用者のイベントを id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        stmt = select(_events).where(_events.c.user_id == user_id).order_by(_events.c.id)
        return await self._all(stmt, EventRow)

    async def list_user_snapshots(self, user_id: int) -> list[SnapshotRow]:
        """利用者の全会話のスナップショットを id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        stmt = (
            select(_snapshots)
            .join(_convs, _snapshots.c.conversation_id == _convs.c.id)
            .where(_convs.c.user_id == user_id)
            .order_by(_snapshots.c.id)
        )
        return await self._all(stmt, SnapshotRow)

    async def list_user_saved(self, user_id: int) -> list[SavedPlanRow]:
        """利用者の登録を削除済みも含め id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        stmt = select(_saved).where(_saved.c.user_id == user_id).order_by(_saved.c.id)
        return await self._all(stmt, SavedPlanRow)
