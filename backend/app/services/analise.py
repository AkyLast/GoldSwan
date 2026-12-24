"""Análise de UMA partida: do PGN às linhas da tabela moves. Não acessa o banco.

Dois modos: "fast" (uma busca por posição, a análise da etapa 2) e "full" (acrescenta, onde o jogador
jogou o melhor lance, uma busca restrita aos outros lances, e a conferência de sacrifício).
`complete_game` faz só o que o modo completo acrescenta, sobre uma partida já analisada.
"""

import io
from collections.abc import Callable
from dataclasses import dataclass, replace

import chess
import chess.pgn

from app.db.models import Move
from app.services.classes import ClassRules, MoveFacts, has_unique_forced_mate, is_sacrifice_candidate
from app.services.classificador import Evaluation, game_phase, win_chance, win_chance_loss
from app.services.sacrificio import moved_piece_sacrifice
from app.services.stockfish import ChessEngine, LineResult, PositionResult

MODES = ("full", "fast")
CURRENT_ANALYSIS_VERSION = 3
SACRIFICE_LINES = 4


class InvalidGame(Exception):
    pass


class AnalysisStopped(Exception):
    pass


@dataclass(frozen=True)
class GameWork:
    state: str
    completing: bool
    position: int | None
    plies_done: int | None
    plies_total: int | None
    elapsed: float | None


def read_pgn(pgn: str) -> tuple[chess.Board, list[chess.Move], bool]:
    """Posição inicial, lances e se o PGN foi lido sem problema.

    Com um lance ilegal, vêm os lances até ali.
    """
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
        if game is None:
            return chess.Board(), [], False
        board = game.board()
        if board.epd() == chess.STARTING_BOARD_FEN + " w KQkq -":
            board.halfmove_clock, board.fullmove_number = 0, 1
        return board, list(game.mainline_moves()), not game.errors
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


@dataclass(frozen=True)
class MoveExtras:
    """O que o modo completo acrescenta a um lance. `second` só existe quando o jogador jogou o melhor lance."""

    second: Evaluation | None
    sacrifice_value: int
    sacrifice_loss: float | None = None
    sacrifice_depth: int | None = None


@dataclass(frozen=True)
class KnownMove:
    """Um lance já analisado: o que `complete_game` precisa para completá-lo."""

    ply: int
    uci: str
    best_uci: str | None
    eval_before: Evaluation | None = None
    eval_after: Evaluation | None = None
    eval_second: Evaluation | None = None
    sacrifice_loss: float | None = None
    sacrifice_depth: int | None = None


def second_best(board: chess.Board, best: chess.Move | None, move: chess.Move, engine: ChessEngine, depth: int) -> Evaluation | None:
    """Avaliação do melhor lance DIFERENTE do melhor, só quando o jogador jogou o melhor.

    É uma busca com o esforço inteiro restrita aos outros lances (mais barata e tão fiel quanto MultiPV 2).
    """
    if best is None or move != best:
        return None
    others = [legal for legal in board.legal_moves if legal != best]
    if not others:
        return None
    result = engine.evaluate_moves(board, others, depth)
    return result.evaluation if result else None


def measured_loss(lines: list[LineResult], move: chess.Move, mover: str) -> tuple[float | None, int | None]:
    depths = [line.depth for line in lines if line.depth is not None]
    depth = min(depths) if depths else None
    for line in lines:
        if line.pv[0] == move:
            return win_chance_loss(lines[0].evaluation, line.evaluation, mover, played_best=line is lines[0]), depth
    return None, depth


def is_measurable(
    board: chess.Board, move: chess.Move, value: int, before: Evaluation, after: Evaluation, rules: ClassRules,
    second: Evaluation | None = None,
) -> bool:
    mover = "white" if board.turn == chess.WHITE else "black"
    facts = MoveFacts(
        loss=0.0,
        chance_before=win_chance(before, mover),
        chance_after=win_chance(after, mover),
        played_best=False,
        sacrifice_value=value,
        legal_moves=board.legal_moves.count(),
        king_move=board.piece_type_at(move.from_square) == chess.KING,
        forced_mate=has_unique_forced_mate(before, second, mover),
    )
    return is_sacrifice_candidate(facts, rules)


def search_sacrifice(
    board: chess.Board, move: chess.Move, engine: ChessEngine, rules: ClassRules
) -> tuple[float | None, int | None]:
    mover = "white" if board.turn == chess.WHITE else "black"
    engine.new_game()
    lines = engine.evaluate_lines_at(board, SACRIFICE_LINES, rules.sacrifice_depth)
    return measured_loss(lines, move, mover) if lines else (None, None)


def measure_sacrifice(
    board: chess.Board, move: chess.Move, value: int, before: Evaluation, after: Evaluation,
    engine: ChessEngine, rules: ClassRules, second: Evaluation | None = None,
) -> tuple[float | None, int | None]:
    if not is_measurable(board, move, value, before, after, rules, second):
        return None, None
    return search_sacrifice(board, move, engine, rules)


def extras_for(
    board: chess.Board, move: chess.Move, best: chess.Move | None, engine: ChessEngine, depth: int
) -> MoveExtras:
    return MoveExtras(second_best(board, best, move, engine, depth), moved_piece_sacrifice(board, move))


def apply_extras(row: Move, extras: MoveExtras) -> None:
    row.eval_second_cp = extras.second.cp if extras.second else None
    row.eval_second_mate = extras.second.mate if extras.second else None
    row.sacrifice_value = extras.sacrifice_value
    row.sacrifice_loss = extras.sacrifice_loss
    row.sacrifice_depth = extras.sacrifice_depth


def same_as_saved(moves: list[chess.Move], known: list[KnownMove]) -> bool:
    return len(moves) == len(known) and all(move.uci() == saved.uci for move, saved in zip(moves, known, strict=True))


def complete_game(
    pgn: str, known: list[KnownMove], engine: ChessEngine, depth: int, should_stop: Callable[[], bool],
    on_progress: Callable[[int, int], None] | None = None, rules: ClassRules = ClassRules(),
) -> dict[int, MoveExtras]:
    """O que falta de uma partida já analisada: por lance, a 2ª linha e o sacrifício. Não refaz a análise."""
    board, moves, readable = read_pgn(pgn)
    if not readable or not same_as_saved(moves, known):
        raise InvalidGame("PGN ilegível ou diferente dos lances gravados")
    engine.new_game()
    result = {}
    if on_progress:
        on_progress(0, len(moves))
    for done, (move, saved) in enumerate(zip(moves, known, strict=True), start=1):
        if should_stop():
            raise AnalysisStopped
        best = chess.Move.from_uci(saved.best_uci) if saved.best_uci else None
        extras = extras_for(board, move, best, engine, depth)
        if extras.sacrifice_value and saved.eval_before and saved.eval_after:
            loss, reached = measure_sacrifice(
                board, move, extras.sacrifice_value, saved.eval_before, saved.eval_after, engine, rules, extras.second
            )
            extras = replace(extras, sacrifice_loss=loss, sacrifice_depth=reached)
        result[saved.ply] = extras
        board.push(move)
        if on_progress:
            on_progress(done, len(moves))
    return result


def recheck_sacrifices(
    pgn: str, known: list[KnownMove], engine_for: Callable[[], ChessEngine], should_stop: Callable[[], bool],
    on_progress: Callable[[int, int], None] | None = None, rules: ClassRules = ClassRules(),
) -> dict[int, MoveExtras]:
    board, moves, readable = read_pgn(pgn)
    if not readable or not same_as_saved(moves, known):
        raise InvalidGame("PGN ilegível ou diferente dos lances gravados")
    result = {}
    if on_progress:
        on_progress(0, len(moves))
    for done, (move, saved) in enumerate(zip(moves, known, strict=True), start=1):
        if should_stop():
            raise AnalysisStopped
        extras = MoveExtras(None, moved_piece_sacrifice(board, move))
        if saved.sacrifice_depth is not None and saved.sacrifice_depth >= rules.sacrifice_depth:
            extras = replace(extras, sacrifice_loss=saved.sacrifice_loss, sacrifice_depth=saved.sacrifice_depth)
        elif (
            extras.sacrifice_value and saved.eval_before and saved.eval_after
            and is_measurable(
                board, move, extras.sacrifice_value, saved.eval_before, saved.eval_after, rules, saved.eval_second
            )
        ):
            loss, reached = search_sacrifice(board, move, engine_for(), rules)
            extras = replace(extras, sacrifice_loss=loss, sacrifice_depth=reached)
        result[saved.ply] = extras
        board.push(move)
        if on_progress:
            on_progress(done, len(moves))
    return result


def analyze_game(
    game_id: int, pgn: str, engine: ChessEngine, should_stop: Callable[[], bool],
    mode: str = "fast", depth: int = 12, on_progress: Callable[[int, int], None] | None = None,
    rules: ClassRules = ClassRules(), known: list[KnownMove] | None = None,
) -> list[Move]:
    """Avalia cada posição uma vez: o "depois" de um lance é o "antes" do seguinte."""
    board, moves, readable = read_pgn(pgn)
    if not readable:
        raise InvalidGame("PGN ilegível ou com lance ilegal")
    if known is not None and not same_as_saved(moves, known):
        raise InvalidGame("PGN diferente dos lances gravados")
    if not moves:
        return []

    engine.new_game()

    def evaluate() -> PositionResult:
        if should_stop():  # conferido entre uma posição e outra
            raise AnalysisStopped
        return evaluate_position(board, engine)

    rows = []
    if on_progress:
        on_progress(0, len(moves))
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
        extras = extras_for(board, move, before.best_move, engine, depth) if mode == "full" else None
        board_before = board.copy() if extras is not None and extras.sacrifice_value else None
        board.push(move)
        after = evaluate()
        if extras is not None:
            if board_before is not None:
                loss, reached = measure_sacrifice(
                    board_before, move, extras.sacrifice_value, before.evaluation, after.evaluation, engine, rules,
                    extras.second,
                )
                extras = replace(extras, sacrifice_loss=loss, sacrifice_depth=reached)
            apply_extras(row, extras)

        row.eval_before_cp, row.eval_before_mate = before.evaluation.cp, before.evaluation.mate
        row.eval_after_cp, row.eval_after_mate = after.evaluation.cp, after.evaluation.mate
        row.win_chance_loss = win_chance_loss(
            before.evaluation, after.evaluation, mover, played_best=move == before.best_move
        )
        rows.append(row)
        before = after
        if on_progress:
            on_progress(ply, len(moves))
    return rows
