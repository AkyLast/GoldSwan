"""Monta a aplicação.

Rodar: uv run uvicorn app.main:create_app --factory --reload
"""

from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from app.api import analysis, games, health, openings, puzzles, repertoire, stats, sync, training
from app.api.errors import register_error_handlers
from app.clock import utcnow
from app.config import Settings, load_settings
from app.db.database import create_db_engine
from app.db.migrate import upgrade_to_head
from app.services.chesscom import ChessComClient
from app.services.fila_analise import AnalysisManager
from app.services.geracao_puzzles import PuzzleManager
from app.services.preenchimento import IndexManager
from app.services.puzzles import PuzzleParams
from app.services.sincronizacao import SyncManager
from app.services.stockfish import ChessEngine, LineEngine, StockfishEngine


def create_app(
    settings: Settings | None = None,
    client_factory: Callable[[], ChessComClient] = ChessComClient,
    clock: Callable[[], datetime] = utcnow,
    engine_factory: Callable[[], ChessEngine] | None = None,
    puzzle_engine_factory: Callable[[], LineEngine] | None = None,
) -> FastAPI:
    """Os parâmetros existem para os testes trocarem configuração, rede, relógio e motor."""
    settings = settings or load_settings()
    engine = create_db_engine(settings.database_url)
    upgrade_to_head(engine)  # cria ou atualiza as tabelas
    session_factory = sessionmaker(engine)

    def open_stockfish() -> StockfishEngine:
        return StockfishEngine(settings.stockfish_path, settings.analysis_depth)

    def open_puzzle_stockfish() -> StockfishEngine:
        return StockfishEngine(settings.stockfish_path, settings.puzzle_depth)

    puzzle_params = PuzzleParams(
        settings.puzzle_min_class, settings.puzzle_max_per_game, settings.puzzle_margin,
        settings.puzzle_depth, settings.puzzle_verify_depth,
    )
    puzzle_manager = PuzzleManager(
        session_factory, puzzle_engine_factory or open_puzzle_stockfish, puzzle_params, settings.username, clock
    )
    analysis_manager = AnalysisManager(
        session_factory,
        engine_factory or open_stockfish,
        settings.analysis_depth,
        settings.analysis_workers,
        clock,
        on_game_analyzed=puzzle_manager.start,  # partida analisada: hora de gerar os puzzles dela
    )
    index_manager = IndexManager(session_factory)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        index_manager.start()  # indexa em segundo plano as partidas já salvas
        puzzle_manager.start()  # gera em segundo plano os puzzles do que já foi analisado
        try:
            yield
        finally:  # vale também se o desligamento for forçado (Ctrl+C duas vezes)
            index_manager.stop()
            analysis_manager.shutdown()  # primeiro a análise: é ela quem liga a geração
            puzzle_manager.stop()  # depois a geração, que não religa mais
            # nenhum Stockfish fica rodando

    app = FastAPI(title="GoldFish", lifespan=lifespan)
    app.state.analysis_manager = analysis_manager
    app.state.index_manager = index_manager
    app.state.puzzle_manager = puzzle_manager
    app.state.puzzle_params = puzzle_params
    app.state.clock = clock
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.sync_manager = SyncManager(session_factory, client_factory, clock)

    register_error_handlers(app)
    for module in (health, sync, analysis, stats, games, openings, repertoire, puzzles, training):
        app.include_router(module.router, prefix="/api")
    return app
