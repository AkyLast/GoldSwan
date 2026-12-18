from alembic import op
import sqlalchemy as sa

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None

INDEX = 'ix_training_runs_username_mode'


def upgrade() -> None:
    op.create_table(
        'training_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(length=50), nullable=False),
        sa.Column('mode', sa.String(length=8), nullable=False),
        sa.Column('score', sa.Integer(), nullable=False),
        sa.Column('finished_on', sa.Date(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_training_runs'),
    )
    op.create_index(INDEX, 'training_runs', ['username', 'mode'])


def downgrade() -> None:
    op.drop_index(INDEX, 'training_runs')
    op.drop_table('training_runs')
