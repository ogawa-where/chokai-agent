"""案の番号。既存行は案1として扱う。

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plan_snapshots", sa.Column("proposal_no", sa.Integer(), nullable=False, server_default="1"))


def downgrade() -> None:
    op.drop_column("plan_snapshots", "proposal_no")
