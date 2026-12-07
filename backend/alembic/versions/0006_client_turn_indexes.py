"""再送の二重保存を止める一意索引と、client_turn_id の検索索引（audit/idempotency ブランチの 0005 を取り込み）。

uq_messages_client_turn は meta に turn_scope を書いた利用者の発話だけが対象の部分索引で、いま保存されている
発話（turn_scope を持たない）は 1 行も対象にならないため、作成が違反で失敗することはない。
ix_messages_client_turn は find_message_by_client_turn_id（meta->>'client_turn_id'）用。
messages は小さい表（本番で 768 行）なので通常の CREATE INDEX（書き込みを数ミリ秒止める）。
大きくなった表で作り直すときは docs/27 の CONCURRENTLY の手順に従う。

Revision ID: 0007
Revises: 0006
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_index(
        "uq_messages_client_turn",
        "messages",
        [sa.text("(meta->>'turn_scope')"), sa.text("(meta->>'client_turn_id')")],
        unique=True,
        postgresql_where=sa.text(
            "role = 'user' AND meta->>'turn_scope' IS NOT NULL AND meta->>'client_turn_id' IS NOT NULL"
        ),
    )
    op.create_index(
        "ix_messages_client_turn",
        "messages",
        [sa.text("(meta->>'client_turn_id')")],
        postgresql_where=sa.text("meta->>'client_turn_id' IS NOT NULL"),
    )


def downgrade() -> None:
    # 索引を外すだけで、データは変わらない
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_index("ix_messages_client_turn", table_name="messages")
    op.drop_index("uq_messages_client_turn", table_name="messages")
