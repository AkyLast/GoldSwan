"""classificação completa dos lances

Revisão: 0007
Anterior: 0006

Só acrescenta colunas (ALTER TABLE ADD COLUMN, sem recriar tabela, então gatilhos e índices de `moves` e
`game_analyses` ficam como estão): `game_analyses.analysis_version` (as partidas já analisadas ficam na
versão 1) e, em `moves`, `eval_second_cp`, `eval_second_mate` e `sacrifice_value` (nulas até a partida ser
completada). Nada é gravado aqui: quem preenche é a análise completa (POST /api/analysis/complete).
A regra "eval_second_cp e eval_second_mate nunca juntos" é de quem grava (services/analise.py), não de um CHECK:
um CHECK obrigaria o SQLite a recriar `moves` e apagaria os gatilhos.

Downgrade: ALTER TABLE DROP COLUMN (SQLite 3.35 ou mais novo, também sem recriar a tabela); os dados da análise
completa se perdem e o resto fica intacto.
"""

from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('game_analyses', sa.Column('analysis_version', sa.Integer(), server_default='1', nullable=False))
    op.add_column('moves', sa.Column('eval_second_cp', sa.Integer(), nullable=True))
    op.add_column('moves', sa.Column('eval_second_mate', sa.Integer(), nullable=True))
    op.add_column('moves', sa.Column('sacrifice_value', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('moves', 'sacrifice_value')
    op.drop_column('moves', 'eval_second_mate')
    op.drop_column('moves', 'eval_second_cp')
    op.drop_column('game_analyses', 'analysis_version')
