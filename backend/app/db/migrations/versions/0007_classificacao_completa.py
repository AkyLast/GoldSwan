"""classificação completa dos lances

Revisão: 0007
Anterior: 0006

Só acrescenta colunas: `game_analyses.analysis_version` (as partidas já analisadas ficam na versão 1) e,
em `moves`, `eval_second_cp`, `eval_second_mate` e `sacrifice_value` (nulas até a partida ser completada).
Nada é gravado aqui: quem preenche é a análise completa (POST /api/analysis/complete).

Downgrade: remove as colunas (os dados da análise completa se perdem; o resto fica intacto).
"""

from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('game_analyses', schema=None) as batch_op:
        batch_op.add_column(sa.Column('analysis_version', sa.Integer(), server_default='1', nullable=False))

    with op.batch_alter_table('moves', schema=None) as batch_op:
        batch_op.add_column(sa.Column('eval_second_cp', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('eval_second_mate', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('sacrifice_value', sa.Integer(), nullable=True))
        batch_op.create_check_constraint(
            op.f('ck_moves_eval_second_not_both'), '(eval_second_cp IS NULL) OR (eval_second_mate IS NULL)'
        )


def downgrade() -> None:
    with op.batch_alter_table('moves', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_moves_eval_second_not_both'), type_='check')
        batch_op.drop_column('sacrifice_value')
        batch_op.drop_column('eval_second_mate')
        batch_op.drop_column('eval_second_cp')

    with op.batch_alter_table('game_analyses', schema=None) as batch_op:
        batch_op.drop_column('analysis_version')
