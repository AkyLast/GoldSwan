"""Etapa 9: regra estática de sacrifício (14 posições fixas do contrato) e conferência com a linha do motor."""

import chess
import pytest

from app.services.sacrificio import material_recovered, static_sacrifice_value

CASES = [
    ("torre toma h7 e o rei captura", "5rk1/5ppp/8/8/7R/8/5PPP/6K1 w - - 0 1", "h4h7", 4),
    ("presente grego", "r1bq1rk1/pppnbppp/4pn2/3p4/2PP4/2NBPN2/PP3PPP/R1BQ1RK1 w - - 0 9", "d3h7", 2),
    ("dama vai para casa atacada pelo bispo", "rnbqkbnr/ppp1pppp/3p4/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", "d1g4", 9),
    ("cavalo toma peão defendido por cavalo", "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3", "f3e5", 2),
    ("bispo para casa atacada por peão", "r1bqkbnr/1ppp1ppp/p1n5/8/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 4", "f1b5", 3),
    ("Réti-Tartakower, dama por mate", "rnb1kb1r/pp3ppp/2p5/4q3/4n3/3Q4/PPPB1PPP/2KR1BNR w kq - 0 9", "d3d8", 9),
    ("troca de peão", "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", "e4d5", 0),
    ("troca de damas", "3qk3/8/8/8/8/8/8/3QK3 w - - 0 1", "d1d8", 0),
    ("peça que só o cravado poderia capturar", "4k3/4n3/8/8/8/8/2B1R3/4K3 w - - 0 1", "c2f5", 0),
    ("dama já estava pendurada antes", "rnbqkbnr/pppp1ppp/8/4p3/3QP3/8/PPP2PPP/RNB1KBNR w KQkq - 0 3", "b1c3", 0),
    ("promoção", "8/4P3/8/8/8/2k5/8/K7 w - - 0 1", "e7e8q", 0),
    ("desenvolver cavalo", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", "g1f3", 0),
    ("torre por cavalo e peão", "r1bq1rk1/ppp2ppp/2n2n2/3pp3/2B5/2N2N2/PPPP1PPP/R1BQR1K1 w - - 0 7", "e1e5", 0),
    ("gambito do rei, peão por peão", "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", "f2f4", 0),
]


@pytest.mark.parametrize(("name", "fen", "uci", "value"), CASES, ids=[case[0] for case in CASES])
def test_regra_estatica_nas_posicoes_fixas(name, fen, uci, value):
    assert static_sacrifice_value(chess.Board(fen), chess.Move.from_uci(uci)) == value


def test_sao_14_posicoes_6_sacrificios_e_8_que_nao_sao():
    assert len(CASES) == 14
    assert sum(1 for case in CASES if case[3] >= 2) == 6


LINES = [
    (
        "Réti: dama por mate",
        "rnb1kb1r/pp3ppp/2p5/4q3/4n3/3Q4/PPPB1PPP/2KR1BNR w kq - 0 9", "d3d8", "e8d8 d2g5 d8e8 d1d8", False,
    ),
    (
        "presente grego: não recupera",
        "r1bq1rk1/pppnbppp/4pn2/3p4/2PP4/2NBPN2/PP3PPP/R1BQ1RK1 w - - 0 9", "d3h7", "g8h7 f3g5 h7g8 d1c2 d5c4 e3e4", False,
    ),
    (
        "armadilha de Legal: recupera",
        "rn1qkbnr/ppp2p1p/3p2p1/4p3/2B1P1b1/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 0 5", "f3e5", "d6e5 d1g4 b8c6 g4f3 d8d7 c4b5", True,
    ),
]


@pytest.mark.parametrize(("name", "fen", "uci", "line", "recovered"), LINES, ids=[line[0] for line in LINES])
def test_conferencia_com_a_linha_do_motor(name, fen, uci, line, recovered):
    moves = [chess.Move.from_uci(text) for text in line.split()]
    assert material_recovered(chess.Board(fen), chess.Move.from_uci(uci), moves) is recovered


def test_linha_curta_sem_mate_vale_como_recuperado():
    board = chess.Board(CASES[2][1])
    assert material_recovered(board, chess.Move.from_uci("d1g4"), [chess.Move.from_uci("c8g4")]) is True


def test_linha_com_lance_ilegal_para_e_conta_como_recuperado():
    board = chess.Board(CASES[2][1])
    assert material_recovered(board, chess.Move.from_uci("d1g4"), [chess.Move.from_uci("a7a5")]) is True
