"""dicas com LLM

Revisão: 0005
Anterior: 0004

Só acrescenta a tabela `tips`. Nada é gerado aqui: as dicas só nascem quando o usuário
clica em "Gerar dicas" (POST /api/tips/generate).

Downgrade: apaga o histórico de dicas e os votos (útil/dispensada).
"""

from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('tips',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('username', sa.String(length=50), nullable=False),
    sa.Column('batch', sa.Integer(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('provider', sa.String(length=20), nullable=False),
    sa.Column('model', sa.String(length=100), nullable=False),
    sa.Column('prompt_version', sa.Integer(), nullable=False),
    sa.Column('summary_hash', sa.String(length=64), nullable=False),
    sa.Column('time_class', sa.String(length=10), nullable=True),
    sa.Column('title', sa.String(length=80), nullable=False),
    sa.Column('explanation', sa.String(length=600), nullable=False),
    sa.Column('priority', sa.String(length=6), nullable=False),
    sa.Column('source_keys', sa.Text(), nullable=False),
    sa.Column('source_json', sa.Text(), nullable=False),
    sa.Column('action_json', sa.Text(), nullable=True),
    sa.Column('feedback', sa.String(length=9), nullable=True),
    sa.Column('feedback_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tips')),
    sa.UniqueConstraint('batch', 'position', name=op.f('uq_tips_batch_position'))
    )
    op.create_index('ix_tips_username_batch', 'tips', ['username', 'batch'])
    op.create_index('ix_tips_created_at', 'tips', ['created_at'])
    op.create_index(
        'ix_tips_username_summary_hash_prompt_version_provider_model', 'tips',
        ['username', 'summary_hash', 'prompt_version', 'provider', 'model'],
    )


def downgrade() -> None:
    op.drop_table('tips')
