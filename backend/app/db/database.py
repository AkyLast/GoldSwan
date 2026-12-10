"""Criação da conexão com o banco."""

from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url

from app.config import BACKEND_DIR


def create_db_engine(database_url: str) -> Engine:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return create_engine(url, hide_parameters=True)

    # Caminho relativo de SQLite vale a partir de backend/, não de onde o comando foi rodado.
    if url.database and url.database != ":memory:":
        path = Path(url.database)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        path.parent.mkdir(parents=True, exist_ok=True)
        url = url.set(database=str(path))

    # A sincronização roda em outra thread, por isso check_same_thread=False.
    # hide_parameters: um erro do SQLAlchemy não imprime os valores da consulta (ex.: a posição do cache de avaliações).
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30}, hide_parameters=True)

    @event.listens_for(engine, "connect")
    def enable_wal(connection, _record):
        # WAL deixa a API ler enquanto a sincronização grava.
        connection.execute("PRAGMA journal_mode=WAL")
        # Descarrega o WAL no banco a cada ~40 MB (o padrão é ~4 MB). O índice de posições
        # recebe inserções espalhadas e, descarregando a toda hora, as mesmas páginas eram
        # regravadas muitas vezes: num HD o preenchimento ficava várias vezes mais lento.
        connection.execute("PRAGMA wal_autocheckpoint=10000")
        # Depois de descarregado, o arquivo -wal é reaproveitado sem encolher: ficaria para
        # sempre do maior tamanho que já teve (uma sincronização grande, ou leituras que
        # adiam a descarga, podem fazê-lo passar bem dos 40 MB). Isto corta para até 64 MB.
        connection.execute("PRAGMA journal_size_limit=67108864")  # 64 MB, em bytes

    return engine
