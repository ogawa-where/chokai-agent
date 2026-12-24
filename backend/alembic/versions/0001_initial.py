"""初期の表（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

autogenerate ではなく手書きで列を固定する（app/crud/models.py と一致させる）。

Revision ID: 0001
Revises:
Create Date: 2026-10-17
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
NOW = sa.text("now()")
EMPTY_JSON = sa.text("'{}'::jsonb")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("login_id", sa.String(64), nullable=False),
        sa.Column("display_name", sa.Text, nullable=False),
        sa.Column("lang", sa.String(8), nullable=False, server_default="ja"),
        sa.Column("created_at", TZ, nullable=False, server_default=NOW),
        sa.UniqueConstraint("login_id", name="uq_users_login_id"),
    )
    op.create_table(
        "sessions",
        sa.Column("token", sa.String(128), primary_key=True),
        sa.Column("user_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", TZ, nullable=False, server_default=NOW),
        sa.Column("expires_at", TZ, nullable=False),
        sa.Column("revoked_at", TZ, nullable=True),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])
    op.create_table(
        "preferences",
        sa.Column("user_id", sa.BigInteger, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("state", JSONB, nullable=False),
        sa.Column("updated_at", TZ, nullable=False, server_default=NOW),
    )
    op.create_table(
        "conversations",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("user_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("started_at", TZ, nullable=False, server_default=NOW),
        sa.Column("last_at", TZ, nullable=False, server_default=NOW),
        sa.Column("title", sa.Text, nullable=False),
    )
    op.create_index("ix_conversations_user_id", "conversations", ["user_id"])
    op.create_table(
        "messages",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "conversation_id", sa.BigInteger, sa.ForeignKey("conversations.id"), nullable=False
        ),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("created_at", TZ, nullable=False, server_default=NOW),
        sa.Column("meta", JSONB, nullable=False, server_default=EMPTY_JSON),
    )
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"])
    op.create_table(
        "plan_snapshots",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "conversation_id", sa.BigInteger, sa.ForeignKey("conversations.id"), nullable=False
        ),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("created_at", TZ, nullable=False, server_default=NOW),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("state", JSONB, nullable=False),
        sa.Column("action", JSONB, nullable=True),
        sa.Column("trigger", sa.String(16), nullable=False),
        sa.Column("undo_of", sa.BigInteger, sa.ForeignKey("plan_snapshots.id"), nullable=True),
        # add_snapshot の seq の最後の砦（この一意制約が conversation_id の索引も兼ねる）
        sa.UniqueConstraint("conversation_id", "seq", name="uq_plan_snapshots_conversation_seq"),
    )
    op.create_table(
        "saved_plans",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("user_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "conversation_id", sa.BigInteger, sa.ForeignKey("conversations.id"), nullable=False
        ),
        sa.Column(
            "snapshot_id", sa.BigInteger, sa.ForeignKey("plan_snapshots.id"), nullable=False
        ),
        sa.Column("saved_at", TZ, nullable=False, server_default=NOW),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("deleted_at", TZ, nullable=True),
        sa.Column("content_hash", sa.String(128), nullable=False),
    )
    op.create_index(
        "uq_saved_plans_user_hash_active",
        "saved_plans",
        ["user_id", "content_hash"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_table(
        "events",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("user_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "conversation_id", sa.BigInteger, sa.ForeignKey("conversations.id"), nullable=True
        ),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("data", JSONB, nullable=False, server_default=EMPTY_JSON),
        sa.Column("created_at", TZ, nullable=False, server_default=NOW),
    )
    op.create_index("ix_events_user_id", "events", ["user_id"])


def downgrade() -> None:
    for table in (
        "events",
        "saved_plans",
        "plan_snapshots",
        "messages",
        "conversations",
        "preferences",
        "sessions",
        "users",
    ):
        op.drop_table(table)
