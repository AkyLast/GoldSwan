"""Criação da conexão com o banco."""

from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url

from app.config import BACKEND_DIR


def create_db_engine(database_url: str) -> Engine:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return create_engine(url)

    # Caminho relativo de SQLite vale a partir de backend/, não de onde o comando foi rodado.
    if url.database and url.database != ":memory:":
        path = Path(url.database)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        path.parent.mkdir(parents=True, exist_ok=True)
        url = url.set(database=str(path))

    # A sincronização roda em outra thread, por isso check_same_thread=False.
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def enable_wal(connection, _record):
        # WAL deixa a API ler enquanto a sincronização grava.
        connection.execute("PRAGMA journal_mode=WAL")

    return engine
