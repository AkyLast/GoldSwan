"""Monta a aplicação.

Rodar: uv run uvicorn app.main:create_app --factory --reload
"""

from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from app.api import analysis, games, health, openings, repertoire, stats, sync
from app.api.errors import register_error_handlers
from app.clock import utcnow
from app.config import Settings, load_settings
from app.db.database import create_db_engine
from app.db.migrate import upgrade_to_head
from app.services.chesscom import ChessComClient
from app.services.fila_analise import AnalysisManager
from app.services.preenchimento import IndexManager
from app.services.sincronizacao import SyncManager
from app.services.stockfish import ChessEngine, StockfishEngine


def create_app(
    settings: Settings | None = None,
    client_factory: Callable[[], ChessComClient] = ChessComClient,
    clock: Callable[[], datetime] = utcnow,
    engine_factory: Callable[[], ChessEngine] | None = None,
) -> FastAPI:
    """Os parâmetros existem para os testes trocarem configuração, rede, relógio e motor."""
    settings = settings or load_settings()
    engine = create_db_engine(settings.database_url)
    upgrade_to_head(engine)  # cria ou atualiza as tabelas
    session_factory = sessionmaker(engine)

    def open_stockfish() -> StockfishEngine:
        return StockfishEngine(settings.stockfish_path, settings.analysis_depth)

    analysis_manager = AnalysisManager(
        session_factory,
        engine_factory or open_stockfish,
        settings.analysis_depth,
        settings.analysis_workers,
        clock,
    )
    index_manager = IndexManager(session_factory)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        index_manager.start()  # indexa em segundo plano as partidas já salvas
        try:
            yield
        finally:  # vale também se o desligamento for forçado (Ctrl+C duas vezes)
            index_manager.stop()
            analysis_manager.shutdown()  # nenhum Stockfish fica rodando

    app = FastAPI(title="GoldFish", lifespan=lifespan)
    app.state.analysis_manager = analysis_manager
    app.state.index_manager = index_manager
    app.state.clock = clock
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.sync_manager = SyncManager(session_factory, client_factory, clock)

    register_error_handlers(app)
    for module in (health, sync, analysis, stats, games, openings, repertoire):
        app.include_router(module.router, prefix="/api")
    return app
