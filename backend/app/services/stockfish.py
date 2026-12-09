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


@dataclass(frozen=True)
class LineResult:
    """Uma das melhores linhas de uma posição (MultiPV): avaliação das brancas e a variação."""

    evaluation: Evaluation
    pv: list[chess.Move]  # o primeiro lance é o da linha; nunca vazia


class ChessEngine(Protocol):
    name: str

    def new_game(self) -> None: ...
    def evaluate(self, board: chess.Board) -> PositionResult: ...
    def close(self) -> None: ...


class LineEngine(Protocol):
    """O que a geração de puzzles pede ao motor (o StockfishEngine cumpre os dois protocolos)."""

    name: str

    def new_game(self) -> None: ...
    def evaluate_lines(self, board: chess.Board, count: int) -> list[LineResult]: ...
    def evaluate_moves(self, board: chess.Board, moves: list[chess.Move], depth: int) -> LineResult | None: ...
    def close(self) -> None: ...


def to_evaluation(score: chess.engine.PovScore) -> Evaluation:
    white = score.white()
    if white.is_mate():
        return Evaluation(mate=white.mate())
    return Evaluation(cp=white.score())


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

    def evaluate_lines(self, board: chess.Board, count: int) -> list[LineResult]:
        """As `count` melhores linhas (MultiPV), da melhor para a pior.

        Vêm menos que `count` quando a posição tem poucos lances legais.
        """
        try:
            infos = self._engine.analyse(board, self._limit, multipv=count, game=self._game)
            return [
                LineResult(to_evaluation(info["score"]), list(info["pv"]))
                for info in infos
                if info.get("pv")
            ]
        except (chess.engine.EngineError, TimeoutError, KeyError) as error:
            raise EngineCrashed(str(error) or type(error).__name__) from error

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
        except (chess.engine.EngineError, TimeoutError, KeyError) as error:
            raise EngineCrashed(str(error) or type(error).__name__) from error

    def close(self) -> None:
        try:
            self._engine.quit()  # pede para sair
        except (chess.engine.EngineError, TimeoutError):
            pass  # já morreu ou não responde
        finally:
            self._engine.close()  # garante que o processo acabou
