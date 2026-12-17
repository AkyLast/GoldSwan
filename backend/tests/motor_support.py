"""Apoio dos testes da etapa 8: motor interativo falso, cache e serviço montados sem rede e sem Stockfish."""

import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import chess
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.db.database import create_db_engine
from app.db.migrate import upgrade_to_head
from app.services.avaliacoes import EvalCache
from app.services.classificador import Evaluation
from app.services.motor_interativo import EngineService
from app.services.stockfish import EngineCrashed, EngineNotFound, SearchLine, StopFlag

START_EPD = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -"
E4_FEN = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
E4_EPD = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq -"
MIDDLE_FEN = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"
STALEMATE_FEN = "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"
MATE_FEN = "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"
FIXED_NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


class FakeSearchEngine:
    """Um "processo Stockfish" falso. Quem comanda é a `FakeEngines` que o criou."""

    def __init__(self, owner: "FakeEngines"):
        self.owner = owner
        self.name = owner.name
        self.closed = False
        self.killed = False

    def search(self, board, depth, multipv, time_limit, stop: StopFlag, root_moves=None, publish=None):
        owner = self.owner
        with owner.lock:
            owner.calls.append({"epd": board.epd(), "depth": depth, "multipv": multipv, "root_moves": root_moves, "time_limit": time_limit})
            number = len(owner.calls)
            owner.running += 1
            owner.max_running = max(owner.max_running, owner.running)
        try:
            owner.started.set()
            if owner.crash_first and number <= owner.crash_first:
                raise EngineCrashed("o processo morreu")
            if owner.crash_always:
                raise EngineCrashed("o processo morreu")
            deadline = time.monotonic() + 10
            if owner.deaf:  # ignora o stop e fica mudo até ser morto
                while not self.killed and time.monotonic() < deadline:
                    time.sleep(0.005)
                raise EngineCrashed("matado pela vigia")
            # trava até a liberação (ou até o `stop`/`kill`), para os testes controlarem quem está no motor
            while owner.hold.is_set() and not stop.is_set() and not self.killed and time.monotonic() < deadline:
                time.sleep(0.005)
            if self.killed:
                raise EngineCrashed("matado pela vigia")
            if owner.delay:
                time.sleep(owner.delay)
            if stop.is_set():
                return None
            if owner.script is not None:  # valores combinados pelo teste (etapa 10: a árvore compara avaliações)
                return owner.script(board, depth, multipv)
            moves = list(root_moves) if root_moves else list(board.legal_moves)
            lines = []
            for index, move in enumerate(moves[: 1 if root_moves else multipv]):
                follow = chess.Board(board.fen())
                follow.push(move)
                pv = [move] + ([next(iter(follow.legal_moves))] if any(follow.legal_moves) else [])
                evaluation = Evaluation(mate=3) if owner.mate_first and index == 0 else Evaluation(cp=30 - 10 * index)
                lines.append(SearchLine(evaluation, pv, owner.reached or depth))
            return lines
        finally:
            with owner.lock:
                owner.running -= 1

    def kill(self) -> None:
        self.killed = True

    def close(self) -> None:
        self.closed = True


class FakeEngines:
    """A fábrica: `FakeEngines()` é o `engine_factory`. Guarda tudo o que os motores falsos fizeram."""

    def __init__(self, name: str = "FakeSF 1.0"):
        self.name = name
        self.lock = threading.Lock()
        self.engines: list[FakeSearchEngine] = []
        self.calls: list[dict] = []
        self.running = 0
        self.max_running = 0
        self.hold = threading.Event()  # ligado: a busca espera (soltar com release())
        self.started = threading.Event()
        self.delay = 0.0
        self.crash_first = 0  # as N primeiras buscas derrubam o motor
        self.crash_always = False
        self.missing = False  # a fábrica levanta EngineNotFound
        self.reached: int | None = None  # profundidade que as linhas dizem ter alcançado
        self.deaf = False
        self.mate_first = False  # a 1ª linha é "mate em 3 das brancas"
        self.script: Callable | None = None  # (board, depth, multipv) -> list[SearchLine]; vence o padrão acima

    def __call__(self) -> FakeSearchEngine:
        if self.missing:
            raise EngineNotFound("stockfish: não existe")
        engine = FakeSearchEngine(self)
        with self.lock:
            self.engines.append(engine)
        return engine

    def block(self) -> None:
        self.hold.set()

    def release(self) -> None:
        self.hold.clear()

    @property
    def alive(self) -> int:
        return sum(1 for engine in self.engines if not engine.closed)

    def epds(self) -> list[str]:
        return [call["epd"] for call in self.calls]

    def wait_calls(self, count: int, timeout: float = 5.0) -> None:
        wait_until(lambda: len(self.calls) >= count, timeout, f"esperava {count} buscas, houve {len(self.calls)}")


class FakeClock:
    """Relógio monotônico controlado (expiração de trabalhos e memória de falhas)."""

    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def wait_until(condition: Callable[[], bool], timeout: float = 5.0, message: str = "a condição não veio") -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError(message)


def make_session_factory(tmp_path: Path, name: str = "motor.db") -> sessionmaker:
    engine = create_db_engine(f"sqlite:///{tmp_path / name}")
    upgrade_to_head(engine)
    return sessionmaker(engine)


def make_service(
    tmp_path: Path, engines: FakeEngines | None = None, *, max_rows: int = 1000, probe: bool = True, **options
):
    """(serviço, motores falsos, cache). Cada teste desliga o serviço no fim (`service.shutdown()`).

    `probe=True` já descobre a versão do motor (o app abre e fecha um processo para isso) e esquece esse
    processo, para `engines.engines` só listar os que fazem buscas. `probe=False`: servidor "recém-subido".
    """
    engines = engines or FakeEngines()
    cache = EvalCache(make_session_factory(tmp_path), max_rows, lambda: FIXED_NOW)
    options.setdefault("utc_clock", lambda: FIXED_NOW)
    service = EngineService(engines, cache, **options)
    if probe and not engines.missing:
        service.status()
        engines.engines.clear()
    return service, engines, cache


def make_settings(tmp_path: Path, **overrides) -> Settings:
    return Settings(username=None, database_url=f"sqlite:///{tmp_path / 'app.db'}", **overrides)


def child_pids(name: str = "stockfish") -> list[int]:
    """PIDs dos processos filhos deste processo cujo executável se chama `name` (só Linux, via /proc)."""
    me, found = os.getpid(), []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            stat = Path(f"/proc/{entry}/stat").read_text()
        except OSError:
            continue
        comm = stat[stat.index("(") + 1: stat.rindex(")")]
        fields = stat[stat.rindex(")") + 2:].split()
        if int(fields[1]) == me and comm == name and fields[0] != "Z":  # fields[0]: estado; Z = zumbi
            found.append(int(entry))
    return found


def nice_of(pid: int) -> int:
    """`nice` da thread principal de um processo (campo 19 de /proc/PID/stat)."""
    stat = Path(f"/proc/{pid}/stat").read_text()
    return int(stat[stat.rindex(")") + 2:].split()[16])


def nices_of(pid: int) -> set[int]:
    """`nice` de TODAS as threads do processo (/proc/PID/task/*/stat). A prioridade é por thread no Linux:
    olhar só o pid mostrava 10 enquanto a thread que calcula estava em 0."""
    found = set()
    for task in Path(f"/proc/{pid}/task").iterdir():
        try:
            stat = (task / "stat").read_text()
        except OSError:  # a thread acabou de terminar
            continue
        found.add(int(stat[stat.rindex(")") + 2:].split()[16]))
    return found
