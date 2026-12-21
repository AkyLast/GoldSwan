from collections.abc import Iterator, Mapping, Sequence

import chess

from app.db.models import Move
from app.schemas import (
    GameMove,
    Highlight,
    Insights,
    MoveBadge,
    MoveEffect,
    PhaseGrades,
    SideGrades,
    Standing,
    StandingItems,
    StandingValue,
)
from app.services.classes import is_obvious_capture
from app.services.classificador import PHASES, THRESHOLDS, Evaluation
from app.services.sacrificio import exchange_gain
from app.services.temas import detect_theme, is_fork

BOOK_MAX_LOSS = THRESHOLDS["mistake"]
HIGHLIGHT_MAX_LOSS = 2
MAX_HIGHLIGHTS = 8
QUEEN_SACRIFICE_VALUE = 9
SPECIAL_BADGE_CLASSES = ("brilliant", "great", "best", "excellent", "good")
AVERAGE_BAND = 5
MIN_COMPARABLE_GAMES = 10
HIGHER_IS_BETTER = {"accuracy": True, "opening": False, "middlegame": False, "endgame": False, "blunders": False}

GRADE_LIMITS = (
    (1, "best"), (2, "excellent"), (THRESHOLDS["inaccuracy"], "good"),
    (THRESHOLDS["mistake"], "inaccuracy"), (THRESHOLDS["blunder"], "mistake"),
)
PHASE_NAMES = {"opening": "a abertura", "tactics": "a tática", "strategy": "a estratégia", "endgame": "o final"}

PIECE_GIVEN = {chess.KNIGHT: "um cavalo", chess.BISHOP: "um bispo", chess.ROOK: "uma torre", chess.QUEEN: "a dama"}
PIECE_LOST = {chess.KNIGHT: "o cavalo", chess.BISHOP: "o bispo", chess.ROOK: "a torre", chess.QUEEN: "a dama"}


def mates_for(color: str, mate: int | None) -> bool:
    return mate is not None and mate != 0 and (mate > 0) == (color == "white")


def captured_piece(board: chess.Board, move: chess.Move) -> int | None:
    if not board.is_capture(move):
        return None
    return chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)


def best_reply(moves: list[GameMove], boards: list[chess.Board], index: int) -> tuple[chess.Board, chess.Move] | None:
    if index + 1 >= len(moves) or moves[index + 1].best is None:
        return None
    board = boards[index + 1]
    reply = chess.Move.from_uci(moves[index + 1].best.uci)
    return (board, reply) if reply in board.legal_moves else None


def comment_for(moves: list[GameMove], boards: list[chess.Board], index: int) -> str | None:
    item = moves[index]
    if item.best is None:
        return None
    board = boards[index]
    best = chess.Move.from_uci(item.best.uci)
    if mates_for(item.color, item.eval_before.mate):
        if item.best.san.endswith("#"):
            return f"Havia mate com {item.best.san}."
        return f"Havia mate forçado começando por {item.best.san}."
    if victim := PIECE_GIVEN.get(captured_piece(board, best)):
        return f"O melhor lance era {item.best.san}, que capturava {victim}."
    if reply := best_reply(moves, boards, index):
        after, answer = reply
        if victim := PIECE_LOST.get(captured_piece(after, answer)):
            square = chess.square_name(answer.to_square)
            return f"Esse lance permite {moves[index + 1].best.san}, que captura {victim} em {square}."
    return f"O melhor lance era {item.best.san}."


def effects_for(moves: list[GameMove], boards: list[chess.Board], index: int) -> list[MoveEffect]:
    reply = best_reply(moves, boards, index)
    if reply is None:
        return []
    board, answer = reply
    after = board.copy(stack=False)
    after.push(answer)
    kinds = []
    if board.is_capture(answer):
        kinds.append("capture")
    if after.is_checkmate():
        kinds.append("mate")
    elif is_fork(after, answer, not board.turn):
        kinds.append("fork")
    squares = chess.square_name(answer.from_square), chess.square_name(answer.to_square)
    return [MoveEffect(kind=kind, from_square=squares[0], to_square=squares[1]) for kind in kinds]


def annotate(
    moves: list[GameMove], boards: list[chess.Board], analyzed: dict[int, Move], theory_plies: int
) -> None:
    for index, item in enumerate(moves):
        row = analyzed.get(item.ply)
        item.in_book = item.ply <= theory_plies and (row is None or row.win_chance_loss < BOOK_MAX_LOSS)
        if item.classification is not None:
            item.comment = comment_for(moves, boards, index)
            item.effects = effects_for(moves, boards, index)


def is_safe_fork(after: chess.Board, move: chess.Move) -> bool:
    opponent = after.turn
    if not is_fork(after, move, opponent):
        return False
    return all(
        exchange_gain(after, move.to_square, opponent, capture.from_square) == 0
        for capture in after.legal_moves
        if capture.to_square == move.to_square
    )


def special_kind(item: GameMove, move: chess.Move, after: chess.Board) -> str | None:
    if after.is_checkmate():
        return "mate"
    if item.move_class in SPECIAL_BADGE_CLASSES and is_safe_fork(after, move):
        return "fork"
    return None


def add_badges(moves: list[GameMove], boards: list[chess.Board], found: list[Highlight]) -> None:
    listed = {highlight.ply: highlight.kind for highlight in found}
    for item, board in zip(moves, boards, strict=True):
        move = chess.Move.from_uci(item.uci)
        after = board.copy(stack=False)
        after.push(move)
        kind = listed.get(item.ply) or special_kind(item, move, after)
        base = "book" if item.in_book else item.move_class
        fallback = base
        if kind is None:
            kind, fallback = base, None
        if kind is not None:
            item.badge = MoveBadge(kind=kind, square=item.uci[2:4], fallback=fallback)


def arrives_on_seventh(board: chess.Board, move: chess.Move) -> bool:
    if board.piece_type_at(move.from_square) != chess.ROOK:
        return False
    seventh = 6 if board.turn == chess.WHITE else 1
    return chess.square_rank(move.to_square) == seventh and chess.square_rank(move.from_square) != seventh


def highlight_kind(board: chess.Board, move: chess.Move, row: Move) -> str | None:
    best = Evaluation(row.eval_before_cp, row.eval_before_mate)
    theme = detect_theme(board, move, best, threat_defense=False)
    if theme != "other":
        return theme
    if (row.sacrifice_value or 0) >= QUEEN_SACRIFICE_VALUE:
        return "queen_sacrifice"
    return "rook_seventh" if arrives_on_seventh(board, move) else None


def user_moves_with_capture(
    moves: list[GameMove], boards: list[chess.Board]
) -> Iterator[tuple[GameMove, chess.Board, int | None]]:
    previous_capture = None
    for item, board in zip(moves, boards, strict=True):
        if item.by_user:
            yield item, board, previous_capture
        move = chess.Move.from_uci(item.uci)
        previous_capture = move.to_square if board.is_capture(move) else None


def highlights(moves: list[GameMove], boards: list[chess.Board], analyzed: dict[int, Move]) -> list[Highlight]:
    found = []
    mate_reported = False
    for item, board, previous_capture in user_moves_with_capture(moves, boards):
        row = analyzed.get(item.ply)
        if row is None:
            continue
        mating = mates_for(item.color, row.eval_before_mate)
        mate_reported = mate_reported and mating
        if row.uci != row.best_uci or row.win_chance_loss >= HIGHLIGHT_MAX_LOSS:
            continue
        move = chess.Move.from_uci(item.uci)
        if is_obvious_capture(board, move, previous_capture):
            continue
        kind = highlight_kind(board, move, row)
        if kind is None or (kind == "mate" and mate_reported):
            continue
        mate_reported = mate_reported or (kind == "mate" and mating)
        found.append(Highlight(ply=item.ply, san=item.san, uci=item.uci, fen_before=item.fen_before, kind=kind))
        if len(found) == MAX_HIGHLIGHTS:
            break
    return found


def grade_of(loss: float) -> str:
    return next((name for limit, name in GRADE_LIMITS if loss < limit), "blunder")


def skill_of(item: GameMove, board: chess.Board) -> str:
    if item.phase != "middlegame":
        return item.phase
    if item.best is None:
        return "strategy"
    best = chess.Move.from_uci(item.best.uci)
    return "tactics" if board.is_capture(best) or board.gives_check(best) else "strategy"


def mean_losses(
    moves: list[GameMove], boards: list[chess.Board], analyzed: dict[int, Move], by_user: bool
) -> dict[str, float]:
    losses: dict[str, list[float]] = {skill: [] for skill in PHASE_NAMES}
    for item, board in zip(moves, boards, strict=True):
        if item.by_user == by_user and item.ply in analyzed:
            losses[skill_of(item, board)].append(analyzed[item.ply].win_chance_loss)
    return {skill: sum(values) / len(values) for skill, values in losses.items() if values}


def grades(means: dict[str, float]) -> PhaseGrades:
    return PhaseGrades(**{skill: grade_of(means[skill]) if skill in means else None for skill in PHASE_NAMES})


def decimal(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def headline(accuracy: float | None, average: float | None, means: dict[str, float]) -> str:
    if accuracy is None:
        return "Nesta partida não há lances seus para avaliar."
    if average is None:
        text = f"Sua precisão nesta partida foi {decimal(accuracy)}."
    else:
        difference = round(accuracy - average, 1)
        if abs(difference) <= AVERAGE_BAND:
            lead = "Você se manteve na sua média"
        else:
            lead = f"Você jogou {'acima' if difference > 0 else 'abaixo'} da sua média"
        text = f"{lead}: precisão {decimal(accuracy)}, média {decimal(average)}."
    worst = max(means, key=means.get, default=None)
    if worst is None or grade_of(means[worst]) == "best":
        return text
    return f"{text} O ponto mais fraco foi {PHASE_NAMES[worst]}."


def game_measures(rows: list[Move], accuracy: float | None) -> dict[str, float | None]:
    measures: dict[str, float | None] = {"accuracy": accuracy, "blunders": None}
    if rows:
        measures["blunders"] = sum(row.win_chance_loss >= THRESHOLDS["blunder"] for row in rows)
    for phase in PHASES:
        losses = [row.win_chance_loss for row in rows if row.phase == phase]
        measures[phase] = sum(losses) / len(losses) if losses else None
    return measures


def better_than(value: float | None, others: list[float], higher_is_better: bool) -> int | None:
    if value is None or len(others) < MIN_COMPARABLE_GAMES:
        return None
    mine = round(value, 6)
    points = 0.0
    for other in (round(other, 6) for other in others):
        if other == mine:
            points += 0.5
        elif (other < mine) == higher_is_better:
            points += 1
    return round(100 * points / len(others))


def standing(mine: Mapping, others: Sequence[Mapping]) -> Standing:
    items = {
        name: StandingValue(
            better_than=better_than(mine[name], [row[name] for row in others if row[name] is not None], higher)
        )
        for name, higher in HIGHER_IS_BETTER.items()
    }
    return Standing(games=len(others), items=StandingItems(**items))


def insights(
    moves: list[GameMove], boards: list[chess.Board], analyzed: dict[int, Move], color: str,
    accuracy: float | None, others: Sequence[Mapping],
) -> Insights:
    every_accuracy = [row["accuracy"] for row in others] + ([accuracy] if accuracy is not None else [])
    average = round(sum(every_accuracy) / len(every_accuracy), 1) if every_accuracy else None
    mine = mean_losses(moves, boards, analyzed, by_user=True)
    theirs = mean_losses(moves, boards, analyzed, by_user=False)
    return Insights(
        headline=headline(accuracy, average, mine),
        highlights=highlights(moves, boards, analyzed),
        phase_grades=SideGrades(user=grades(mine), opponent=grades(theirs)),
        standing=standing(game_measures([row for row in analyzed.values() if row.color == color], accuracy), others),
    )
