"""Detecção de sacrifício: regra estática de trocas (SEE) e conferência com a linha do motor.

Só funções puras sobre python-chess. A regra é CONSERVADORA de propósito: um falso "brilhante" incomoda
mais do que um brilhante que não apareceu. As regras e as posições de teste estão em docs/API.md, "Etapa 9".
"""

from collections.abc import Iterator

import chess

PIECE_VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
KING_VALUE = 100  # só para a ordem de quem captura primeiro: o rei é sempre o último
MIN_SACRIFICE = 2  # material entregue (já descontado o que o lance ganhou) para contar como sacrifício
PV_WINDOW = 6  # meios-lances da linha do motor examinados depois do lance
RECOVERY_TOLERANCE = 1  # material de volta a este tanto do saldo inicial (ou mais) = recuperado


def piece_value(piece: chess.Piece) -> int:
    return PIECE_VALUES.get(piece.piece_type, KING_VALUE)


def least_valuable_attacker(board: chess.Board, square: chess.Square, color: chess.Color, skip_pinned: bool) -> chess.Square | None:
    """Casa da peça de menor valor de `color` que captura em `square`.

    O rei só entra se o outro lado não tiver mais atacantes. `skip_pinned` tira as peças cravadas
    (quem ataca usa só as que podem de fato capturar; quem defende usa todas).
    """
    options = []
    for origin in board.attackers(color, square):
        piece = board.piece_at(origin)
        if piece.piece_type == chess.KING and board.attackers(not color, square):
            continue
        if skip_pinned and board.is_pinned(color, origin):
            continue
        options.append((piece_value(piece), origin))
    return min(options)[1] if options else None


def exchange_gain(board: chess.Board, square: chess.Square, attacker: chess.Color, first_from: chess.Square) -> int:
    """Material que `attacker` ganha capturando em `square` com a peça de `first_from` e trocando até o fim.

    Cada lado captura sempre com a peça mais barata e pode parar quando for melhor. Nunca é negativo.
    """
    work = board.copy(stack=False)
    on_square = work.piece_at(square)
    if on_square is None:
        return 0
    gains: list[int] = []
    color = attacker
    origin: chess.Square | None = first_from
    while origin is not None:
        piece = work.piece_at(origin)
        gains.append(piece_value(on_square) - (gains[-1] if gains else 0))
        work.remove_piece_at(origin)
        work.set_piece_at(square, piece)
        on_square = piece
        color = not color
        origin = least_valuable_attacker(work, square, color, skip_pinned=color == attacker)
    while len(gains) > 1:
        gains[-2] = -max(-gains[-2], gains[-1])
        gains.pop()
    return max(0, gains[0])


def material_at_risk(board: chess.Board, mover: chess.Color, legal_only: bool) -> int:
    """Maior perda de material que o adversário de `mover` provoca capturando uma peça (não rei) dele.

    `legal_only` conta só as capturas legais (depois do lance: xeque e cravada importam). Antes do lance
    contam também as ilegais, para que "já estava pendurada" valha mais.
    """
    return max((gain for _, gain in capture_gains(board, mover, legal_only)), default=0)


def exposed_squares(board: chess.Board, mover: chess.Color, legal_only: bool) -> set[chess.Square]:
    return {square for square, gain in capture_gains(board, mover, legal_only) if gain > 0}


def capture_gains(board: chess.Board, mover: chess.Color, legal_only: bool) -> Iterator[tuple[chess.Square, int]]:
    probe = board.copy(stack=False)
    probe.turn = not mover
    moves = probe.legal_moves if legal_only else probe.pseudo_legal_moves
    for capture in moves:
        if not probe.is_capture(capture):
            continue
        victim = probe.piece_at(capture.to_square)
        if victim is None or victim.color != mover or victim.piece_type == chess.KING:
            continue
        yield capture.to_square, exchange_gain(probe, capture.to_square, not mover, capture.from_square)


def captured_value(board: chess.Board, move: chess.Move) -> int:
    if board.is_en_passant(move):
        return PIECE_VALUES[chess.PAWN]
    victim = board.piece_at(move.to_square)
    return piece_value(victim) if victim else 0


def moved_piece_sacrifice(board: chess.Board, move: chess.Move) -> int:
    if move.promotion or board.is_castling(move):
        return 0
    mover = board.turn
    risk_before = material_at_risk(board, mover, legal_only=False)
    after = board.copy(stack=False)
    after.push(move)
    gains = dict(capture_gains(after, mover, legal_only=True))
    given = gains.get(move.to_square, 0) - captured_value(board, move)
    if given >= MIN_SACRIFICE and max(gains.values(), default=0) > risk_before:
        return given
    return 0


def static_sacrifice_value(board: chess.Board, move: chess.Move) -> int:
    """Material entregue pelo lance pela regra estática, ou 0 se não for sacrifício. `board` é a posição ANTES."""
    if move.promotion or board.is_castling(move):
        return 0
    mover = board.turn
    risk_before = material_at_risk(board, mover, legal_only=False)
    after = board.copy(stack=False)
    after.push(move)
    risk_after = material_at_risk(after, mover, legal_only=True)
    given = risk_after - captured_value(board, move)
    if given >= MIN_SACRIFICE and risk_after > risk_before:
        return given
    return 0


def material_balance(board: chess.Board, color: chess.Color) -> int:
    return sum(
        value * (len(board.pieces(piece_type, color)) - len(board.pieces(piece_type, not color)))
        for piece_type, value in PIECE_VALUES.items()
    )


def material_trace(board: chess.Board, move: chess.Move, line: list[chess.Move]) -> tuple[list[int], bool]:
    """Saldo de material de quem jogou (em relação ao de antes) depois do lance e de cada lance da linha.

    `line` é a variação principal da posição DEPOIS do lance; só os primeiros PV_WINDOW lances são seguidos
    e um lance ilegal encerra a leitura. O segundo valor diz se a linha terminou em mate dado por quem jogou.
    """
    mover = board.turn
    work = board.copy(stack=False)
    base = material_balance(work, mover)
    work.push(move)
    balances = [material_balance(work, mover) - base]
    mated_opponent = False
    for reply in line[:PV_WINDOW]:
        if reply not in work.legal_moves:
            break
        work.push(reply)
        balances.append(material_balance(work, mover) - base)
        mated_opponent = work.is_checkmate() and work.turn != mover
    return balances, mated_opponent


def recovered_from_trace(balances: list[int], mated_opponent: bool) -> bool:
    """Decide, pelos saldos, se o material voltou: é combinação, não sacrifício.

    Só contam os saldos depois das respostas de quem jogou (posições 2, 4 e 6). Mate dado por ele: não
    recuperou. Linha curta sem mate: não dá para concluir, e a dúvida vale como "recuperado".
    """
    if mated_opponent:
        return False
    if len(balances) - 1 < PV_WINDOW:
        return True
    return any(balance >= -RECOVERY_TOLERANCE for balance in balances[2::2])


def material_recovered(board: chess.Board, move: chess.Move, line: list[chess.Move]) -> bool:
    return recovered_from_trace(*material_trace(board, move, line))
