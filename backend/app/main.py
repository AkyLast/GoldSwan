"""Monta a aplicação.

Rodar: uv run uvicorn app.main:create_app --factory --reload
"""

from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from app.api import analysis, analysis_deep, app_settings, bot, export, games, health, openings, puzzles, rating_partida, repertoire, stats, sync, tips, training
from app.api import engine as engine_api  # `engine` aqui dentro já é o do banco
from app.api.errors import register_error_handlers
from app.clock import utcnow
from app.config import Settings, load_settings
from app.db.database import create_db_engine
from app.db.migrate import upgrade_to_head
from app.logging_setup import configure_logging
from app.security import BodyLimit, RequestGuard
from app.services.analise_profunda import DeepAnalysisService
from app.services.avaliacoes import EvalCache
from app.services.chesscom import ChessComClient
from app.services.contagem_classes import ClassCountManager
from app.services.comparacao import StandingCache
from app.services.diagnostico import DiagnosisCache
from app.services.dicas_resumo import SummaryCache
from app.services.fila_analise import AnalysisManager
from app.services.geracao_dicas import TipsManager
from app.services.geracao_puzzles import PuzzleManager
from app.services.llm import LLMClient, LLMConfig, make_client, resolve_config
from app.services.motor_interativo import EngineService
from app.services.preenchimento import IndexManager
from app.services.puzzles import PuzzleParams
from app.services.robo import BotService
from app.services.sincronizacao import SyncManager
from app.services.stockfish import ChessEngine, DeepEngine, LineEngine, SearchEngine, StockfishEngine


def create_app(
    settings: Settings | None = None,
    client_factory: Callable[[], ChessComClient] = ChessComClient,
    clock: Callable[[], datetime] = utcnow,
    engine_factory: Callable[[], ChessEngine] | None = None,
    puzzle_engine_factory: Callable[[], LineEngine] | None = None,
    llm_client_factory: Callable[[LLMConfig], LLMClient] = make_client,
    interactive_engine_factory: Callable[[], SearchEngine] | None = None,
    deep_engine_factory: Callable[[], DeepEngine] | None = None,
    bot_engine_factory: Callable[[], object] | None = None,
) -> FastAPI:
    """Os parâmetros existem para os testes trocarem configuração, rede, relógio e motor."""
    configure_logging()
    settings = settings or load_settings()
    engine = create_db_engine(settings.database_url)
    upgrade_to_head(engine)  # cria ou atualiza as tabelas
    session_factory = sessionmaker(engine)

    # Os motores de fundo (fila de análise e puzzles) ganham `nice`: cedem CPU ao motor interativo.
    def open_engine(depth: int, **options) -> StockfishEngine:
        return StockfishEngine(
            settings.stockfish_path, depth, fallback_path=settings.stockfish_fallback_path, **options
        )

    def open_stockfish() -> StockfishEngine:
        return open_engine(settings.analysis_depth, nice=settings.engine_batch_nice)

    def open_puzzle_stockfish() -> StockfishEngine:
        return open_engine(settings.puzzle_depth, nice=settings.engine_batch_nice)

    def open_interactive_stockfish() -> StockfishEngine:
        return open_engine(
            settings.analysis_depth,
            threads=settings.engine_interactive_threads, hash_mb=settings.engine_interactive_hash_mb,
        )

    def open_deep_stockfish() -> StockfishEngine:
        return open_engine(
            settings.analysis_depth, threads=settings.engine_deep_threads,
            hash_mb=settings.engine_deep_hash_mb, nice=settings.engine_deep_nice,
        )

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
        default_mode=settings.analysis_mode,
        class_rules=settings.class_rules,
    )
    class_count_manager = ClassCountManager(session_factory, settings.class_rules)
    index_manager = IndexManager(session_factory)
    eval_cache = EvalCache(session_factory, settings.engine_cache_max_rows, clock)
    engine_service = EngineService(
        interactive_engine_factory or open_interactive_stockfish,
        eval_cache,
        workers=settings.engine_interactive_workers,
        queue_limit=settings.engine_interactive_queue,
        time_limit=settings.engine_interactive_time_limit,
        utc_clock=clock,
    )
    deep_service = DeepAnalysisService(
        deep_engine_factory or open_deep_stockfish,
        eval_cache,
        engine_service.version,
        depth=settings.engine_deep_depth,
        multipv=settings.engine_deep_multipv,
        time_limit=settings.engine_deep_time_limit,
        queue_limit=settings.engine_deep_queue,
    )
    def open_bot_stockfish() -> StockfishEngine:
        return open_engine(settings.analysis_depth, threads=1)

    bot_service = BotService(bot_engine_factory or open_bot_stockfish)
    llm_config = resolve_config(settings)
    tips_manager = TipsManager(session_factory, llm_config, llm_client_factory, settings.tips_max, clock)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        index_manager.start()  # indexa em segundo plano as partidas já salvas
        class_count_manager.start()  # conta as classes das partidas analisadas (primeira subida ou regra nova)
        puzzle_manager.start()  # gera em segundo plano os puzzles do que já foi analisado
        try:
            yield
        finally:  # vale também se o desligamento for forçado (Ctrl+C duas vezes)
            engine_service.shutdown()  # o interativo é independente dos outros: para primeiro
            deep_service.shutdown()
            bot_service.shutdown()
            index_manager.stop()
            class_count_manager.stop()
            analysis_manager.shutdown()  # primeiro a análise: é ela quem liga a geração
            puzzle_manager.stop()  # depois a geração, que não religa mais
            tips_manager.stop()  # não espera o provedor: a thread é daemon
            # nenhum Stockfish fica rodando

    app = FastAPI(title="GoldFish", lifespan=lifespan)
    app.state.analysis_manager = analysis_manager
    app.state.index_manager = index_manager
    app.state.class_count_manager = class_count_manager
    app.state.engine_service = engine_service
    app.state.eval_cache = eval_cache
    app.state.deep_service = deep_service
    app.state.bot_service = bot_service
    app.state.puzzle_manager = puzzle_manager
    app.state.tips_manager = tips_manager
    app.state.summary_cache = SummaryCache()
    app.state.standing_cache = StandingCache()
    app.state.diagnosis_cache = DiagnosisCache()
    app.state.puzzle_params = puzzle_params
    app.state.clock = clock
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.sync_manager = SyncManager(session_factory, client_factory, clock)

    app.add_middleware(BodyLimit)
    app.add_middleware(RequestGuard, extra_hosts=settings.api_allowed_hosts)  # CSRF e DNS rebinding (app/security.py)
    register_error_handlers(app)
    for module in (health, sync, analysis, analysis_deep, bot, engine_api, stats, games, rating_partida, openings, repertoire, puzzles, training, tips, app_settings, export):
        app.include_router(module.router, prefix="/api")
    return app
