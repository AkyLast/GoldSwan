from alembic import op
import sqlalchemy as sa

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('game_analyses', sa.Column('accuracy_user', sa.Double(), nullable=True))
    op.add_column('game_analyses', sa.Column('accuracy_opponent', sa.Double(), nullable=True))
    op.add_column('game_analyses', sa.Column('accuracy_key', sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column('game_analyses', 'accuracy_key')
    op.drop_column('game_analyses', 'accuracy_opponent')
    op.drop_column('game_analyses', 'accuracy_user')
