"""Análise em background: uma fila de partidas e alguns motores em paralelo.

Cada partida é gravada em uma transação ao terminar. A fila é montada com as
partidas sem linha em game_analyses, por isso parar e recomeçar não perde trabalho.
"""

import logging
import threading
from collections import deque
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.clock import utcnow
from app.db.models import Game, GameAnalysis, Move
from app.schemas import AnalysisError, AnalysisParams, AnalysisProgress, AnalysisStatus, EngineInfo
from app.services.analise import AnalysisStopped, InvalidGame, analyze_game
from app.services.stockfish import ChessEngine, EngineCrashed, EngineNotFound

logger = logging.getLogger(__name__)

MAX_CONSECUTIVE_CRASHES = 3  # partidas seguidas derrubando o motor: o problema é o motor
SHUTDOWN_TIMEOUT = 10

ERROR_MESSAGES = {
    "engine_not_found": "Stockfish não encontrado. Instale-o ou defina STOCKFISH_PATH no .env.",
    "engine_failed": "O Stockfish falhou várias vezes seguidas. Veja o log do servidor.",
    "internal_error": "Falha inesperada durante a análise. Veja o log do servidor.",
}


class AnalysisInProgress(Exception):
    pass


class EngineSlot:
    """O motor de uma thread: aberto quando preciso e descartado se falhar."""

    def __init__(self, factory: Callable[[], ChessEngine]):
        self._factory = factory
        self.engine: ChessEngine | None = None

    def get(self) -> ChessEngine:
        if self.engine is None:
            self.engine = self._factory()
        return self.engine

    def close(self) -> None:
        engine, self.engine = self.engine, None
        if engine is not None:
            try:
                engine.close()
            except Exception:
                logger.warning("Falha ao fechar o motor", exc_info=True)


class AnalysisManager:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        engine_factory: Callable[[], ChessEngine],
        depth: int,
        workers: int,
        clock: Callable[[], datetime] = utcnow,
    ):
        self._session_factory = session_factory
        self._engine_factory = engine_factory
        self._depth = depth
        self._workers = workers
        self._clock = clock

        self._start_lock = threading.Lock()  # um start() por vez
        self._lock = threading.Lock()  # protege o estado abaixo, usado por várias threads
        self._status = AnalysisStatus(engine=EngineInfo(available=False, version=None, depth=depth))
        self._pending: deque[int] = deque()
        self._stop = threading.Event()
        self._fatal_error: str | None = None
        self._crashes = 0
        self._slots: list[EngineSlot] = []
        self._thread: threading.Thread | None = None
        self._engine_version: str | None = None

    # --- chamados pela API ---

    def start(
        self, username: str, limit: int, time_class: str | None, retry_failed: bool
    ) -> AnalysisStatus:
        with self._start_lock:
            with self._lock:
                if self._status.state in ("running", "stopping"):
                    raise AnalysisInProgress
            try:
                self._probe_engine()  # falha antes de responder 202
            except EngineNotFound as error:
                logger.warning("Stockfish não encontrado: %s", error)
                raise
            game_ids = self._select_games(username, limit, time_class, retry_failed)

            with self._lock:
                self._pending = deque(game_ids)
                self._stop.clear()
                self._fatal_error = None
                self._crashes = 0
                self._status = AnalysisStatus(
                    state="running",
                    started_at=self._clock(),
                    params=AnalysisParams(limit=limit, time_class=time_class, retry_failed=retry_failed),
                    progress=AnalysisProgress(games_total=len(game_ids)),
                    engine=self._status.engine,
                )
                initial = self._status.model_copy(deep=True)  # copiado antes de as threads mexerem
                self._thread = threading.Thread(target=self._run, daemon=True)
                self._thread.start()
        return self._complete(initial, username)

    def stop(self, username: str | None) -> AnalysisStatus:
        self._request_stop()
        return self.status(username)

    def status(self, username: str | None) -> AnalysisStatus:
        if self._engine_version is None:
            try:
                self._probe_engine()  # só o sucesso fica guardado: instalar depois funciona
            except EngineNotFound:
                pass
        with self._lock:
            status = self._status.model_copy(deep=True)
        return self._complete(status, username)

    def wait(self, timeout: float | None = None) -> None:
        """Espera a análise em andamento terminar (útil em testes)."""
        if self._thread:
            self._thread.join(timeout)

    def shutdown(self) -> None:
        """Chamado quando o servidor desliga: para a análise e fecha os motores."""
        self._request_stop()
        self.wait(SHUTDOWN_TIMEOUT)
        if self._thread and self._thread.is_alive():  # algum motor travado: encerra à força
            for slot in list(self._slots):
                slot.close()
            self.wait(SHUTDOWN_TIMEOUT)

    # --- apoio ---

    def _request_stop(self) -> None:
        with self._lock:
            if self._status.state == "running":
                self._status.state = "stopping"
                self._stop.set()

    def _probe_engine(self) -> None:
        """Abre e fecha um motor para saber se funciona e qual é a versão."""
        slot = EngineSlot(self._engine_factory)
        try:
            version = slot.get().name
        except EngineNotFound:
            self._set_engine(None)
            raise
        finally:
            slot.close()
        self._set_engine(version)

    def _set_engine(self, version: str | None) -> None:
        with self._lock:
            self._engine_version = version
            self._status.engine = EngineInfo(
                available=version is not None, version=version, depth=self._depth
            )

    def _complete(self, status: AnalysisStatus, username: str | None) -> AnalysisStatus:
        """Preenche o que vem do banco."""
        if username:
            with self._session_factory() as session:
                status.pending_games = session.scalar(
                    select(func.count())
                    .select_from(Game)
                    .outerjoin(GameAnalysis)
                    .where(Game.username == username.lower(), GameAnalysis.game_id.is_(None))
                )
        return status

    def _select_games(
        self, username: str, limit: int, time_class: str | None, retry_failed: bool
    ) -> list[int]:
        pending = GameAnalysis.game_id.is_(None)
        if retry_failed:
            pending = pending | (GameAnalysis.status == "failed")
        query = (
            select(Game.id)
            .outerjoin(GameAnalysis)
            .where(Game.username == username.lower(), pending)
            .order_by(Game.end_time.desc(), Game.id.desc())  # mais recentes primeiro
            .limit(limit)
        )
        if time_class:
            query = query.where(Game.time_class == time_class)
        with self._session_factory() as session:
            return list(session.scalars(query))

    # --- executado nas threads de background ---

    def _run(self) -> None:
        self._slots = [EngineSlot(self._engine_factory) for _ in range(self._workers)]
        threads = [
            threading.Thread(target=self._worker, args=(slot,), daemon=True) for slot in self._slots
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self._finish()

    def _worker(self, slot: EngineSlot) -> None:
        try:
            while not self._stop.is_set():
                with self._lock:
                    if not self._pending:
                        break
                    game_id = self._pending.popleft()
                self._process(game_id, slot)
        except EngineNotFound:
            logger.warning("Stockfish deixou de ser encontrado", exc_info=True)
            self._set_engine(None)
            self._abort("engine_not_found")
        except Exception:
            logger.exception("Falha na análise")
            self._abort("internal_error")
        finally:
            slot.close()  # o processo do Stockfish nunca sobra

    def _process(self, game_id: int, slot: EngineSlot) -> None:
        with self._session_factory() as session:
            pgn = session.scalar(select(Game.pgn).where(Game.id == game_id))

        for attempt in (1, 2):
            try:
                engine = slot.get()
                moves = analyze_game(game_id, pgn, engine, self._stop.is_set)
            except AnalysisStopped:
                return  # a partida em andamento é descartada
            except InvalidGame as error:
                logger.warning("Partida %s não analisada: %s", game_id, error)
                self._save(game_id, engine.name, [], error=str(error))
                return
            except EngineCrashed as error:
                slot.close()  # a próxima tentativa abre um motor novo
                if self._stop.is_set():
                    return
                logger.warning("Motor falhou na partida %s (tentativa %s): %s", game_id, attempt, error)
                if attempt == 2:
                    self._save(game_id, engine.name, [], error=f"o motor falhou: {error}")
                    self._count_crash()
            else:
                self._save(game_id, engine.name, moves)
                with self._lock:
                    self._crashes = 0
                return

    def _save(self, game_id: int, version: str, moves: list[Move], error: str | None = None) -> None:
        """Grava a partida inteira em uma única transação curta."""
        with self._session_factory.begin() as session:
            session.execute(delete(Move).where(Move.game_id == game_id))
            session.merge(
                GameAnalysis(
                    game_id=game_id,
                    status="failed" if error else "done",
                    error=error,
                    engine_version=version,
                    depth=self._depth,
                    analyzed_at=self._clock().replace(tzinfo=None),
                )
            )
            session.add_all(moves)
        with self._lock:
            if error:
                self._status.progress.games_failed += 1
            else:
                self._status.progress.games_done += 1

    def _count_crash(self) -> None:
        with self._lock:
            self._crashes += 1
            too_many = self._crashes >= MAX_CONSECUTIVE_CRASHES
        if too_many:
            self._abort("engine_failed")

    def _abort(self, error_code: str) -> None:
        with self._lock:
            self._fatal_error = self._fatal_error or error_code
            self._stop.set()  # as outras threads também param

    def _finish(self) -> None:
        with self._lock:
            progress = self._status.progress
            finished_all = progress.games_done + progress.games_failed == progress.games_total
            if self._fatal_error:
                self._status.state = "failed"
                self._status.error = AnalysisError(
                    code=self._fatal_error, message=ERROR_MESSAGES[self._fatal_error]
                )
            elif self._stop.is_set() and not finished_all:
                self._status.state = "stopped"
            else:
                self._status.state = "completed"
            self._status.finished_at = self._clock()
