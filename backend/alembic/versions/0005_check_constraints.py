"""値が決まっている列に CHECK 制約を足す（既存行も検証する）。

対象: users.role、messages.role、conversations.title_source、plan_snapshots.trigger・proposal_no。
追加前に本番 DB の実データを集計し（users 63 行・messages 768 行・conversations 81 行・
plan_snapshots 324 行）、すべて許す値の中にあることを確かめた。events.kind は増える列なので付けない。
違反する既存行があると失敗して起動が止まる（研究データは直さない。制約の側を見直す）。
制約名は models.py の naming_convention（ck_<表>_<名前>）と同じ。op.f() で名前をそのまま使う。

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

# (表, 制約名, 条件)
CHECKS = [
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
    for table, name, condition in CHECKS:
        # 追加と既存行の検査は 1 文（その間は表への読み書きを待たせる）。env.py は 1 本のトランザクションで
        # upgrade head を流すので、NOT VALID で足して別の移行で VALIDATE しても、ロックはコミットまで残り得る。
        # 小さい表（本番で最大 768 行）なので 1 文で足す。大きい表では NOT VALID で足して別の移行で VALIDATE する。
        op.create_check_constraint(op.f(name), table, condition)


def downgrade() -> None:
    # 制約を外すだけで、データは変わらない
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table, name, _ in reversed(CHECKS):
        op.drop_constraint(op.f(name), table, type_="check")
