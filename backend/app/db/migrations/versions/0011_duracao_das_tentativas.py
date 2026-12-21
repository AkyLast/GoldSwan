from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('puzzle_attempts', sa.Column('duration_ms', sa.Integer(), nullable=True))
    op.add_column('puzzle_attempts', sa.Column('threat_ignored', sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column('puzzle_attempts', 'threat_ignored')
    op.drop_column('puzzle_attempts', 'duration_ms')
