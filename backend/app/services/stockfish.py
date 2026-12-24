"""Conversa com o Stockfish (protocolo UCI, via python-chess).

Os testes podem trocar o motor por qualquer objeto com `name`, `new_game()`,
`evaluate(board)` e `close()`.
"""

import asyncio
import contextlib
import logging
import os
import shutil
import signal
import threading
import time
from collections.abc import Callable
from concurrent.futures import CancelledError
from dataclasses import dataclass
from typing import Protocol

import chess
import chess.engine

from app.logging_setup import _hide
from app.services.classificador import Evaluation

logger = logging.getLogger(__name__)

FALLBACK_PATH = "/usr/games/stockfish"  # onde o apt instala, fora do PATH de alguns usuários
HASH_MB = 64
# Trava de segurança por posição: na profundidade 12 a 15 nunca é atingida,
# mas faz um motor travado virar erro em vez de esperar para sempre.
POSITION_TIME_LIMIT = 30


class StopFlag:
    """Pedido de parada de uma busca: quem busca registra o que fazer quando ele chegar.

    Um `threading.Event` não bastaria: a busca fica bloqueada esperando o motor e precisa ser
    acordada (UCI `stop`) no instante do pedido, não só na próxima vez que olhar.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._set = False
        self._callbacks: list[Callable[[], None]] = []

    def is_set(self) -> bool:
        return self._set

    def set(self) -> None:
        with self._lock:
            if self._set:
                return
            self._set = True
            callbacks, self._callbacks = self._callbacks, []
        for callback in callbacks:  # fora do lock: pode demorar
            _call_safely(callback)

    def on_set(self, callback: Callable[[], None]) -> None:
        """Chama `callback` quando o pedido chegar (agora mesmo, se já chegou)."""
        with self._lock:
            if not self._set:
                self._callbacks.append(callback)
                return
        _call_safely(callback)


def _call_safely(callback: Callable[[], None]) -> None:
    """O `stop` de um motor que já morreu levanta erro; quem pede a parada não precisa saber."""
    try:
        callback()
    except Exception:
        logger.debug("O pedido de parada falhou (o motor já tinha terminado?)", exc_info=True)


class EngineNotFound(Exception):
    def __init__(self, message: str = "", reason: str | None = None):
        super().__init__(message)
        self.reason = reason


class EngineCrashed(Exception):
    pass


CPU_MESSAGE = "O Stockfish não roda nesta CPU: use o binário universal."
CPU_HINT = "not compatible with cpu"


def _crashed(error: Exception) -> EngineCrashed:
    return EngineCrashed(_hide(str(error)) or type(error).__name__)


@dataclass(frozen=True)
class PositionResult:
    evaluation: Evaluation
    best_move: chess.Move | None


@dataclass(frozen=True)
class LineResult:
    """Uma das melhores linhas de uma posição (MultiPV): avaliação das brancas e a variação."""

    evaluation: Evaluation
    pv: list[chess.Move]  # o primeiro lance é o da linha; nunca vazia
    depth: int | None = None


@dataclass(frozen=True)
class SearchLine:
    """Uma linha de uma busca do motor interativo. `depth` é a profundidade que ELA alcançou."""

    evaluation: Evaluation
    pv: list[chess.Move]  # o primeiro lance é o da linha; nunca vazia
    depth: int


class SearchEngine(Protocol):
    """O que o motor interativo pede ao Stockfish (os fakes dos testes também implementam)."""

    name: str

    def search(
        self, board: chess.Board, depth: int, multipv: int, time_limit: float, stop: StopFlag,
        root_moves: list[chess.Move] | None = None,
        publish: Callable[[list[SearchLine]], None] | None = None,
    ) -> list[SearchLine] | None: ...
    def close(self) -> None: ...


class DeepEngine(Protocol):
    name: str

    def deep_search(
        self, board: chess.Board, depth: int, multipv: int, time_limit: float, stop: StopFlag,
        publish: Callable[[list[SearchLine]], None],
    ) -> None: ...
    def kill(self) -> None: ...
    def close(self) -> None: ...


class ChessEngine(Protocol):
    """O que a análise das partidas pede ao motor (`evaluate_moves` e `evaluate_lines` só no modo completo)."""

    name: str

    def new_game(self) -> None: ...
    def evaluate(self, board: chess.Board) -> PositionResult: ...
    def evaluate_lines(self, board: chess.Board, count: int) -> list[LineResult]: ...
    def evaluate_lines_at(self, board: chess.Board, count: int, depth: int) -> list[LineResult]: ...
    def evaluate_moves(self, board: chess.Board, moves: list[chess.Move], depth: int) -> LineResult | None: ...
    def close(self) -> None: ...


class LineEngine(Protocol):
    """O que a geração de puzzles pede ao motor (o StockfishEngine cumpre os dois protocolos)."""

    name: str

    def new_game(self) -> None: ...
    def evaluate_lines(self, board: chess.Board, count: int) -> list[LineResult]: ...
    def evaluate_lines_at(self, board: chess.Board, count: int, depth: int) -> list[LineResult]: ...
    def evaluate_moves(self, board: chess.Board, moves: list[chess.Move], depth: int) -> LineResult | None: ...
    def close(self) -> None: ...


def to_evaluation(score: chess.engine.PovScore) -> Evaluation:
    white = score.white()
    if white.is_mate():
        return Evaluation(mate=white.mate())
    return Evaluation(cp=white.score())


class IterationBuilder:
    def __init__(self, count: int):
        self._count = count
        self._lines: dict[int, SearchLine] = {}
        self._published = 0

    def add(self, info: chess.engine.InfoDict) -> list[SearchLine] | None:
        if not info.get("pv") or "score" not in info or "depth" not in info:
            return None
        rank, depth = info.get("multipv", 1), info["depth"]
        if info.get("lowerbound") or info.get("upperbound"):
            self._lines.pop(rank, None)
            return None
        self._lines[rank] = SearchLine(to_evaluation(info["score"]), list(info["pv"]), depth)
        if rank != self._count or depth <= self._published:
            return None
        lines = [self._lines.get(number) for number in range(1, self._count + 1)]
        if any(line is None or line.depth != depth for line in lines):
            return None
        if len({line.pv[0] for line in lines}) != self._count:
            return None
        self._published = depth
        return lines


def _cause_name(error: EngineNotFound) -> str:
    return error.reason or type(error).__name__


def _not_found(error: Exception) -> EngineNotFound:
    reason = type(error).__name__
    if CPU_HINT in str(error):
        return EngineNotFound(CPU_MESSAGE, reason)
    return EngineNotFound(f"O Stockfish não abriu ({reason}).", reason)


def _on_engine_loop_error(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    error = context.get("exception")
    logger.warning("Erro na comunicação com o motor (%s): %s", type(error).__name__, _hide(str(context.get("message", ""))))
    if not isinstance(error, chess.engine.EngineError):
        return
    analysis = getattr(getattr(context.get("protocol"), "command", None), "analysis", None)
    if analysis is not None:
        with contextlib.suppress(asyncio.InvalidStateError):
            analysis.set_exception(chess.engine.EngineError())


class StockfishEngine:
    """Um processo do Stockfish. Sempre chame close() ao terminar."""

    def __init__(
        self, path: str | None, depth: int, threads: int = 1, hash_mb: int = HASH_MB, nice: int = 0,
        fallback_path: str | None = None,
    ):
        path = path or shutil.which("stockfish") or FALLBACK_PATH
        try:
            self._start(path, threads, hash_mb, nice)
        except EngineNotFound as error:
            if not fallback_path or fallback_path == path:
                raise
            logger.warning("O Stockfish principal não abriu (%s): usando a reserva", _cause_name(error))
            try:
                self._start(fallback_path, threads, hash_mb, nice)
            except EngineNotFound as fallback_error:
                logger.warning("A reserva do Stockfish também não abriu (%s)", _cause_name(fallback_error))
                raise error from None
        self.name = self._engine.id.get("name", "motor sem nome")
        self._limit = chess.engine.Limit(depth=depth, time=POSITION_TIME_LIMIT)
        self._game = object()

    def _start(self, path: str, threads: int, hash_mb: int, nice: int) -> None:
        # Com `nice` o motor já NASCE com a prioridade baixa e todas as threads dele herdam (setpriority no pid
        # depois só atinge a thread principal; a thread de busca, criada no setoption Threads, ficava em 0).
        nice_binary = shutil.which("nice") if nice > 0 else None
        command = [nice_binary, "-n", str(nice), path] if nice_binary else [path]
        if shutil.which(path) is None:
            raise _not_found(PermissionError() if os.path.exists(path) else FileNotFoundError())
        try:
            # setpgrp: o Ctrl+C no terminal não mata o motor antes de o app parar a análise.
            self._engine = chess.engine.SimpleEngine.popen_uci(command, setpgrp=True)
        except (OSError, chess.engine.EngineError, TimeoutError) as error:
            raise _not_found(error) from None
        loop = self._engine.protocol.loop
        loop.call_soon_threadsafe(loop.set_exception_handler, _on_engine_loop_error)
        try:
            self._engine.configure({"Threads": threads, "Hash": hash_mb})
            self._engine.ping()
        except (chess.engine.EngineError, TimeoutError, CancelledError) as error:
            self.close()
            raise _not_found(error) from None
        if nice > 0 and nice_binary is None:
            self._nice_every_thread(nice)  # sem o programa `nice` (raro): baixa uma por uma as threads que já existem

    def _nice_every_thread(self, nice: int) -> None:
        """Plano B do `nice`: cada thread (cada pasta de /proc/<pid>/task) tem a sua prioridade. Só Linux."""
        if not hasattr(os, "setpriority"):
            return
        try:
            threads = [int(name) for name in os.listdir(f"/proc/{self._pid()}/task")]
            for thread_id in threads:
                os.setpriority(os.PRIO_PROCESS, thread_id, nice)
        except (OSError, AttributeError, ValueError) as error:
            logger.warning("Não foi possível aplicar nice %s ao Stockfish: %s", nice, type(error).__name__)

    def _pid(self) -> int:
        return self._engine.protocol.transport.get_pid()

    def new_game(self) -> None:
        # Um objeto novo faz o python-chess mandar "ucinewgame" na próxima busca.
        self._game = object()

    def evaluate(self, board: chess.Board) -> PositionResult:
        # O board leva o histórico de lances, então o motor enxerga repetições.
        try:
            info = self._engine.analyse(board, self._limit, game=self._game)
            score = info["score"].white()
        except (chess.engine.EngineError, TimeoutError, CancelledError, KeyError) as error:
            raise _crashed(error) from error

        if score.is_mate():
            evaluation = Evaluation(mate=score.mate())
        else:
            evaluation = Evaluation(cp=score.score())
        moves = info.get("pv")
        return PositionResult(evaluation, moves[0] if moves else None)

    def evaluate_lines(self, board: chess.Board, count: int) -> list[LineResult]:
        """As `count` melhores linhas (MultiPV), da melhor para a pior.

        Vêm menos que `count` quando a posição tem poucos lances legais.
        """
        return self._lines(board, count, self._limit)

    def evaluate_lines_at(self, board: chess.Board, count: int, depth: int) -> list[LineResult]:
        return self._lines(board, count, chess.engine.Limit(depth=depth, time=POSITION_TIME_LIMIT))

    def _lines(self, board: chess.Board, count: int, limit: chess.engine.Limit) -> list[LineResult]:
        try:
            infos = self._engine.analyse(board, limit, multipv=count, game=self._game)
            return [
                LineResult(to_evaluation(info["score"]), list(info["pv"]), info.get("depth"))
                for info in infos
                if info.get("pv")
            ]
        except (chess.engine.EngineError, TimeoutError, CancelledError, KeyError) as error:
            raise _crashed(error) from error

    def evaluate_moves(self, board: chess.Board, moves: list[chess.Move], depth: int) -> LineResult | None:
        """A melhor linha entre APENAS os lances dados (`searchmoves`), numa profundidade própria.

        Com MultiPV a segunda linha recebe menos esforço e sai subavaliada; uma busca de uma linha
        só, restrita aos lances que interessam, tem o esforço inteiro.
        """
        try:
            info = self._engine.analyse(
                board,
                chess.engine.Limit(depth=depth, time=POSITION_TIME_LIMIT),
                root_moves=moves,
                game=self._game,
            )
            if not info.get("pv"):
                return None
            return LineResult(to_evaluation(info["score"]), list(info["pv"]))
        except (chess.engine.EngineError, TimeoutError, CancelledError, KeyError) as error:
            raise _crashed(error) from error

    def play_limited(self, board: chess.Board, elo: int, time_limit: float) -> chess.Move:
        try:
            result = self._engine.play(
                board, chess.engine.Limit(time=time_limit), game=object(),
                options={"UCI_LimitStrength": True, "UCI_Elo": elo},
            )
        except (chess.engine.EngineError, TimeoutError, CancelledError) as error:
            raise _crashed(error) from error
        if result.move is None:
            raise EngineCrashed("o motor não devolveu lance")
        return result.move

    def search(
        self, board: chess.Board, depth: int, multipv: int, time_limit: float, stop: StopFlag,
        root_moves: list[chess.Move] | None = None,
        publish: Callable[[list[SearchLine]], None] | None = None,
    ) -> list[SearchLine] | None:
        """Busca do motor interativo: as `multipv` melhores linhas, ou só entre `root_moves`.

        Usa `analysis()` (e não `analyse()`) porque só ele aceita `stop` no meio da busca.
        Devolve `None` se `stop` chegou (o resultado parcial não vale nada). Parada pelo tempo
        devolve as linhas que existem, cada uma com a profundidade que alcançou.
        """
        limit = chess.engine.Limit(depth=depth, time=time_limit)
        count = min(multipv, len(root_moves) if root_moves else board.legal_moves.count())
        builder = IterationBuilder(count) if publish is not None else None
        started = time.monotonic()
        try:
            # ucinewgame antes de cada busca: hash limpo, mesma posição dá o mesmo resultado.
            with self._engine.analysis(board, limit, multipv=multipv, root_moves=root_moves, game=object()) as analysis:
                stop.on_set(analysis.stop)
                for info in analysis:  # espera a busca acabar (o `stop` a acorda)
                    if builder is None or stop.is_set() or time.monotonic() - started >= time_limit:
                        continue
                    if lines := builder.add(info):
                        publish(lines)
                # Processo morto no meio da busca: o laço acima só termina, sem erro, com o que já veio (linhas
                # rasas). `wait()` é quem levanta EngineTerminatedError: sem ele a queda viraria "parou pelo tempo".
                analysis.wait()
                infos = list(analysis.multipv)
        except (chess.engine.EngineError, TimeoutError, CancelledError, KeyError) as error:
            raise _crashed(error) from error
        if stop.is_set():
            return None
        return [
            SearchLine(to_evaluation(info["score"]), list(info["pv"]), info.get("depth", 0))
            for info in infos
            if info.get("pv") and "score" in info
        ]

    def deep_search(
        self, board: chess.Board, depth: int, multipv: int, time_limit: float, stop: StopFlag,
        publish: Callable[[list[SearchLine]], None],
    ) -> None:
        builder = IterationBuilder(min(multipv, board.legal_moves.count()))
        limit = chess.engine.Limit(depth=depth, time=time_limit)
        started = time.monotonic()
        try:
            with self._engine.analysis(board, limit, multipv=multipv, game=object()) as analysis:
                stop.on_set(analysis.stop)
                for info in analysis:
                    if stop.is_set() or time.monotonic() - started >= time_limit:
                        continue
                    lines = builder.add(info)
                    if lines:
                        publish(lines)
                analysis.wait()
        except (chess.engine.EngineError, TimeoutError, CancelledError, KeyError) as error:
            raise _crashed(error) from error

    def kill(self) -> None:
        """Mata o processo (motor travado). A busca em andamento falha com EngineCrashed."""
        try:
            os.kill(self._pid(), signal.SIGKILL)
        except (OSError, AttributeError):
            pass

    def close(self) -> None:
        try:
            self._engine.quit()  # pede para sair
        except (chess.engine.EngineError, TimeoutError, CancelledError):
            pass  # já morreu ou não responde
        finally:
            self._engine.close()  # garante que o processo acabou
