from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

INDEX = 'ix_puzzles_owner_lichess_id'


def upgrade() -> None:
    op.create_table(
        'lichess_puzzles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('lichess_id', sa.String(length=8), nullable=False),
        sa.Column('fen', sa.String(length=100), nullable=False),
        sa.Column('moves', sa.Text(), nullable=False),
        sa.Column('rating', sa.Integer(), nullable=False),
        sa.Column('popularity', sa.Integer(), nullable=False),
        sa.Column('nb_plays', sa.Integer(), nullable=False),
        sa.Column('tags', sa.Text(), nullable=False),
        sa.Column('opening', sa.String(length=200), nullable=True),
        sa.Column('catalog_theme', sa.String(length=24), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_lichess_puzzles'),
        sa.UniqueConstraint('lichess_id', name='uq_lichess_puzzles_lichess_id'),
    )
    op.create_index('ix_lichess_puzzles_catalog_theme_rating', 'lichess_puzzles', ['catalog_theme', 'rating'])
    op.create_index('ix_lichess_puzzles_rating', 'lichess_puzzles', ['rating'])
    op.create_table(
        'lichess_imports',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('imported_at', sa.DateTime(), nullable=False),
        sa.Column('source_sha256', sa.String(length=64), nullable=False),
        sa.Column('puzzles', sa.Integer(), nullable=False),
        sa.Column('params', sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_lichess_imports'),
    )
    op.add_column('puzzles', sa.Column('lichess_id', sa.String(length=8), nullable=True))
    op.add_column('puzzles', sa.Column('owner', sa.String(length=50), nullable=True))
    op.add_column('puzzles', sa.Column('source_rating', sa.Integer(), nullable=True))
    op.add_column('puzzles', sa.Column('tags', sa.Text(), nullable=True))
    op.create_index(INDEX, 'puzzles', ['owner', 'lichess_id'], unique=True, sqlite_where=sa.text("kind = 'lichess'"))


def downgrade() -> None:
    op.execute("DELETE FROM puzzle_attempts WHERE puzzle_id IN (SELECT id FROM puzzles WHERE kind = 'lichess')")
    op.execute("DELETE FROM training_progress WHERE puzzle_id IN (SELECT id FROM puzzles WHERE kind = 'lichess')")
    op.execute("DELETE FROM puzzles WHERE kind = 'lichess'")
    op.drop_index(INDEX, 'puzzles')
    for column in ('tags', 'source_rating', 'owner', 'lichess_id'):
        op.drop_column('puzzles', column)
    op.drop_table('lichess_imports')
    op.drop_table('lichess_puzzles')
