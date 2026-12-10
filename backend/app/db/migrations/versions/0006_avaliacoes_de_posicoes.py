"""cache de avaliações do motor interativo

Revisão: 0006
Anterior: 0005

Só cria a tabela `position_evals`. Nada é gravado aqui: as linhas nascem quando alguém pede uma
avaliação (GET /api/engine/eval) e o Stockfish a calcula.

Downgrade: apaga o cache (nada que não se recalcule).
"""

from alembic import op
import sqlalchemy as sa

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('position_evals',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('epd', sa.String(length=100), nullable=False),
    sa.Column('depth', sa.Integer(), nullable=False),
    sa.Column('rank', sa.Integer(), nullable=False),
    sa.Column('cp', sa.Integer(), nullable=True),
    sa.Column('mate', sa.Integer(), nullable=True),
    sa.Column('pv_uci', sa.String(length=200), nullable=False),
    sa.Column('engine_version', sa.String(length=60), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint('(cp IS NULL) <> (mate IS NULL)', name=op.f('ck_position_evals_cp_xor_mate')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_position_evals')),
    sa.UniqueConstraint('epd', 'depth', 'rank', 'engine_version', name=op.f('uq_position_evals_epd_depth_rank_engine_version'))
    )


def downgrade() -> None:
    op.drop_table('position_evals')
