"""Tema tático de um puzzle, por heurística. Só funções puras sobre python-chess.

As regras estão em docs/API.md, "Fase, abertura e tema". Todas olham o PRIMEIRO lance da
solução. Aqui `me` é quem joga (o usuário) e `opp` é o adversário. É rótulo, não prova:
quem garante que o lance é o melhor é o motor.

A ordem de `detect_theme` decide quando mais de uma regra casa: mate, garfo, raio-x,
cravada, peça pendurada, outro.
"""

import chess

from app.services.classificador import Evaluation

THEMES = ("mate", "fork", "skewer", "pin", "hanging", "other")

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
KING_VALUE = 100  # só para comparar: nunca é "capturado", mas conta como atacante
SLIDERS = (chess.BISHOP, chess.ROOK, chess.QUEEN)
MIN_TARGET = 3  # peça menor que isto (peão) não conta como alvo nem como pendurada


def value(piece: chess.Piece) -> int:
    return KING_VALUE if piece.piece_type == chess.KING else VALUES[piece.piece_type]


def detect_theme(before: chess.Board, move: chess.Move, best: Evaluation, threat_defense: bool = True) -> str:
    """`before`: posição antes do erro; `move`: o melhor lance; `best`: sua avaliação (brancas)."""
    me = before.turn
    after = before.copy(stack=False)
    after.push(move)

    if is_mate_theme(before, after, best, me, threat_defense):
        return "mate"
    if is_fork(after, move, not me):
        return "fork"
    if is_skewer(after, move, not me):
        return "skewer"
    if is_pin(before, after, move, not me):
        return "pin"
    if is_hanging(before, after, move, me):
        return "hanging"
    return "other"


def mates_in_one(board: chess.Board) -> bool:
    """Quem tem a vez dá mate em um lance?"""
    for move in list(board.legal_moves):
        board.push(move)
        mate = board.is_checkmate()
        board.pop()
        if mate:
            return True
    return False


def is_mate_theme(
    before: chess.Board, after: chess.Board, best: Evaluation, me: chess.Color, threat_defense: bool = True
) -> bool:
    # (a) a melhor linha é um mate forçado a favor de quem joga.
    if best.mate is not None and best.mate != 0 and (best.mate > 0) == (me == chess.WHITE):
        return True
    # (b) ameaça de mate: se `me` passasse a vez, o adversário daria mate; o lance acaba com isso.
    if not threat_defense or before.is_check():
        return False
    waiting = before.copy(stack=False)
    waiting.push(chess.Move.null())
    return mates_in_one(waiting) and not mates_in_one(after)


def is_fork(after: chess.Board, move: chess.Move, opp: chess.Color) -> bool:
    """A peça movida (não é o rei) ataca 2 ou mais alvos."""
    piece = after.piece_at(move.to_square)
    if piece is None or piece.piece_type == chess.KING:
        return False
    targets = 0
    for square in after.attacks(move.to_square):
        target = after.piece_at(square)
        if target is None or target.color != opp:
            continue
        if target.piece_type == chess.KING:  # atacar o rei é dar xeque
            targets += 1
        elif value(target) > value(piece):
            targets += 1
        elif value(target) >= MIN_TARGET and not after.is_attacked_by(opp, square):
            targets += 1  # peça sem defesa
    return targets >= 2


def first_piece_beyond(board: chess.Board, start: int, file_step: int, rank_step: int) -> int | None:
    """Primeira casa ocupada depois de `start`, andando na direção dada."""
    file, rank = chess.square_file(start) + file_step, chess.square_rank(start) + rank_step
    while 0 <= file < 8 and 0 <= rank < 8:
        square = chess.square(file, rank)
        if board.piece_at(square) is not None:
            return square
        file, rank = file + file_step, rank + rank_step
    return None


def direction(origin: int, target: int) -> tuple[int, int]:
    def sign(number: int) -> int:
        return (number > 0) - (number < 0)

    return (
        sign(chess.square_file(target) - chess.square_file(origin)),
        sign(chess.square_rank(target) - chess.square_rank(origin)),
    )


def is_skewer(after: chess.Board, move: chess.Move, opp: chess.Color) -> bool:
    """Raio-x: peça valiosa (ou o rei) na frente de outra, na mesma linha de uma peça deslizante."""
    slider = after.piece_at(move.to_square)
    if slider is None or slider.piece_type not in SLIDERS:
        return False
    for front_square in after.attacks(move.to_square):
        front = after.piece_at(front_square)
        if front is None or front.color != opp:
            continue
        file_step, rank_step = direction(move.to_square, front_square)
        behind_square = first_piece_beyond(after, front_square, file_step, rank_step)
        behind = after.piece_at(behind_square) if behind_square is not None else None
        if behind is None or behind.color != opp or behind.piece_type == chess.KING:
            continue
        if value(front) <= value(behind):  # o rei vale 100: sempre passa
            continue
        # Capturar a de trás não pode perder material.
        if not after.is_attacked_by(opp, behind_square) or value(behind) >= value(slider):
            return True
    return False


def pinned_squares(board: chess.Board, color: chess.Color) -> set[int]:
    return {
        square
        for square, piece in board.piece_map().items()
        if piece.color == color
        and piece.piece_type not in (chess.KING, chess.PAWN)
        and value(piece) >= MIN_TARGET
        and board.is_pinned(color, square)
    }


def is_pin(before: chess.Board, after: chess.Board, move: chess.Move, opp: chess.Color) -> bool:
    """O lance cria uma cravada absoluta nova, e a peça movida é quem crava."""
    king = after.king(opp)
    if king is None:
        return False
    already = pinned_squares(before, opp)
    for square in pinned_squares(after, opp) - already:
        file_step, rank_step = direction(king, square)  # do rei para a peça cravada
        pinner = first_piece_beyond(after, square, file_step, rank_step)
        if pinner == move.to_square:
            return True
    return False


def is_hanging(before: chess.Board, after: chess.Board, move: chess.Move, me: chess.Color) -> bool:
    opp = not me
    # (a) o lance captura uma peça do adversário e ninguém recaptura. Olha DEPOIS da captura: assim
    # vê também a linha que a própria captura abre (dama atrás da peça que capturou).
    captured = before.piece_at(move.to_square)
    if captured is not None and captured.color == opp and value(captured) >= MIN_TARGET:
        if not after.is_attacked_by(opp, move.to_square):
            return True
    # (b) uma peça de `me` está em risco e o lance a tira dali ou captura um atacante.
    for square, piece in before.piece_map().items():
        if piece.color != me or piece.piece_type == chess.KING or value(piece) < MIN_TARGET:
            continue
        attackers = before.attackers(opp, square)
        if not attackers:
            continue
        cheapest = min(value(before.piece_at(attacker)) for attacker in attackers)
        at_risk = not before.is_attacked_by(me, square) or cheapest < value(piece)
        if at_risk and (move.from_square == square or move.to_square in attackers):
            return True
    return False
