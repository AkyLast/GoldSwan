"""Análise de UMA partida: do PGN às linhas da tabela moves. Não acessa o banco."""

import io
from collections.abc import Callable

import chess
import chess.pgn

from app.db.models import Move
from app.services.classificador import Evaluation, game_phase, win_chance_loss
from app.services.stockfish import ChessEngine, PositionResult


class InvalidGame(Exception):
    pass


class AnalysisStopped(Exception):
    pass


def read_pgn(pgn: str) -> tuple[chess.Board, list[chess.Move], bool]:
    """Posição inicial, lances e se o PGN foi lido sem problema.

    Com um lance ilegal, vêm os lances até ali.
    """
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
        if game is None:
            return chess.Board(), [], False
        return game.board(), list(game.mainline_moves()), not game.errors
    except ValueError:  # FEN ou variante inválida no cabeçalho
        return chess.Board(), [], False


def evaluate_position(board: chess.Board, engine: ChessEngine) -> PositionResult:
    """Posições em que o jogo acabou no tabuleiro não vão para o motor."""
    outcome = board.outcome()  # mate, afogamento, material insuficiente, 75 lances, 5 repetições
    if outcome is None:
        return engine.evaluate(board)
    if outcome.termination == chess.Termination.CHECKMATE:
        return PositionResult(Evaluation(mate=0), None)
    return PositionResult(Evaluation(cp=0), None)


def analyze_game(
    game_id: int, pgn: str, engine: ChessEngine, should_stop: Callable[[], bool]
) -> list[Move]:
    """Avalia cada posição uma vez: o "depois" de um lance é o "antes" do seguinte."""
    board, moves, readable = read_pgn(pgn)
    if not readable:
        raise InvalidGame("PGN ilegível ou com lance ilegal")
    if not moves:
        return []

    engine.new_game()

    def evaluate() -> PositionResult:
        if should_stop():  # conferido entre uma posição e outra
            raise AnalysisStopped
        return evaluate_position(board, engine)

    rows = []
    before = evaluate()
    for ply, move in enumerate(moves, start=1):
        # Tudo que depende da posição antes do lance é lido antes do push.
        mover = "white" if board.turn == chess.WHITE else "black"
        row = Move(
            game_id=game_id,
            ply=ply,
            move_number=board.fullmove_number,
            color=mover,
            san=board.san(move),
            uci=move.uci(),
            fen_before=board.fen(),
            phase=game_phase(board),
            best_uci=before.best_move.uci() if before.best_move else None,
            best_san=board.san(before.best_move) if before.best_move else None,
        )
        board.push(move)
        after = evaluate()

        row.eval_before_cp, row.eval_before_mate = before.evaluation.cp, before.evaluation.mate
        row.eval_after_cp, row.eval_after_mate = after.evaluation.cp, after.evaluation.mate
        row.win_chance_loss = win_chance_loss(
            before.evaluation, after.evaluation, mover, played_best=move == before.best_move
        )
        rows.append(row)
        before = after
    return rows
