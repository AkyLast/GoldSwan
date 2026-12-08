"""Conversa com o Stockfish (protocolo UCI, via python-chess).

Os testes podem trocar o motor por qualquer objeto com `name`, `new_game()`,
`evaluate(board)` e `close()`.
"""

import shutil
from dataclasses import dataclass
from typing import Protocol

import chess
import chess.engine

from app.services.classificador import Evaluation

FALLBACK_PATH = "/usr/games/stockfish"  # onde o apt instala, fora do PATH de alguns usuários
HASH_MB = 64
# Trava de segurança por posição: na profundidade 12 a 15 nunca é atingida,
# mas faz um motor travado virar erro em vez de esperar para sempre.
POSITION_TIME_LIMIT = 30


class EngineNotFound(Exception):
    pass


class EngineCrashed(Exception):
    pass


@dataclass(frozen=True)
class PositionResult:
    evaluation: Evaluation
    best_move: chess.Move | None


class ChessEngine(Protocol):
    name: str

    def new_game(self) -> None: ...
    def evaluate(self, board: chess.Board) -> PositionResult: ...
    def close(self) -> None: ...


class StockfishEngine:
    """Um processo do Stockfish. Sempre chame close() ao terminar."""

    def __init__(self, path: str | None, depth: int):
        path = path or shutil.which("stockfish") or FALLBACK_PATH
        try:
            # setpgrp: o Ctrl+C no terminal não mata o motor antes de o app parar a análise.
            self._engine = chess.engine.SimpleEngine.popen_uci(path, setpgrp=True)
        except (OSError, chess.engine.EngineError, TimeoutError) as error:
            raise EngineNotFound(f"{path}: {error}") from error
        try:
            self._engine.configure({"Threads": 1, "Hash": HASH_MB})
        except (chess.engine.EngineError, TimeoutError) as error:
            self.close()
            raise EngineNotFound(f"{path}: {error}") from error
        self.name = self._engine.id.get("name", "motor sem nome")
        self._limit = chess.engine.Limit(depth=depth, time=POSITION_TIME_LIMIT)
        self._game = object()

    def new_game(self) -> None:
        # Um objeto novo faz o python-chess mandar "ucinewgame" na próxima busca.
        self._game = object()

    def evaluate(self, board: chess.Board) -> PositionResult:
        # O board leva o histórico de lances, então o motor enxerga repetições.
        try:
            info = self._engine.analyse(board, self._limit, game=self._game)
            score = info["score"].white()
        except (chess.engine.EngineError, TimeoutError, KeyError) as error:
            raise EngineCrashed(str(error) or type(error).__name__) from error

        if score.is_mate():
            evaluation = Evaluation(mate=score.mate())
        else:
            evaluation = Evaluation(cp=score.score())
        moves = info.get("pv")
        return PositionResult(evaluation, moves[0] if moves else None)

    def close(self) -> None:
        try:
            self._engine.quit()  # pede para sair
        except (chess.engine.EngineError, TimeoutError):
            pass  # já morreu ou não responde
        finally:
            self._engine.close()  # garante que o processo acabou
