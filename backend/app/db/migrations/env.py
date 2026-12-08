"""Ambiente do Alembic. Roda em dois casos:

- ao subir o app (app/db/migrate.py), que já entrega a conexão;
- no comando `uv run alembic ...`, que conecta no DATABASE_URL do .env.
"""

from alembic import context
from sqlalchemy import Connection

from app.config import load_settings
from app.db.database import create_db_engine
from app.db.models import Base


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,  # o autogenerate compara o banco com os modelos
        # O SQLite quase não tem ALTER TABLE; o modo "batch" recria a tabela quando preciso.
        render_as_batch=connection.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    run_migrations(connection)
else:
    engine = create_db_engine(load_settings().database_url)
    with engine.connect() as connection:
        run_migrations(connection)
