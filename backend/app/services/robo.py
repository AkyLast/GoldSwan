import math
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import chess

from app.services.classificador import win_chance
from app.services.motor_interativo import KILL_GRACE, _kill_quietly
from app.services.stockfish import EngineCrashed, SearchLine, StopFlag
from app.services.temas import mates_in_one

MIN_LEVEL = 400
MAX_LEVEL = 3190
ENGINE_ELO_FROM = 1320
MAX_HALFMOVE = 99
MAX_FULLMOVE = 9999
MAX_DEPTH = 18
SEARCH_SECONDS = 1.5
LIMITED_SECONDS = 0.5
CAREFUL_LEVEL = 1000
CARELESS_MATE_DROP = 0.9
IDLE_SECONDS = 300.0

LEVELS = (
    (400, 1, 8, 30.0, 0.50),
    (800, 3, 6, 14.0, 0.30),
    (1100, 5, 5, 8.0, 0.15),
    (1319, 6, 4, 5.0, 0.05),
)


class IllegalGame(Exception):
    pass


class NotBotTurn(Exception):
    pass


class GameOver(Exception):
    pass


@dataclass(frozen=True)
class Strength:
    depth: int
    lines: int
    temperature: float
    miss: float


def strength_of(level: int) -> Strength:
    for (low, *below), (high, *above) in zip(LEVELS, LEVELS[1:], strict=False):
        if level <= high:
            share = (level - low) / (high - low)
            depth, lines, temperature, miss = (a + (b - a) * share for a, b in zip(below, above, strict=True))
            return Strength(round(depth), round(lines), temperature, miss)
    _, *last = LEVELS[-1]
    return Strength(*last)


def check_counters(fen: str) -> None:
    fields = fen.split()
    if len(fields) < 5:
        return
    try:
        halfmove, fullmove = int(fields[4]), (int(fields[5]) if len(fields) > 5 else 1)
    except ValueError:
        raise IllegalGame from None
    if not 0 <= halfmove <= MAX_HALFMOVE or not 1 <= fullmove <= MAX_FULLMOVE:
        raise IllegalGame


def replay_game(start: chess.Board, moves: list[str], color: str) -> chess.Board:
    board = start
    for text in moves:
        try:
            move = chess.Move.from_uci(text)
        except ValueError:
            raise IllegalGame from None
        if not move or move not in board.legal_moves:
            raise IllegalGame
        board.push(move)
    if board.outcome() is not None or board.is_repetition(3) or board.is_fifty_moves():
        raise GameOver
    if ("white" if board.turn else "black") != color:
        raise NotBotTurn
    return board


def allows_mate(board: chess.Board, move: chess.Move) -> bool:
    after = board.copy(stack=False)
    after.push(move)
    return mates_in_one(after)


def humanized(board: chess.Board, lines: list[SearchLine], level: int, strength: Strength, dice: random.Random):
    candidates = lines
    if dice.random() < strength.miss:
        quiet = [
            line for line in candidates
            if not board.is_capture(line.pv[0]) and not board.is_attacked_by(not board.turn, line.pv[0].from_square)
        ]
        candidates = quiet or candidates
    if level >= CAREFUL_LEVEL or dice.random() < CARELESS_MATE_DROP:
        candidates = [line for line in candidates if not allows_mate(board, line.pv[0])] or candidates
    mover = "white" if board.turn else "black"
    best = win_chance(lines[0].evaluation, mover)
    weights = [
        math.exp(-max(0.0, best - win_chance(line.evaluation, mover)) / strength.temperature) for line in candidates
    ]
    return dice.choices(candidates, weights)[0].pv[0]


def searched(engine, board: chess.Board, depth: int, count: int) -> list[SearchLine]:
    lines = engine.search(board, depth, count, SEARCH_SECONDS, StopFlag())
    if not lines:
        raise EngineCrashed("o motor não devolveu lance")
    return lines


def choose_move(engine, board: chess.Board, level: int | str, seed: int | None) -> chess.Move:
    if level == "max":
        return searched(engine, board, MAX_DEPTH, 1)[0].pv[0]
    if level >= ENGINE_ELO_FROM:
        return engine.play_limited(board, level, LIMITED_SECONDS)
    strength = strength_of(level)
    lines = searched(engine, board, strength.depth, strength.lines)
    dice = random.Random(None if seed is None else f"{seed}:{board.ply()}")  # noqa: S311
    return humanized(board, lines, level, strength, dice)


class BotService:
    def __init__(
        self, engine_factory: Callable[[], object], idle_seconds: float = IDLE_SECONDS, kill_grace: float | None = None
    ):
        self._engine_factory = engine_factory
        self._kill_grace = KILL_GRACE if kill_grace is None else kill_grace
        self._idle_seconds = idle_seconds
        self._lock = threading.Lock()
        self._engine = None
        self._timer: threading.Timer | None = None

    def move(self, board: chess.Board, level: int | str, seed: int | None) -> tuple[chess.Move, int]:
        with self._lock:
            started = time.monotonic()
            try:
                move = self._choose(board, level, seed)
            except EngineCrashed:
                self._close()
                move = self._choose(board, level, seed)
            finally:
                self._schedule_close()
            return move, round((time.monotonic() - started) * 1000)

    def shutdown(self) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._close()

    def _choose(self, board: chess.Board, level: int | str, seed: int | None) -> chess.Move:
        if self._engine is None:
            self._engine = self._engine_factory()
        engine = self._engine
        limit = LIMITED_SECONDS if level != "max" and level >= ENGINE_ELO_FROM else SEARCH_SECONDS
        watchdog = threading.Timer(limit + self._kill_grace, _kill_quietly, args=(engine,))
        watchdog.daemon = True
        watchdog.start()
        try:
            return choose_move(engine, board, level, seed)
        finally:
            watchdog.cancel()

    def _schedule_close(self) -> None:
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(self._idle_seconds, self._close_idle)
        self._timer.daemon = True
        self._timer.start()

    def _close_idle(self) -> None:
        with self._lock:
            self._close()

    def _close(self) -> None:
        engine, self._engine = self._engine, None
        if engine is not None:
            try:
                engine.close()
            except (EngineCrashed, OSError):
                pass
