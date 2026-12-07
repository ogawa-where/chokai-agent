"""0005 の CHECK 制約を検証済みにする（既存行を検査する）。

VALIDATE CONSTRAINT は SHARE UPDATE EXCLUSIVE ロックだけで読み書きを止めない。
違反する既存行があると失敗して起動が止まる（研究データは直さない。制約の側を見直す）。

Revision ID: 0006
Revises: 0005
"""
from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

# (表, 制約名, 条件)。0005 と同じ（移行は互いを import しない）
VALIDATED = [
    ("users", "ck_users_role_valid", "role IN ('admin', 'member')"),
    ("messages", "ck_messages_role_valid", "role IN ('user', 'assistant')"),
    (
        "conversations",
        "ck_conversations_title_source_valid",
        "title_source IN ('temporary', 'answer', 'plan', 'manual')",
    ),
    ("plan_snapshots", "ck_plan_snapshots_trigger_valid", "trigger IN ('chat', 'plan', 'undo')"),
    ("plan_snapshots", "ck_plan_snapshots_proposal_no_positive", "proposal_no >= 1"),
]


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table, name, _ in VALIDATED:
        op.execute(f"ALTER TABLE {table} VALIDATE CONSTRAINT {name}")


def downgrade() -> None:
    # 「検証済み」の印だけを戻すことはできない。制約を外して 0005 と同じ NOT VALID で付け直す（データは変わらない）
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table, name, condition in VALIDATED:
        op.drop_constraint(op.f(name), table, type_="check")
        op.create_check_constraint(op.f(name), table, condition, postgresql_not_valid=True)
