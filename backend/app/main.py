"""Monta a aplicação.

Rodar: uv run uvicorn app.main:create_app --factory --reload
"""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from app.api import health, stats, sync
from app.api.errors import register_error_handlers
from app.clock import utcnow
from app.config import Settings, load_settings
from app.db.database import create_db_engine
from app.db.migrate import upgrade_to_head
from app.services.chesscom import ChessComClient
from app.services.sincronizacao import SyncManager


def create_app(
    settings: Settings | None = None,
    client_factory: Callable[[], ChessComClient] = ChessComClient,
    clock: Callable[[], datetime] = utcnow,
) -> FastAPI:
    """Os parâmetros existem para os testes trocarem configuração, rede e relógio."""
    settings = settings or load_settings()
    engine = create_db_engine(settings.database_url)
    upgrade_to_head(engine)  # cria ou atualiza as tabelas
    session_factory = sessionmaker(engine)

    app = FastAPI(title="GoldFish")
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.sync_manager = SyncManager(session_factory, client_factory, clock)

    register_error_handlers(app)
    for module in (health, sync, stats):
        app.include_router(module.router, prefix="/api")
    return app
