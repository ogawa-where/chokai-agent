"""永続化の表（crud層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

表: users・sessions・preferences・conversations・messages・plan_snapshots・saved_plans・events・app_settings。
列は設計書 §4.2 の表に、repos.py の行が持つ列（users.role・sessions.is_admin・conversations の pinned・
title_source・deleted_at、plan_snapshots の seq・undo_of・trigger・proposal_no、saved_plans の content_hash・
deleted_at）を足したもの。JSON は JSONB。時刻はすべて timestamptz。
移行は alembic/versions/ に手書きで固定する（ここを変えたら移行も足す）。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

TZ = DateTime(timezone=True)


# 制約・索引の名前の規則。主キーと外部キーは PostgreSQL が自動で付ける名前（users_pkey、
# conversations_user_id_fkey）と同じ形にして、既存の DB の名前と食い違わないようにしている。
# CHECK は name に短い名前（例 role_valid）を渡すと ck_<表>_<name> になる。
# 明示の名前（uq_users_login_id など）は、この規則を通さずそのまま使われる。
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "%(table_name)s_%(column_0_name)s_fkey",
    "pk": "%(table_name)s_pkey",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("login_id", name="uq_users_login_id"),
        CheckConstraint("role IN ('admin', 'member')", name="role_valid"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    login_id: Mapped[str] = mapped_column(String(64))
    display_name: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(16), server_default="member")
    lang: Mapped[str] = mapped_column(String(8), server_default="ja")
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class Session(Base):
    __tablename__ = "sessions"
    is_admin: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    token: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(TZ)
    revoked_at: Mapped[datetime | None] = mapped_column(TZ)


class Preference(Base):
    __tablename__ = "preferences"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    state: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        # temporary=最初の発話の仮題、answer=回答から付けた題、plan=プランから付けた題、manual=利用者が付けた題
        CheckConstraint("title_source IN ('temporary', 'answer', 'plan', 'manual')", name="title_source_valid"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    last_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    title: Mapped[str] = mapped_column(Text)

    pinned: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    title_source: Mapped[str] = mapped_column(String(16), server_default="temporary")
    deleted_at: Mapped[datetime | None] = mapped_column(TZ)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="role_valid"),
        # 同じ client_turn_id・同じ turn_scope の利用者の発話は 1 件だけ（再送の二重保存を DB で止める）。
        # turn_scope を meta に書くのは再送対策の呼び出し側。書かない発話（過去の行を含む）は対象外
        Index(
            "uq_messages_client_turn",
            text("(meta->>'turn_scope')"),
            text("(meta->>'client_turn_id')"),
            unique=True,
            postgresql_where=text(
                "role = 'user' AND meta->>'turn_scope' IS NOT NULL AND meta->>'client_turn_id' IS NOT NULL"
            ),
        ),
        # find_message_by_client_turn_id の検索用
        Index(
            "ix_messages_client_turn",
            text("(meta->>'client_turn_id')"),
            postgresql_where=text("meta->>'client_turn_id' IS NOT NULL"),
        ),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    meta: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))


class PlanSnapshot(Base):
    __tablename__ = "plan_snapshots"
    __table_args__ = (
        # add_snapshot の seq はこの制約が最後の砦（同時に書いたら片方がやり直す）
        UniqueConstraint("conversation_id", "seq", name="uq_plan_snapshots_conversation_seq"),
        # chat=自由入力の回答、plan=画面の操作、undo=元に戻す
        CheckConstraint("trigger IN ('chat', 'plan', 'undo')", name="trigger_valid"),
        CheckConstraint("proposal_no >= 1", name="proposal_no_positive"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"))
    seq: Mapped[int] = mapped_column(Integer)
    proposal_no: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    payload: Mapped[dict] = mapped_column(JSONB)
    state: Mapped[dict] = mapped_column(JSONB)
    # None は JSON の null ではなく SQL の NULL で持つ
    action: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    trigger: Mapped[str] = mapped_column(String(16))
    undo_of: Mapped[int | None] = mapped_column(ForeignKey("plan_snapshots.id"))


class SavedPlan(Base):
    __tablename__ = "saved_plans"
    __table_args__ = (
        # 削除していない登録の中で、同じ内容（ハッシュ）は1つだけ（設計書 §5.1）
        Index(
            "uq_saved_plans_user_hash_active",
            "user_id",
            "content_hash",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"))
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("plan_snapshots.id"))
    saved_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    title: Mapped[str] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(TZ)
    content_hash: Mapped[str] = mapped_column(String(128))


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"))
    kind: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
