"""contagem de classes por partida

Revisão: 0008
Anterior: 0007

Só acrescenta duas colunas nulas a `game_analyses` (ALTER TABLE ADD COLUMN, sem recriar a tabela, então gatilhos e
índices ficam como estão): `class_counts` (JSON com as nove classes dos dois lados) e `class_counts_key` (resumo das
regras com que foram contadas). Nada é gravado aqui: as partidas já analisadas na versão 2 são contadas por uma
thread em segundo plano na primeira subida depois da migração (services/contagem_classes.py).

Downgrade: ALTER TABLE DROP COLUMN (SQLite 3.35 ou mais novo, também sem recriar a tabela); só se perde a contagem,
que se refaz.
"""

from alembic import op
import sqlalchemy as sa

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('game_analyses', sa.Column('class_counts', sa.Text(), nullable=True))
    op.add_column('game_analyses', sa.Column('class_counts_key', sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column('game_analyses', 'class_counts_key')
    op.drop_column('game_analyses', 'class_counts')
