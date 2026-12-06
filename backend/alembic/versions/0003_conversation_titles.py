"""会話の題の出所・ピン留め・論理削除。"""
import sqlalchemy as sa

from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('conversations', sa.Column('title_source', sa.String(16), nullable=False, server_default='temporary'))
    op.add_column('conversations', sa.Column('pinned', sa.Boolean(), nullable=False, server_default=sa.text('false')))
    op.add_column('conversations', sa.Column('deleted_at', sa.DateTime(timezone=True)))


def downgrade():
    for name in ('deleted_at', 'pinned', 'title_source'):
        op.drop_column('conversations', name)
