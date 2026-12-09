"""Nome e família a partir da base de teoria, pelos lances (docs/API.md, etapa 4)."""

import chess
import pytest

from app.services.aberturas import UNKNOWN, get_theory, opening_family
from app.services.indice import MAX_PLY, index_pgn


def pgn_of(moves: str) -> str:
    return f'[Event "x"]\n\n{moves} *'


# A mesma tabela do contrato ("Nome e família").
@pytest.mark.parametrize(
    ("moves", "name", "family"),
    [
        ("1. d4 d5 2. Bf4", "Queen's Pawn Game: Accelerated London System", "London System"),
        ("1. d4 d5 2. Nf3 Nf6 3. Bf4", "Queen's Pawn Game: London System", "London System"),
        ("1. d4 Nf6 2. Bf4", "Indian Defense: Accelerated London System", "London System"),
        ("1. d4 Nf6 2. Nf3 g6 3. Bf4", "London System", "London System"),
        ("1. d4 d5 2. c4", "Queen's Gambit", "Queen's Gambit"),
        ("1. d4 d5 2. c4 dxc4", "Queen's Gambit Accepted", "Queen's Gambit Accepted"),
        ("1. d4 d5 2. c4 e6", "Queen's Gambit Declined", "Queen's Gambit Declined"),
        (
            "1. Nf3 Nf6 2. c4 e6 3. Nc3 d5 4. d4",  # transposição
            "Queen's Gambit Declined: Three Knights Variation",
            "Queen's Gambit Declined",
        ),
        ("1. d4 d5 2. c4 c6", "Slav Defense", "Slav Defense"),
        ("1. e4 c5 2. c3", "Sicilian Defense: Alapin Variation", "Sicilian Defense"),
        (
            "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6",
            "Sicilian Defense: Najdorf Variation",
            "Sicilian Defense",
        ),
    ],
)
def test_name_and_family_come_from_the_moves(moves, name, family):
    columns = index_pgn(pgn_of(moves)).columns
    assert (columns["opening_name"], columns["opening_family"]) == (name, family)
    assert columns["eco"]


def test_family_ignores_with_suffix_and_only_promotes_systems_under_generic_starts():
    assert opening_family("London System, with Be2") == "London System"
    assert opening_family("Queen's Pawn Game: Colle System") == "Colle System"
    assert opening_family("Indian Defense: Knights Variation") == "Indian Defense"
    assert opening_family("French Defense: London System") == "French Defense"


def test_every_first_move_has_a_name_and_game_without_moves_is_unknown():
    theory = get_theory()
    board = chess.Board()
    for move in list(board.legal_moves):
        board.push(move)
        assert board.epd() in theory.named
        board.pop()
    columns = index_pgn(pgn_of("")).columns
    assert (columns["opening_name"], columns["eco"], columns["family_line"]) == (UNKNOWN, None, "")


def test_family_line_stops_where_the_final_family_starts():
    columns = index_pgn(pgn_of("1. d4 d5 2. Bf4 Nf6 3. Nf3 e6")).columns
    assert columns["family_line"] == "d2d4,d7d5,c1f4"


def test_theory_exit_is_the_move_from_the_last_position_in_the_base():
    # Depois de 2...Nf6 a posição não consta, mas 3. Nf3 volta à base (transposição).
    back = index_pgn(pgn_of("1. d4 d5 2. Bf4 Nf6 3. Nf3")).columns
    assert back["theory_plies"] == 5
    assert back["theory_exit_uci"] is None  # terminou ainda na base

    left = index_pgn(pgn_of("1. d4 d5 2. a3 e6")).columns
    assert (left["theory_plies"], left["theory_exit_san"]) == (2, "a3")


def test_positions_stop_at_40_plies_and_skip_repetitions():
    shuffle = " ".join(f"{n}. Nf3 Nf6 {n + 1}. Ng1 Ng8" for n in range(1, 31, 2))
    repeated = index_pgn(pgn_of(shuffle)).positions
    assert [row["ply"] for row in repeated] == [1, 2, 3, 4]  # as 4 posições do vaivém

    long_game = index_pgn(pgn_of(
        "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O "
        "9. h3 Nb8 10. d4 Nbd7 11. Nbd2 Bb7 12. Bc2 Re8 13. Nf1 Bf8 14. Ng3 g6 15. a4 c5 "
        "16. d5 c4 17. Bg5 h6 18. Be3 Nc5 19. Qd2 h5 20. Bg5 Bg7 21. Nh2 Qb6 22. Ra2 Rf8"
    )).positions
    assert max(row["ply"] for row in long_game) == MAX_PLY
    assert all(row["uci"] for row in long_game)  # passou do limite: não há "posição final"


def test_short_game_has_final_position_but_truncated_pgn_does_not():
    finished = index_pgn(pgn_of("1. e4 e5")).positions
    assert [(row["ply"], row["uci"]) for row in finished] == [(1, "e2e4"), (2, "e7e5"), (3, None)]

    broken = index_pgn(pgn_of("1. e4 e5 2. Ke8 Nc6")).positions  # lance ilegal
    assert [row["uci"] for row in broken] == ["e2e4", "e7e5"]
