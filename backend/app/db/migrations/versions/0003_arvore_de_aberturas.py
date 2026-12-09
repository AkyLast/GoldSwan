"""arvore de aberturas e repertorio

Revisão: 0003
Anterior: 0002

Só acrescenta (colunas com server_default, tabelas e índices): é rápida mesmo com muitas
partidas. O preenchimento do índice NÃO é feito aqui; roda em segundo plano
(app/services/preenchimento.py).
"""

from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # add_column simples (ALTER TABLE ADD COLUMN): não recria a tabela games.
    op.add_column('games', sa.Column('index_version', sa.Integer(), server_default='0', nullable=False))
    op.add_column('games', sa.Column('family_line', sa.Text(), server_default='', nullable=False))
    op.add_column('games', sa.Column('theory_plies', sa.Integer(), server_default='0', nullable=False))
    op.add_column('games', sa.Column('theory_exit_epd', sa.String(length=100), nullable=True))
    op.add_column('games', sa.Column('theory_exit_uci', sa.String(length=5), nullable=True))
    op.add_column('games', sa.Column('theory_exit_san', sa.String(length=10), nullable=True))
    op.create_index('ix_games_username_index_version', 'games', ['username', 'index_version'])

    op.create_table('game_positions',
    sa.Column('game_id', sa.Integer(), nullable=False),
    sa.Column('ply', sa.Integer(), nullable=False),
    sa.Column('epd', sa.String(length=100), nullable=False),
    sa.Column('uci', sa.String(length=5), nullable=True),
    sa.Column('san', sa.String(length=10), nullable=True),
    sa.ForeignKeyConstraint(['game_id'], ['games.id'], name=op.f('fk_game_positions_game_id_games'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('game_id', 'ply', name=op.f('pk_game_positions'))
    )
    op.create_index('ix_game_positions_epd_game_id_uci', 'game_positions', ['epd', 'game_id', 'uci'])

    op.create_table('repertoire_moves',
    sa.Column('username', sa.String(length=50), nullable=False),
    sa.Column('color', sa.String(length=5), nullable=False),
    sa.Column('epd', sa.String(length=100), nullable=False),
    sa.Column('uci', sa.String(length=5), nullable=False),
    sa.Column('line', sa.Text(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('username', 'color', 'epd', name=op.f('pk_repertoire_moves'))
    )


def downgrade() -> None:
    op.drop_table('repertoire_moves')
    op.drop_index('ix_game_positions_epd_game_id_uci', table_name='game_positions')
    op.drop_table('game_positions')
    op.drop_index('ix_games_username_index_version', table_name='games')
    with op.batch_alter_table('games', schema=None) as batch_op:
        for column in ('theory_exit_san', 'theory_exit_uci', 'theory_exit_epd',
                       'theory_plies', 'family_line', 'index_version'):
            batch_op.drop_column(column)
