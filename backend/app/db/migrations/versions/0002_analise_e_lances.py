"""analise e lances

Revisão: 0002
Anterior: 0001
Criada em: 2026-12-08 14:37:30.775110
"""

from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('game_analyses',
    sa.Column('game_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=6), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('engine_version', sa.String(length=100), nullable=False),
    sa.Column('depth', sa.Integer(), nullable=False),
    sa.Column('analyzed_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['game_id'], ['games.id'], name=op.f('fk_game_analyses_game_id_games'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('game_id', name=op.f('pk_game_analyses'))
    )
    op.create_table('moves',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('game_id', sa.Integer(), nullable=False),
    sa.Column('ply', sa.Integer(), nullable=False),
    sa.Column('move_number', sa.Integer(), nullable=False),
    sa.Column('color', sa.String(length=5), nullable=False),
    sa.Column('san', sa.String(length=10), nullable=False),
    sa.Column('uci', sa.String(length=5), nullable=False),
    sa.Column('fen_before', sa.String(length=100), nullable=False),
    sa.Column('eval_before_cp', sa.Integer(), nullable=True),
    sa.Column('eval_before_mate', sa.Integer(), nullable=True),
    sa.Column('eval_after_cp', sa.Integer(), nullable=True),
    sa.Column('eval_after_mate', sa.Integer(), nullable=True),
    sa.Column('best_uci', sa.String(length=5), nullable=True),
    sa.Column('best_san', sa.String(length=10), nullable=True),
    sa.Column('phase', sa.String(length=10), nullable=False),
    sa.Column('win_chance_loss', sa.Double(), nullable=False),
    sa.ForeignKeyConstraint(['game_id'], ['games.id'], name=op.f('fk_moves_game_id_games'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_moves')),
    sa.UniqueConstraint('game_id', 'ply', name=op.f('uq_moves_game_id_ply'))
    )
    with op.batch_alter_table('moves', schema=None) as batch_op:
        batch_op.create_index('ix_moves_win_chance_loss', ['win_chance_loss'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('moves', schema=None) as batch_op:
        batch_op.drop_index('ix_moves_win_chance_loss')

    op.drop_table('moves')
    op.drop_table('game_analyses')
