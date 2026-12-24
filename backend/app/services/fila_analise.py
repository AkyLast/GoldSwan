"""Análise em background: uma fila de partidas e alguns motores em paralelo.

Cada partida é gravada em uma transação ao terminar. A fila é montada com as
partidas sem linha em game_analyses, por isso parar e recomeçar não perde trabalho.

Há dois tipos de trabalho na mesma fila: analisar uma partida nova e COMPLETAR uma partida já analisada
(só as colunas da classificação completa; ver docs/API.md, "Etapa 9"). `_completing` diz quais partidas da
fila são do segundo tipo. Uma partida sendo completada continua `done` para quem consulta.

Regra que evita corridas: a fila (_pending), as partidas nos motores (_current), o
número de threads (_active) e o estado só mudam com _lock. Assim, uma thread decidir
sair e um pedido novo entrar na fila nunca acontecem ao mesmo tempo.
"""

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime

import chess
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.clock import utcnow
from app.db.models import Game, GameAnalysis, Move
from app.logging_setup import _hide
from app.schemas import AnalysisError, AnalysisParams, AnalysisProgress, AnalysisStatus, EngineInfo
from app.services.analise import (
    CURRENT_ANALYSIS_VERSION, AnalysisStopped, GameWork, InvalidGame, KnownMove, MoveExtras, analyze_game, complete_game,
    is_measurable, recheck_sacrifices,
)
from app.services.classes import ClassRules
from app.services.classificador import Evaluation
from app.services.contagem_classes import analysis_columns, failed_columns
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
        on_game_analyzed: Callable[[], None] | None = None,
        default_mode: str = "full",
        class_rules: ClassRules = ClassRules(),
    ):
        self._class_rules = class_rules  # a contagem de classes guardada junto com a análise (etapa 10)
        self._default_mode = default_mode
        self._on_game_analyzed = on_game_analyzed  # chamado depois do commit de cada partida `done`
        self._session_factory = session_factory
        self._engine_factory = engine_factory
        self._depth = depth
        self._workers = workers
        self._clock = clock

        self._start_lock = threading.Lock()  # um pedido de início por vez
        self._lock = threading.Lock()  # protege o estado abaixo, usado por várias threads
        self._status = AnalysisStatus(engine=EngineInfo(available=False, version=None, depth=depth))
        self._pending: deque[int] = deque()  # fila: a próxima é a da esquerda
        self._current: set[int] = set()  # partidas que estão em um motor agora
        self._completing: set[int] = set()  # das partidas acima (e da fila), as que só serão completadas
        self._job_modes: dict[int, str] = {}  # modo de cada partida pedida avulsa: o do pedido ou o padrão do .env, nunca o da execução em andamento
        self._progress: dict[int, tuple[int, int, float]] = {}
        self._active = 0  # threads de análise vivas
        self._slots: set[EngineSlot] = set()
        self._stop = threading.Event()
        self._done = threading.Event()  # ligado quando não há execução em andamento
        self._done.set()
        self._fatal_error: str | None = None
        self._crashes = 0
        self._engine_version: str | None = None

    # --- chamados pela API ---

    def start(
        self, username: str, limit: int, time_class: str | None, retry_failed: bool, mode: str | None = None
    ) -> AnalysisStatus:
        with self._start_lock:
            with self._lock:
                if self._is_running():
                    raise AnalysisInProgress
            self._check_engine()
            game_ids = self._select_games(username, limit, time_class, retry_failed)
            params = AnalysisParams(
                limit=limit, time_class=time_class, retry_failed=retry_failed, mode=mode or self._default_mode
            )
            initial = self._begin_run(game_ids, params)
        return self._complete(initial, username)

    def start_completion(self, username: str, limit: int, time_class: str | None) -> AnalysisStatus:
        """Completa a classificação das partidas `done` da versão 1 (mais recentes primeiro)."""
        with self._start_lock:
            with self._lock:
                if self._is_running():
                    raise AnalysisInProgress
            self._check_engine()
            game_ids = self._select_games_to_complete(username, limit, time_class)
            params = AnalysisParams(
                limit=limit, time_class=time_class, retry_failed=False, mode="full", kind="complete"
            )
            initial = self._begin_run(game_ids, params, completing=set(game_ids))
        return self._complete(initial, username)

    def request_game(
        self, game_id: int, username: str, mode: str | None = None
    ) -> tuple[str, AnalysisStatus]:
        """Pede a análise de uma partida. Devolve a situação dela e o estado da fila.

        Com `mode="full"` explícito, uma partida já analisada na versão 1 é completada.
        Quem chama já conferiu que a partida existe e é do usuário.
        """
        with self._start_lock:
            with self._lock:
                outcome, kind = self._prioritize(game_id, mode)
            if outcome is None:  # fila parada: execução só com esta partida
                self._check_engine()
                params = AnalysisParams(
                    limit=1, time_class=None, retry_failed=True, mode=mode or self._default_mode, kind=kind
                )
                self._begin_run([game_id], params, completing={game_id} if kind == "complete" else set())
                outcome = "queued"
        return outcome, self.status(username)

    def queue_states(self) -> dict[int, str]:
        """Partidas de ANÁLISE NOVA na fila ("queued") ou em um motor ("analyzing").

        Leia ISTO ANTES de consultar o banco: uma partida só sai daqui depois de gravada.
        """
        with self._lock:
            states = dict.fromkeys(self._pending, "queued")
            states.update(dict.fromkeys(self._current, "analyzing"))
            return {game_id: state for game_id, state in states.items() if game_id not in self._completing}

    def completion_states(self) -> dict[int, str]:
        """Partidas já analisadas que estão sendo completadas ("queued" ou "analyzing"). Leia antes do banco."""
        with self._lock:
            states = dict.fromkeys(self._pending, "queued")
            states.update(dict.fromkeys(self._current, "analyzing"))
            return {game_id: state for game_id, state in states.items() if game_id in self._completing}

    def work_of(self, game_id: int) -> GameWork | None:
        with self._lock:
            if game_id in self._current:
                done, total, started = self._progress.get(game_id, (None, None, None))
                elapsed = None if started is None else time.monotonic() - started
                return GameWork("analyzing", game_id in self._completing, None, done, total, elapsed)
            if game_id in self._pending:
                position = list(self._pending).index(game_id) + 1
                return GameWork("queued", game_id in self._completing, position, None, None, None)
            return None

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

    def state(self) -> str:
        """Só o estado da análise, sem abrir motor nem consultar o banco."""
        with self._lock:
            return self._status.state

    def wait(self, timeout: float | None = None) -> bool:
        """Espera a análise em andamento terminar (útil em testes)."""
        return self._done.wait(timeout)

    def shutdown(self) -> None:
        """Chamado quando o servidor desliga: para a análise e fecha os motores."""
        self._request_stop()
        if not self._done.wait(SHUTDOWN_TIMEOUT):  # algum motor travado: encerra à força
            with self._lock:
                slots = list(self._slots)
            for slot in slots:
                slot.close()
            self._done.wait(SHUTDOWN_TIMEOUT)

    # --- apoio ---

    def _request_stop(self) -> None:
        with self._lock:
            if self._status.state == "running":
                self._status.state = "stopping"
                self._stop.set()
                self._pending.clear()  # cancela a fila, inclusive pedidos avulsos

    def _is_running(self) -> bool:
        return self._status.state in ("running", "stopping")

    def _check_engine(self) -> None:
        """Falha antes de aceitar o pedido se o motor não abrir."""
        try:
            self._probe_engine()
        except EngineNotFound as error:
            logger.warning("Stockfish não encontrado: %s", error)
            raise

    def _begin_run(
        self, game_ids: list[int], params: AnalysisParams, completing: set[int] | None = None
    ) -> AnalysisStatus:
        with self._lock:
            self._pending = deque(game_ids)
            self._current.clear()
            self._progress.clear()
            self._completing = set(completing or ())
            self._job_modes.clear()
            self._stop.clear()
            self._done.clear()
            self._fatal_error = None
            self._crashes = 0
            self._status = AnalysisStatus(
                state="running",
                started_at=self._clock(),
                params=params,
                progress=AnalysisProgress(games_total=len(game_ids)),
                engine=self._status.engine,
            )
            initial = self._status.model_copy(deep=True)  # copiado antes de as threads mexerem
            # Ao menos uma thread, mesmo sem partidas: é ela que encerra a execução.
            for _ in range(max(1, min(self._workers, len(game_ids)))):
                self._spawn_worker()
        return initial

    def _prioritize(self, game_id: int, mode: str | None) -> tuple[str | None, str]:
        """Chamado com _lock. Devolve (situação, tipo de trabalho: "new" ou "complete").

        Situação None: não há execução e é preciso começar uma.
        """
        if game_id in self._current:
            if self._stop.is_set():
                raise AnalysisInProgress
            return "analyzing", "complete" if game_id in self._completing else "new"
        # Fora da fila e dos motores, o banco já tem o resultado final.
        with self._session_factory() as session:
            analysis = session.get(GameAnalysis, game_id)
        kind = "new"
        if analysis and analysis.status == "done":
            if mode != "full" or analysis.analysis_version >= 2:
                return "done", kind  # não há reanálise
            kind = "complete"
        if not self._is_running():
            return None, kind
        if self._stop.is_set():  # parando (a pedido ou por falha): o pedido se perderia
            raise AnalysisInProgress

        if game_id in self._pending:
            self._pending.remove(game_id)
        else:
            self._status.progress.games_total += 1
        self._pending.appendleft(game_id)
        if kind == "complete":
            self._completing.add(game_id)
        else:
            self._job_modes[game_id] = mode or self._default_mode
        if self._active < self._workers:  # alguma thread já tinha saído por falta de trabalho
            self._spawn_worker()
        return "queued", kind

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
                status.pending_review = session.scalar(
                    select(func.count())
                    .select_from(Game)
                    .join(GameAnalysis)
                    .where(
                        Game.username == username.lower(),
                        GameAnalysis.status == "done",
                        GameAnalysis.analysis_version < 2,
                    )
                )
                status.pending_sacrifice = session.scalar(
                    select(func.count())
                    .select_from(Game)
                    .join(GameAnalysis)
                    .where(
                        Game.username == username.lower(),
                        GameAnalysis.status == "done",
                        GameAnalysis.analysis_version == 2,
                    )
                ) + len(self._forced_mate_games(session, username))
        return status

    def _forced_mate_games(self, session: Session, username: str) -> set[int]:
        rules = self._class_rules
        rows = session.execute(
            select(
                Move.game_id, Move.fen_before, Move.uci, Move.sacrifice_value, Move.eval_before_cp, Move.eval_before_mate,
                Move.eval_after_cp, Move.eval_after_mate, Move.eval_second_cp, Move.eval_second_mate,
            )
            .join(GameAnalysis, GameAnalysis.game_id == Move.game_id)
            .join(Game, Game.id == Move.game_id)
            .where(
                Game.username == username.lower(),
                GameAnalysis.status == "done",
                GameAnalysis.analysis_version == CURRENT_ANALYSIS_VERSION,
                Move.sacrifice_value >= rules.brilliant_min_sacrifice,
                Move.sacrifice_depth.is_(None),
                Move.eval_before_mate.is_not(None),
                Move.uci == Move.best_uci,
                Move.eval_second_cp.is_not(None) | Move.eval_second_mate.is_not(None),
            )
        )
        return {
            game_id
            for game_id, fen, uci, value, before_cp, before_mate, after_cp, after_mate, second_cp, second_mate in rows
            if is_measurable(
                chess.Board(fen), chess.Move.from_uci(uci), value, Evaluation(before_cp, before_mate),
                Evaluation(after_cp, after_mate), rules, Evaluation(second_cp, second_mate),
            )
        }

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

    def _select_games_to_complete(self, username: str, limit: int, time_class: str | None) -> list[int]:
        with self._session_factory() as session:
            mate_games = self._forced_mate_games(session, username)
        query = (
            select(Game.id)
            .join(GameAnalysis)
            .where(
                Game.username == username.lower(),
                GameAnalysis.status == "done",
                (GameAnalysis.analysis_version < CURRENT_ANALYSIS_VERSION) | Game.id.in_(mate_games),
            )
            .order_by(Game.end_time.desc(), Game.id.desc())
            .limit(limit)
        )
        if time_class:
            query = query.where(Game.time_class == time_class)
        with self._session_factory() as session:
            return list(session.scalars(query))

    # --- executado nas threads de background ---

    def _spawn_worker(self) -> None:
        """Chamado com _lock."""
        slot = EngineSlot(self._engine_factory)
        self._slots.add(slot)
        self._active += 1
        threading.Thread(target=self._worker, args=(slot,), daemon=True).start()

    def _worker(self, slot: EngineSlot) -> None:
        while True:
            game_id = self._take_next()
            if game_id is not None:
                outcome = None
                try:
                    outcome = self._process(game_id, slot)
                except EngineNotFound:
                    logger.warning("Stockfish deixou de ser encontrado", exc_info=True)
                    self._set_engine(None)
                    self._abort("engine_not_found")
                except Exception:
                    logger.exception("Falha na análise")
                    self._abort("internal_error")
                finally:
                    self._release(game_id, outcome)
                continue

            slot.close()  # o processo do Stockfish nunca sobra
            with self._lock:
                if self._pending and not self._stop.is_set():
                    continue  # chegou um pedido enquanto o motor fechava
                self._slots.discard(slot)
                self._active -= 1
                if self._active == 0:
                    self._finish()
                return

    def _take_next(self) -> int | None:
        with self._lock:
            if self._stop.is_set() or not self._pending:
                return None
            game_id = self._pending.popleft()
            self._current.add(game_id)  # sai da fila e entra no motor de uma vez só
            return game_id

    def _release(self, game_id: int, outcome: str | None) -> None:
        """ÚNICO lugar em que uma partida sai de _current.

        Vem depois do commit, e o contador muda junto com a situação.
        """
        with self._lock:
            self._current.discard(game_id)
            self._progress.pop(game_id, None)
            self._completing.discard(game_id)
            self._job_modes.pop(game_id, None)
            if outcome == "done":
                self._status.progress.games_done += 1
            elif outcome == "failed":
                self._status.progress.games_failed += 1

    def _process(self, game_id: int, slot: EngineSlot) -> str | None:
        """Analisa (ou completa) e grava. Devolve "done", "failed" ou None (descartada)."""
        with self._lock:
            completing = game_id in self._completing
            mode = self._job_modes.get(game_id) or self._status.params.mode
        with self._session_factory() as session:
            pgn = session.scalar(select(Game.pgn).where(Game.id == game_id))
            analysis = session.get(GameAnalysis, game_id) if completing else None
            known = self._known_moves(session, game_id) if completing else []
        if completing and (
            analysis is None or analysis.status != "done" or analysis.analysis_version > CURRENT_ANALYSIS_VERSION
        ):
            return None  # já foi analisada de novo ou completada por outro caminho
        seen_at = analysis.analyzed_at if analysis else None
        rechecking = completing and analysis.analysis_version >= 2

        def record_progress(done: int, total: int) -> None:
            with self._lock:
                started = self._progress[game_id][2] if done and game_id in self._progress else time.monotonic()
                self._progress[game_id] = (done, total, started)

        for attempt in (1, 2):
            try:
                if not rechecking:
                    engine = slot.get()
                if completing and not rechecking and analysis.engine_version != engine.name:
                    completing, mode = False, "full"
                    with self._lock:
                        self._completing.discard(game_id)
                if rechecking:
                    extras = recheck_sacrifices(pgn, known, slot.get, self._stop.is_set, record_progress, self._class_rules)
                elif completing:
                    extras = complete_game(
                        pgn, known, engine, self._depth, self._stop.is_set, record_progress, self._class_rules
                    )
                else:
                    moves = analyze_game(
                        game_id, pgn, engine, self._stop.is_set, mode, self._depth, record_progress,
                        self._class_rules, known=known if analysis is not None else None,
                    )
            except AnalysisStopped:
                return None  # a partida em andamento é descartada
            except InvalidGame as error:
                logger.warning("Partida %s não analisada: %s", game_id, error)
                if analysis is None:
                    self._save(game_id, engine.name, [], error=str(error))
                return "failed"
            except EngineCrashed as error:
                slot.close()  # a próxima tentativa abre um motor novo
                if self._stop.is_set():
                    return None
                logger.warning(
                    "Motor falhou na partida %s (tentativa %s), %s: %s",
                    game_id, attempt, type(error.__cause__ or error).__name__, _hide(str(error)),
                )
                if attempt == 2:
                    if analysis is None:
                        self._save(game_id, engine.name, [], error=f"o motor falhou: {error}")
                    self._count_crash()
                    return "failed"
            else:
                if completing:
                    if not self._save_completion(
                        game_id, seen_at, extras, rechecking, analysis.analysis_version == CURRENT_ANALYSIS_VERSION
                    ):
                        return None  # a partida foi analisada de novo no meio: o resultado não vale
                else:
                    self._save(game_id, engine.name, moves, analysis_version=CURRENT_ANALYSIS_VERSION if mode == "full" else 1)
                with self._lock:
                    self._crashes = 0
                if not completing:
                    self._notify_analyzed()
                return "done"
        return None

    @staticmethod
    def _known_moves(session: Session, game_id: int) -> list[KnownMove]:
        rows = session.execute(
            select(
                Move.ply, Move.uci, Move.best_uci,
                Move.eval_before_cp, Move.eval_before_mate, Move.eval_after_cp, Move.eval_after_mate,
                Move.eval_second_cp, Move.eval_second_mate, Move.sacrifice_loss, Move.sacrifice_depth,
            ).where(Move.game_id == game_id).order_by(Move.ply)
        )
        return [
            KnownMove(
                ply, uci, best_uci, Evaluation(before_cp, before_mate), Evaluation(after_cp, after_mate),
                None if second_cp is None and second_mate is None else Evaluation(second_cp, second_mate),
                loss, depth,
            )
            for ply, uci, best_uci, before_cp, before_mate, after_cp, after_mate, second_cp, second_mate, loss, depth in rows
        ]

    def _save(
        self, game_id: int, version: str, moves: list[Move], error: str | None = None, analysis_version: int = 1
    ) -> None:
        """Grava a partida inteira em uma única transação curta.

        Análise completa (versão 2) grava também a contagem das classes e a precisão; rápida (versão 1) grava só a
        precisão e `failed` grava NULL EXPLÍCITO em todas (o `merge` mantém o valor antigo de uma coluna que não é
        informada).
        """
        with self._session_factory.begin() as session:
            session.execute(delete(Move).where(Move.game_id == game_id))
            counted = failed_columns()
            if not error:
                game = session.get(Game, game_id)
                counted = analysis_columns(game, {move.ply: move for move in moves}, self._class_rules, analysis_version)
            session.merge(
                GameAnalysis(
                    game_id=game_id,
                    status="failed" if error else "done",
                    error=error,
                    engine_version=version,
                    depth=self._depth,
                    analyzed_at=self._clock().replace(tzinfo=None),
                    puzzle_version="",  # análise nova: os puzzles da partida precisam ser refeitos
                    analysis_version=analysis_version,
                    **counted,
                )
            )
            session.add_all(moves)

    def _save_completion(
        self, game_id: int, seen_at: datetime, extras: dict[int, MoveExtras], rechecking: bool = False,
        already_current: bool = False,
    ) -> bool:
        """Grava SÓ as colunas novas, numa transação. False: a partida mudou (nova análise) e nada foi gravado.

        Quem decide é `analyzed_at`: uma análise nova o troca e o complemento, feito sobre a antiga, não vale mais.
        """
        with self._session_factory.begin() as session:
            claimed = session.execute(
                update(GameAnalysis)
                .where(
                    GameAnalysis.game_id == game_id,
                    GameAnalysis.status == "done",
                    GameAnalysis.analysis_version <= CURRENT_ANALYSIS_VERSION - (0 if already_current else 1),
                    GameAnalysis.analyzed_at == seen_at,
                )
                .values(analysis_version=CURRENT_ANALYSIS_VERSION)
            )
            if claimed.rowcount != 1:
                return False
            for ply, item in extras.items():
                values = dict(
                    sacrifice_value=item.sacrifice_value,
                    sacrifice_loss=item.sacrifice_loss,
                    sacrifice_depth=item.sacrifice_depth,
                )
                if not rechecking:
                    values.update(
                        eval_second_cp=item.second.cp if item.second else None,
                        eval_second_mate=item.second.mate if item.second else None,
                    )
                session.execute(update(Move).where(Move.game_id == game_id, Move.ply == ply).values(**values))
            session.flush()
            rows = {row.ply: row for row in session.scalars(select(Move).where(Move.game_id == game_id))}
            session.execute(  # a contagem das classes entra na mesma transação do complemento
                update(GameAnalysis)
                .where(GameAnalysis.game_id == game_id)
                .values(**analysis_columns(session.get(Game, game_id), rows, self._class_rules, CURRENT_ANALYSIS_VERSION))
            )
        return True

    def _notify_analyzed(self) -> None:
        if self._on_game_analyzed is None:
            return
        try:
            self._on_game_analyzed()
        except Exception:  # o aviso nunca pode derrubar a análise
            logger.exception("Falha ao avisar que a partida foi analisada")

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
            self._pending.clear()

    def _finish(self) -> None:
        """Chamado com _lock pela última thread, já com todos os motores fechados."""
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
        self._done.set()
