"""役割・管理セッション・アプリ設定。手書きで ORM の列に合わせる。

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
NOW = sa.text("now()")


def upgrade() -> None:
    op.add_column("users", sa.Column("role", sa.String(16), nullable=False, server_default="member"))
    op.add_column("sessions", sa.Column("is_admin", sa.Boolean, nullable=False, server_default=sa.text("false")))
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", JSONB, nullable=False),
        sa.Column("updated_at", TZ, nullable=False, server_default=NOW),
    )


def downgrade() -> None:
    op.drop_table("app_settings")
    op.drop_column("sessions", "is_admin")
    op.drop_column("users", "role")
