import math

import chess
import pytest

from app.services.classificador import (
    Evaluation,
    WIN_CHANCE_FACTOR,
    classify,
    game_phase,
    loss_range,
    win_chance,
    win_chance_loss,
)


@pytest.mark.parametrize(
    ("loss", "expected"),
    [
        (0.0, None),
        (4.9999, None),
        (5.0, "inaccuracy"),
        (9.9999, "inaccuracy"),
        (10.0, "mistake"),
        (19.9999, "mistake"),
        (20.0, "blunder"),
        (85.0, "blunder"),
    ],
)
def test_classify_exact_thresholds(loss: float, expected: str | None):
    assert classify(loss) == expected


def test_loss_range_boundaries():
    assert loss_range("inaccuracy") == (5, 10)
    assert loss_range("mistake") == (10, 20)
    assert loss_range("blunder") == (20, None)


def test_win_chance_cp_white_and_black_symmetry():
    ev_pos = Evaluation(cp=250)
    expected_white = 100 / (1 + math.exp(-WIN_CHANCE_FACTOR * 250))
    expected_black = 100 / (1 + math.exp(-WIN_CHANCE_FACTOR * -250))

    assert win_chance(ev_pos, "white") == pytest.approx(expected_white)
    assert win_chance(ev_pos, "black") == pytest.approx(expected_black)
    assert win_chance(ev_pos, "white") + win_chance(ev_pos, "black") == pytest.approx(100.0)
    assert win_chance(Evaluation(cp=0), "white") == pytest.approx(50.0)
    assert win_chance(Evaluation(cp=0), "black") == pytest.approx(50.0)


def test_win_chance_mate_positive_negative_and_zero():
    # Mate positivo: brancas dão mate
    assert win_chance(Evaluation(mate=3), "white") == 100.0
    assert win_chance(Evaluation(mate=3), "black") == 0.0

    # Mate negativo: pretas dão mate
    assert win_chance(Evaluation(mate=-2), "white") == 0.0
    assert win_chance(Evaluation(mate=-2), "black") == 100.0

    # Mate em 0: quem jogou acabou de dar mate -> 100 para qualquer cor
    assert win_chance(Evaluation(mate=0), "white") == 100.0
    assert win_chance(Evaluation(mate=0), "black") == 100.0


def test_win_chance_loss_played_best_and_non_negative():
    # Mesmo se a avaliação cair na busca seguinte, played_best=True zera a perda
    loss_best = win_chance_loss(
        Evaluation(cp=300), Evaluation(cp=0), mover="white", played_best=True
    )
    assert loss_best == 0.0

    # Quando a avaliação melhora para quem jogou (pretas), perda é 0 (nunca negativa)
    loss_improved = win_chance_loss(
        Evaluation(cp=100), Evaluation(cp=-200), mover="black", played_best=False
    )
    assert loss_improved == 0.0

    # Quando piora para as pretas (cp fica mais positivo), perda > 0
    loss_worse = win_chance_loss(
        Evaluation(cp=0), Evaluation(cp=300), mover="black", played_best=False
    )
    assert loss_worse == pytest.approx(50.0 - win_chance(Evaluation(cp=300), "black"))
    assert loss_worse > 20.0


def _board_with_officers(num_officers: int, fullmove_number: int) -> chess.Board:
    """Monta tabuleiro legal com exatamente `num_officers` peças (D/T/B/C) e `fullmove_number`."""
    board = chess.Board.empty()
    board.set_piece_at(chess.E1, chess.Piece(chess.KING, chess.WHITE))
    board.set_piece_at(chess.E8, chess.Piece(chess.KING, chess.BLACK))

    pool = [
        (chess.A1, chess.Piece(chess.ROOK, chess.WHITE)),
        (chess.B1, chess.Piece(chess.KNIGHT, chess.WHITE)),
        (chess.C1, chess.Piece(chess.BISHOP, chess.WHITE)),
        (chess.D1, chess.Piece(chess.QUEEN, chess.WHITE)),
        (chess.F1, chess.Piece(chess.BISHOP, chess.WHITE)),
        (chess.G1, chess.Piece(chess.KNIGHT, chess.WHITE)),
        (chess.H1, chess.Piece(chess.ROOK, chess.WHITE)),
        (chess.A8, chess.Piece(chess.ROOK, chess.BLACK)),
        (chess.B8, chess.Piece(chess.KNIGHT, chess.BLACK)),
        (chess.C8, chess.Piece(chess.BISHOP, chess.BLACK)),
        (chess.D8, chess.Piece(chess.QUEEN, chess.BLACK)),
        (chess.F8, chess.Piece(chess.BISHOP, chess.BLACK)),
        (chess.G8, chess.Piece(chess.KNIGHT, chess.BLACK)),
        (chess.H8, chess.Piece(chess.ROOK, chess.BLACK)),
    ]
    for square, piece in pool[:num_officers]:
        board.set_piece_at(square, piece)
    # Peões não contam como oficiais na regra de fase
    board.set_piece_at(chess.A2, chess.Piece(chess.PAWN, chess.WHITE))
    board.set_piece_at(chess.A7, chess.Piece(chess.PAWN, chess.BLACK))
    board.fullmove_number = fullmove_number
    return board


@pytest.mark.parametrize(
    ("officers", "fullmove", "expected_phase"),
    [
        # <= 6 peças é sempre endgame, mesmo no lance 1
        (6, 1, "endgame"),
        (6, 12, "endgame"),
        (0, 40, "endgame"),
        # 7 peças nunca é endgame nem opening -> middlegame
        (7, 1, "middlegame"),
        (7, 12, "middlegame"),
        (7, 30, "middlegame"),
        # 10 peças no lance 12 -> middlegame (opening exige >= 11)
        (10, 12, "middlegame"),
        # 11 peças no lance 12 -> opening (borda exata)
        (11, 12, "opening"),
        (14, 1, "opening"),
        # 11 ou 14 peças no lance 13 -> middlegame (borda do lance 12)
        (11, 13, "middlegame"),
        (14, 13, "middlegame"),
    ],
)
def test_game_phase_boundaries(officers: int, fullmove: int, expected_phase: str):
    board = _board_with_officers(officers, fullmove)
    assert game_phase(board) == expected_phase
