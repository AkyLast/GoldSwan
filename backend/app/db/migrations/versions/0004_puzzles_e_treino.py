"""puzzles e treino

Revisão: 0004
Anterior: 0003

Só acrescenta: uma coluna com server_default em game_analyses (ADD COLUMN simples, não
recria a tabela) e três tabelas novas. Os puzzles NÃO são gerados aqui; isso roda em
segundo plano (app/services/geracao_puzzles.py).

Downgrade: apaga o progresso e o histórico de treino do usuário.
"""

from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('game_analyses', sa.Column('puzzle_version', sa.String(length=40), server_default='', nullable=False))

    op.create_table('puzzles',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=20), server_default='own_mistake', nullable=False),
    sa.Column('game_id', sa.Integer(), nullable=True),
    sa.Column('ply', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('discard_reason', sa.String(length=30), nullable=True),
    sa.Column('fen', sa.String(length=100), nullable=False),
    sa.Column('epd', sa.String(length=100), nullable=False),
    sa.Column('color', sa.String(length=5), nullable=False),
    sa.Column('phase', sa.String(length=10), nullable=False),
    sa.Column('theme', sa.String(length=10), nullable=False),
    sa.Column('loss', sa.Float(), nullable=True),
    sa.Column('mistake_uci', sa.String(length=5), nullable=True),
    sa.Column('mistake_san', sa.String(length=10), nullable=True),
    sa.Column('last_move_uci', sa.String(length=5), nullable=True),
    sa.Column('last_move_san', sa.String(length=10), nullable=True),
    sa.Column('solution_uci', sa.String(length=5), nullable=False),
    sa.Column('line_uci', sa.Text(), nullable=False),
    sa.Column('eval_best_cp', sa.Integer(), nullable=True),
    sa.Column('eval_best_mate', sa.Integer(), nullable=True),
    sa.Column('eval_second_cp', sa.Integer(), nullable=True),
    sa.Column('eval_second_mate', sa.Integer(), nullable=True),
    sa.Column('opening_line', sa.Text(), nullable=True),
    sa.Column('engine_version', sa.String(length=100), nullable=True),
    sa.Column('depth', sa.Integer(), nullable=True),
    sa.Column('generation', sa.String(length=40), nullable=False),
    sa.Column('generated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['game_id'], ['games.id'], name=op.f('fk_puzzles_game_id_games'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_puzzles')),
    sa.UniqueConstraint('kind', 'game_id', 'ply', name=op.f('uq_puzzles_kind_game_id_ply'))
    )
    op.create_index('ix_puzzles_status_phase_theme', 'puzzles', ['status', 'phase', 'theme'])
    op.create_index('ix_puzzles_epd', 'puzzles', ['epd'])
    op.create_index('ix_puzzles_game_id', 'puzzles', ['game_id'])

    op.create_table('training_progress',
    sa.Column('puzzle_id', sa.Integer(), nullable=False),
    sa.Column('box', sa.Integer(), nullable=False),
    sa.Column('due_on', sa.Date(), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('hits', sa.Integer(), nullable=False),
    sa.Column('first_seen_on', sa.Date(), nullable=False),
    sa.Column('last_counted_on', sa.Date(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['puzzle_id'], ['puzzles.id'], name=op.f('fk_training_progress_puzzle_id_puzzles'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('puzzle_id', name=op.f('pk_training_progress'))
    )
    op.create_index('ix_training_progress_due_on', 'training_progress', ['due_on'])

    op.create_table('puzzle_attempts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('puzzle_id', sa.Integer(), nullable=False),
    sa.Column('attempted_at', sa.DateTime(), nullable=False),
    sa.Column('attempted_on', sa.Date(), nullable=False),
    sa.Column('move_uci', sa.String(length=5), nullable=True),
    sa.Column('result', sa.String(length=8), nullable=False),
    sa.Column('counted', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['puzzle_id'], ['puzzles.id'], name=op.f('fk_puzzle_attempts_puzzle_id_puzzles'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_puzzle_attempts'))
    )
    op.create_index('ix_puzzle_attempts_puzzle_id', 'puzzle_attempts', ['puzzle_id'])
    op.create_index('ix_puzzle_attempts_attempted_on', 'puzzle_attempts', ['attempted_on'])


def downgrade() -> None:
    op.drop_table('puzzle_attempts')
    op.drop_table('training_progress')
    op.drop_table('puzzles')
    with op.batch_alter_table('game_analyses') as batch:
        batch.drop_column('puzzle_version')
