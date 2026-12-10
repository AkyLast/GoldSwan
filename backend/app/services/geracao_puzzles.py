"""Geração dos puzzles em segundo plano, numa thread, com UM motor.

Mesmo desenho do preenchimento do índice (services/preenchimento.py) e da fila de análise:

- não atrasa a subida: `start()` só dispara a thread e volta;
- convive com a sincronização e a análise (o SQLite aceita um escritor por vez) porque lê com a
  conexão fechada, usa o motor SEM transação aberta e grava cada partida numa transação curta;
- retomável e idempotente: a partida só ganha `puzzle_version` junto com seus puzzles, na mesma
  transação. Interrompido a qualquer momento, recomeça do que falta;
- das partidas mais recentes para as mais antigas, para o treino ficar útil logo.

Regra anticorrida (não quebrar): a thread só decide que acabou DENTRO do `_lock`, depois de olhar
o banco de novo; `start()` usa o mesmo `_lock`. Assim, uma partida que a análise termina no
instante em que a thread está encerrando não fica esquecida.
"""

import logging
import threading
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.clock import utcnow
from app.db.models import Game, GameAnalysis
from app.schemas import PuzzleGeneration
from app.services.puzzles import PuzzleParams, StaleAnalysis, build_game_puzzles, load_game, save_game_puzzles
from app.services.stockfish import EngineCrashed, EngineNotFound, LineEngine

logger = logging.getLogger(__name__)

CLEAN_EXIT = "clean"  # sentinela: nada pendente, a thread já se encerrou sob o _lock
MAX_CONSECUTIVE_FAILURES = 3
SHUTDOWN_TIMEOUT = 5


class PuzzleManager:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        engine_factory: Callable[[], LineEngine],
        params: PuzzleParams,
        username: str | None,
        clock: Callable[[], datetime] = utcnow,
    ):
        self._session_factory = session_factory
        self._engine_factory = engine_factory
        self._params = params
        self._username = username.lower() if username else None
        self._clock = clock

        self._lock = threading.Lock()  # protege _state, _error, _skipped, _thread, _closed, _engine
        self._state = "idle"
        self._error: str | None = None
        self._skipped = 0
        self._thread: threading.Thread | None = None
        self._closed = False  # depois do stop() (desligamento) nada mais liga
        self._stop = threading.Event()
        self._engine: LineEngine | None = None

    def start(self) -> None:
        """Dispara a geração se houver o que fazer. Volta na hora e pode ser chamado a qualquer momento."""
        with self._lock:
            if self._closed or self._thread is not None:
                return  # desligando, ou já roda: ela mesma vê o que chegou antes de encerrar
            self._stop.clear()
            # antes da thread: ninguém vê "idle" com pendências
            self._state, self._error, self._skipped = "running", None, 0
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Desligamento: para depois da posição em andamento, fecha o motor e não liga mais."""
        with self._lock:
            self._closed = True
        self._stop.set()
        self.wait(SHUTDOWN_TIMEOUT)
        with self._lock:
            thread = self._thread
        if thread is not None and thread.is_alive():  # motor travado: fecha à força
            self._close_engine()
            thread.join(SHUTDOWN_TIMEOUT)

    def wait(self, timeout: float | None = None) -> bool:
        """Espera a thread terminar (útil em testes)."""
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)
            return not thread.is_alive()
        return True

    def state(self) -> str:
        """Só o estado (`idle`, `running`, `failed`), sem consultar o banco."""
        with self._lock:
            return self._state

    def status(self, session: Session, username: str) -> PuzzleGeneration:
        # O estado é lido ANTES das contagens: se já diz "idle", a contagem é a final.
        with self._lock:
            state, error, skipped = self._state, self._error, self._skipped
        done = (GameAnalysis.status == "done") & (Game.username == username.lower())
        base = select(func.count()).select_from(GameAnalysis).join(Game, Game.id == GameAnalysis.game_id).where(done)
        total = session.scalar(base)
        pending = session.scalar(base.where(GameAnalysis.puzzle_version != self._params.version))
        return PuzzleGeneration(state=state, total=total, pending=pending, error=error, skipped=skipped)

    # --- executado na thread de background ---

    def _run(self) -> None:
        try:
            error = self._fill()
        except Exception:
            logger.exception("A geração de puzzles parou")
            error = "internal_error"
        if error != CLEAN_EXIT:  # no encerramento limpo, _fill já liberou a vaga dentro do lock
            self._close_engine()
            self._finish(error)

    def _finish(self, error: str | None, skipped: int = 0) -> None:
        with self._lock:
            self._thread = None  # a partir daqui start() pode disparar outra thread
            self._state = "failed" if error else "idle"
            self._error, self._skipped = error, skipped

    def _fill(self) -> str | None:
        """Processa as pendentes. Devolve o código do erro que a encerrou, `CLEAN_EXIT` ou None (parada)."""
        skipped: set[int] = set()  # partidas que falharam nesta execução: tenta na próxima
        failures = 0  # partidas puladas SEGUIDAS
        generated = 0
        while not self._stop.is_set():
            game_id = self._next_pending(skipped)
            if game_id is None:
                self._close_engine()  # fecha ANTES do lock: encerrar o processo pode demorar
                with self._lock:
                    # Olha de novo com o lock: start() espera a gente soltá-lo. Se chegou partida
                    # nova, o motor é reaberto sob demanda.
                    if self._next_pending(skipped) is None:
                        self._thread = None
                        if skipped:
                            self._state, self._error, self._skipped = "failed", "games_skipped", len(skipped)
                        else:
                            self._state, self._error, self._skipped = "idle", None, 0
                        if generated:
                            logger.info("Puzzles: %s partidas processadas", generated)
                        return CLEAN_EXIT
                continue
            try:
                self._process(game_id)
                generated += 1
                failures = 0
            except EngineNotFound:
                logger.warning("Stockfish não encontrado para gerar puzzles", exc_info=True)
                return "engine_not_found"
            except EngineCrashed:
                logger.warning("O motor falhou duas vezes na partida %s: pulada", game_id, exc_info=True)
                skipped.add(game_id)
                failures += 1
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    return "engine_crashed"
            except Exception:
                logger.exception("Falha ao gerar puzzles da partida %s: pulada", game_id)
                skipped.add(game_id)
                failures += 1
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    return "internal_error"
        return None  # mandaram parar

    def _next_pending(self, skipped: set[int]) -> int | None:
        query = (
            select(GameAnalysis.game_id)
            .join(Game, Game.id == GameAnalysis.game_id)
            .where(
                GameAnalysis.status == "done",
                GameAnalysis.puzzle_version != self._params.version,
                Game.username == self._username,
            )
            .order_by(Game.end_time.desc(), Game.id.desc())
            .limit(1)
        )
        if skipped:
            query = query.where(GameAnalysis.game_id.not_in(skipped))
        with self._session_factory() as session:
            return session.scalar(query)

    def _process(self, game_id: int) -> None:
        with self._session_factory() as session:
            data = load_game(session, game_id)
        if data is None:
            return  # a partida sumiu ou perdeu a análise no meio: não há o que fazer
        now = self._clock().replace(tzinfo=None)
        for attempt in (1, 2):  # motor que cai: tenta de novo uma vez, com um motor novo
            try:
                if self._engine is None:
                    self._engine = self._engine_factory()
                built = build_game_puzzles(data, self._params, self._engine, now, self._stop.is_set)
                break
            except EngineCrashed:
                self._close_engine()
                if attempt == 2:
                    raise
        if built is None:
            return  # mandaram parar: nada é gravado, a partida segue pendente
        try:
            with self._session_factory.begin() as session:
                save_game_puzzles(session, game_id, built, self._params.version, data.analyzed_at)
        except StaleAnalysis:
            logger.info("Partida %s foi reanalisada durante a geração: volta para a fila", game_id)

    def _close_engine(self) -> None:
        with self._lock:
            engine, self._engine = self._engine, None
        if engine is not None:  # fora do lock: encerrar o processo pode demorar
            try:
                engine.close()
            except Exception:
                logger.warning("Falha ao fechar o motor dos puzzles", exc_info=True)
