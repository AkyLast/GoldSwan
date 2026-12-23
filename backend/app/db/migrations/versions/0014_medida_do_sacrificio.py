from alembic import op
import sqlalchemy as sa

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('moves', sa.Column('sacrifice_loss', sa.Double(), nullable=True))
    op.add_column('moves', sa.Column('sacrifice_depth', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('moves', 'sacrifice_depth')
    op.drop_column('moves', 'sacrifice_loss')
