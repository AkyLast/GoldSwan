import threading
import time
from pathlib import Path

import chess
import chess.engine

from app.services.analise_profunda import DeepAnalysisService
from app.services.avaliacoes import EvalCache, NewLine
from app.services.classificador import Evaluation
from app.services.stockfish import EngineCrashed, EngineNotFound, IterationBuilder, StopFlag
from tests.motor_support import FIXED_NOW, FakeClock, make_session_factory, wait_until

MATE_IN_ONE_FEN = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
ONE_MOVE_FEN = "7k/6Q1/8/8/8/8/8/K7 b - - 0 1"


def variation(board: chess.Board, move: chess.Move, length: int) -> list[chess.Move]:
    follow = board.copy(stack=False)
    follow.push(move)
    moves = [move]
    while len(moves) < length and any(follow.legal_moves):
        moves.append(next(iter(follow.legal_moves)))
        follow.push(moves[-1])
    return moves


def score_of(board: chess.Board, rank: int, mate_first: bool) -> chess.engine.PovScore:
    sign = 1 if board.turn else -1
    if mate_first and rank == 1:
        return chess.engine.PovScore(chess.engine.Mate(sign), chess.WHITE)
    return chess.engine.PovScore(chess.engine.Cp(sign * (30 - 10 * (rank - 1))), chess.WHITE)


def stockfish_infos(board: chess.Board, depth: int, count: int, pv_length: int = 4, mate_first: bool = False):
    moves = list(board.legal_moves)[:count]

    def info(rank: int, level: int, **extra):
        return {
            "depth": level, "multipv": rank, "score": score_of(board, rank, mate_first),
            "pv": variation(board, moves[rank - 1], pv_length), **extra,
        }

    for searching in range(1, len(moves) + 1):
        yield info(searching, depth, lowerbound=True)
        for rank in range(1, len(moves) + 1):
            level = depth if rank <= searching else depth - 1
            if level >= 1:
                yield info(rank, level)


class FakeDeepEngine:
    def __init__(self, owner: "FakeDeepEngines"):
        self.owner = owner
        self.name = owner.name
        self.closed = False
        self.killed = False

    def deep_search(self, board, depth, multipv, time_limit, stop: StopFlag, publish):
        owner = self.owner
        with owner.lock:
            owner.calls.append({"epd": board.epd(), "depth": depth, "multipv": multipv, "time_limit": time_limit})
            number = len(owner.calls)
            owner.running += 1
        try:
            if owner.explode:
                raise ValueError(f"illegal uci: 'e2e5' in {board.fen()}")
            count = min(multipv, board.legal_moves.count())
            builder = IterationBuilder(count)
            last = depth if owner.stop_at is None else owner.stop_at
            first = owner.first_depth if number == 1 or owner.retry_first_depth is None else owner.retry_first_depth
            for level in range(first, last + 1):
                self._wait_at(level, stop)
                if owner.deaf:
                    self._stay_mute()
                if stop.is_set():
                    return
                if number <= owner.crashes and level > owner.crash_after:
                    raise EngineCrashed("o processo morreu")
                for info in stockfish_infos(board, level, count, owner.pv_length, owner.mate_first):
                    lines = builder.add(info)
                    if lines:
                        publish(lines)
                        if owner.after_publish:
                            owner.after_publish(lines[0].depth)
        finally:
            with owner.lock:
                owner.running -= 1

    def _wait_at(self, level: int, stop: StopFlag) -> None:
        owner = self.owner
        deadline = time.monotonic() + 10
        while owner.hold.is_set() and level > owner.hold_after and not stop.is_set() and time.monotonic() < deadline:
            time.sleep(0.005)

    def _stay_mute(self) -> None:
        deadline = time.monotonic() + 10
        while not self.killed and time.monotonic() < deadline:
            time.sleep(0.005)
        raise EngineCrashed("matado pela vigia")

    def kill(self) -> None:
        self.killed = True

    def close(self) -> None:
        self.closed = True


class FakeDeepEngines:
    def __init__(self, name: str = "FakeSF 1.0"):
        self.name = name
        self.lock = threading.Lock()
        self.engines: list[FakeDeepEngine] = []
        self.calls: list[dict] = []
        self.running = 0
        self.hold = threading.Event()
        self.hold_after = 0
        self.first_depth = 18
        self.retry_first_depth: int | None = None
        self.after_publish = None
        self.stop_at: int | None = None
        self.crashes = 0
        self.crash_after = 0
        self.deaf = False
        self.explode = False
        self.missing = False
        self.mate_first = False
        self.pv_length = 4

    def __call__(self) -> FakeDeepEngine:
        if self.missing:
            raise EngineNotFound("stockfish: não existe")
        engine = FakeDeepEngine(self)
        with self.lock:
            self.engines.append(engine)
        return engine

    def block(self, after: int = 0) -> None:
        self.hold_after = after
        self.hold.set()

    def release(self) -> None:
        self.hold.clear()

    @property
    def alive(self) -> int:
        return sum(1 for engine in self.engines if not engine.closed)

    def epds(self) -> list[str]:
        return [call["epd"] for call in self.calls]

    def wait_calls(self, count: int) -> None:
        wait_until(lambda: len(self.calls) >= count, 5, f"esperava {count} buscas, houve {len(self.calls)}")


def make_deep(tmp_path: Path, engines: FakeDeepEngines | None = None, *, max_rows: int = 1000, **options):
    engines = engines or FakeDeepEngines()
    cache = EvalCache(make_session_factory(tmp_path), max_rows, lambda: FIXED_NOW)
    options.setdefault("clock", FakeClock())
    options.setdefault("reap_seconds", 0.01)
    service = DeepAnalysisService(engines, cache, lambda: engines.name, **options)
    return service, engines, cache


def finish(service: DeepAnalysisService, job_id: str):
    wait_until(lambda: service.get(job_id).status not in ("queued", "running"), 5, "a análise não terminou")
    return service.get(job_id)


def stored_lines(board: chess.Board, count: int, pv_length: int = 4) -> list[NewLine]:
    return [
        NewLine(Evaluation(cp=30 - 10 * index), variation(board, move, pv_length))
        for index, move in enumerate(list(board.legal_moves)[:count])
    ]
