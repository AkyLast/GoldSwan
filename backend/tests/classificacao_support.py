"""Motor falso para a análise no modo completo: as duas buscas extras (2ª linha e conferência de sacrifício)."""

import chess

from app.services.classificador import Evaluation
from app.services.stockfish import LineResult


class FullModeMixin:
    """Acrescente a um motor falso de análise (que já tem `evaluate`). `calls` registra as buscas extras."""

    second_cp = -20

    def evaluate_lines(self, board: chess.Board, count: int) -> list[LineResult]:
        self.__dict__.setdefault("extra_calls", []).append(("lines", board.fen()))
        return [LineResult(Evaluation(cp=20), [next(iter(board.legal_moves))])]

    def evaluate_lines_at(self, board: chess.Board, count: int, depth: int) -> list[LineResult]:
        self.__dict__.setdefault("extra_calls", []).append(("lines_at", board.fen(), depth))
        return [LineResult(Evaluation(cp=20), [next(iter(board.legal_moves))], depth)]

    def evaluate_moves(self, board: chess.Board, moves: list[chess.Move], depth: int) -> LineResult:
        self.__dict__.setdefault("extra_calls", []).append(("moves", board.fen()))
        return LineResult(Evaluation(cp=self.second_cp), [moves[0]])
