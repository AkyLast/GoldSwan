from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None

INDEX = 'ix_moves_game_id_color_phase_win_chance_loss'


def upgrade() -> None:
    op.create_index(INDEX, 'moves', ['game_id', 'color', 'phase', 'win_chance_loss'])
    op.execute('ANALYZE')


def downgrade() -> None:
    op.drop_index(INDEX, table_name='moves')
