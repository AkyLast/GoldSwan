import pytest

from app.services.aberturas import UNKNOWN
from app.services.partidas import DRAW_CODES, classify_result, to_game
from tests.conftest import make_pgn, make_raw_game


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("win", "win"),
        *[(code, "draw") for code in sorted(DRAW_CODES)],
        ("checkmated", "loss"),
        ("resigned", "loss"),
        ("timeout", "loss"),
        ("abandoned", "loss"),
        ("lose", "loss"),
        ("kingofthehill", "loss"),
    ],
)
def test_classify_result_by_code(code: str, expected: str):
    assert classify_result(code) == expected


def test_username_case_insensitive_and_unrated_included():
    raw = make_raw_game(
        uuid="case-1",
        white="Alice_Chess",
        black="Opponent_1",
        white_result="agreed",
        black_result="agreed",
        rated=False,
    )
    game = to_game(raw, "ALICE_chess")
    assert game is not None
    assert game.username == "alice_chess"
    assert game.color == "white"
    assert game.opponent == "Opponent_1"
    assert game.result == "draw"
    assert game.result_detail == "agreed"
    assert game.rated is False

    raw_black = make_raw_game(
        uuid="case-2",
        white="Other",
        black="ALICE_CHESS",
        white_result="win",
        black_result="resigned",
    )
    game_black = to_game(raw_black, "Alice_Chess")
    assert game_black is not None
    assert game_black.color == "black"
    assert game_black.result == "loss"
    assert game_black.result_detail == "resigned"


def test_chess_edge_cases_castling_en_passant_promotion_mate_and_no_moves():
    # Partida com roque curto/longo, en passant, promoção e mate
    pgn_full = make_pgn(
        eco="C50",
        eco_url="https://www.chess.com/openings/Italian-Game-3...Bc5",
        moves="1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. O-O d6 5. d4 Qe7 6. Be3 Bd7 7. Nc3 O-O-O "
        "8. e5 f5 9. exf6 Nh6 10. f7 Nf5 11. f8=Q+ Rxf8 12. Qd3 Qh4 13. Qxf5 Qxf2# 0-1",
        result="0-1",
    )
    raw_full = make_raw_game(
        uuid="edge-full",
        white="alice",
        black="bob",
        white_result="checkmated",
        black_result="win",
        pgn=pgn_full,
    )
    game_full = to_game(raw_full, "alice")
    assert game_full is not None
    assert game_full.result == "loss"
    assert game_full.result_detail == "checkmated"
    assert game_full.opening_name == "Italian Game"
    assert game_full.eco == "C50"
    assert "f8=Q+" in game_full.pgn
    assert "exf6" in game_full.pgn
    assert "O-O-O" in game_full.pgn

    # Partida abandonada / sem lances
    pgn_empty_moves = make_pgn(eco=None, eco_url=None, moves="", result="0-1")
    raw_abandoned = make_raw_game(
        uuid="edge-abandoned",
        white="alice",
        black="bob",
        white_result="abandoned",
        black_result="win",
        pgn=pgn_empty_moves,
    )
    game_abandoned = to_game(raw_abandoned, "alice")
    assert game_abandoned is not None
    assert game_abandoned.result == "loss"
    assert game_abandoned.result_detail == "abandoned"
    assert game_abandoned.opening_name == UNKNOWN
    assert game_abandoned.opening_family == UNKNOWN
    assert game_abandoned.eco is None


def test_opening_without_eco_code_or_without_eco_url():
    # PGN com ECOUrl mas sem header ECO
    pgn_no_eco = make_pgn(
        eco=None,
        eco_url="https://www.chess.com/openings/French-Defense-Winawer-Variation-4.e5",
    )
    game_no_eco = to_game(make_raw_game(uuid="no-eco", pgn=pgn_no_eco), "alice")
    assert game_no_eco is not None
    assert game_no_eco.opening_name == "French Defense Winawer Variation"
    assert game_no_eco.opening_family == "French Defense"
    assert game_no_eco.eco is None

    # PGN com ECO mas sem ECOUrl -> Desconhecida e eco=None conforme docs/API.md
    pgn_only_eco = make_pgn(eco="B00", eco_url=None)
    game_only_eco = to_game(make_raw_game(uuid="only-eco", pgn=pgn_only_eco), "alice")
    assert game_only_eco is not None
    assert game_only_eco.opening_name == UNKNOWN
    assert game_only_eco.opening_family == UNKNOWN
    assert game_only_eco.eco is None


@pytest.mark.parametrize("rules", ["chess960", "bughouse", "threecheck", "crazyhouse", "oddschess"])
def test_variants_are_ignored_even_with_eco(rules: str):
    raw = make_raw_game(
        uuid=f"var-{rules}",
        rules=rules,
        pgn=make_pgn(eco="A00", eco_url="https://www.chess.com/openings/Polish-Opening"),
    )
    assert to_game(raw, "alice") is None


def test_non_standard_initial_position_ignored_and_standard_fen_accepted():
    odds_fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/1NBQKBNR w Kkq - 0 1"
    raw_pgn_fen = make_raw_game(uuid="odds-pgn", pgn=make_pgn(fen=odds_fen))
    assert to_game(raw_pgn_fen, "alice") is None

    raw_initial_setup = make_raw_game(uuid="odds-json", initial_setup=odds_fen)
    assert to_game(raw_initial_setup, "alice") is None

    standard_fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    raw_standard = make_raw_game(
        uuid="std-fen",
        pgn=make_pgn(fen=standard_fen),
        initial_setup=standard_fen,
    )
    assert to_game(raw_standard, "alice") is not None


def test_missing_or_empty_pgn_ignored_and_incomplete_data_raises():
    assert to_game(make_raw_game(uuid="no-pgn", pgn="") | {"pgn": ""}, "alice") is None
    raw_none = make_raw_game(uuid="none-pgn")
    raw_none["pgn"] = None
    assert to_game(raw_none, "alice") is None

    bad_user = make_raw_game(uuid="wrong-user", white="other1", black="other2")
    with pytest.raises(ValueError):
        to_game(bad_user, "alice")

    incomplete = make_raw_game(uuid="no-end-time")
    del incomplete["end_time"]
    with pytest.raises(KeyError):
        to_game(incomplete, "alice")
