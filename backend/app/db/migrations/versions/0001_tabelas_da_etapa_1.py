"""tabelas da etapa 1

Revisão: 0001
Anterior: nenhuma
Criada em: 2026-12-08 14:20:53.518666
"""

from alembic import op
import sqlalchemy as sa

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('archive_months',
    sa.Column('username', sa.String(length=50), nullable=False),
    sa.Column('month', sa.String(length=7), nullable=False),
    sa.Column('complete', sa.Boolean(), nullable=False),
    sa.Column('fetched_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('username', 'month', name=op.f('pk_archive_months'))
    )
    op.create_table('games',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('username', sa.String(length=50), nullable=False),
    sa.Column('uuid', sa.String(length=200), nullable=False),
    sa.Column('url', sa.String(length=200), nullable=False),
    sa.Column('end_time', sa.DateTime(), nullable=False),
    sa.Column('color', sa.String(length=5), nullable=False),
    sa.Column('opponent', sa.String(length=50), nullable=False),
    sa.Column('user_rating', sa.Integer(), nullable=True),
    sa.Column('opponent_rating', sa.Integer(), nullable=True),
    sa.Column('result', sa.String(length=4), nullable=False),
    sa.Column('result_detail', sa.String(length=30), nullable=False),
    sa.Column('rated', sa.Boolean(), nullable=False),
    sa.Column('time_class', sa.String(length=10), nullable=False),
    sa.Column('time_control', sa.String(length=20), nullable=False),
    sa.Column('eco', sa.String(length=3), nullable=True),
    sa.Column('eco_url', sa.Text(), nullable=True),
    sa.Column('opening_name', sa.String(length=200), nullable=False),
    sa.Column('opening_family', sa.String(length=100), nullable=False),
    sa.Column('pgn', sa.Text(), nullable=False),
    sa.Column('raw_json', sa.Text(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_games')),
    sa.UniqueConstraint('username', 'uuid', name=op.f('uq_games_username_uuid'))
    )
    with op.batch_alter_table('games', schema=None) as batch_op:
        batch_op.create_index('ix_games_username_end_time', ['username', 'end_time'], unique=False)

    op.create_table('sync_info',
    sa.Column('username', sa.String(length=50), nullable=False),
    sa.Column('last_success_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('username', name=op.f('pk_sync_info'))
    )


def downgrade() -> None:
    op.drop_table('sync_info')
    with op.batch_alter_table('games', schema=None) as batch_op:
        batch_op.drop_index('ix_games_username_end_time')

    op.drop_table('games')
    op.drop_table('archive_months')
