from types import SimpleNamespace

import chess
import chess.engine
import pytest
from sqlalchemy import inspect

from app.services import stockfish
from app.services.sacrificio import MIN_SACRIFICE, moved_piece_sacrifice, static_sacrifice_value
from app.services.stockfish import Evaluation, LineResult, StockfishEngine
from tests.classificacao_support import FullModeMixin
from tests.migracao_ciclo_support import banco_em_arquivo, conferir_modelos, descer, esquema_de, revisao_atual, subir
from tests.progresso_support import MotorPassoAPasso
from tests.puzzle_support import FakeLineEngine
from tests.test_completar import RecordingEngine

CASES = [
    ("cavalo atacado só por peão, sem defesa", "4k3/8/7p/8/8/5N2/8/4K3 w - - 0 1", "f3g5", 3),
    ("cavalo atacado por peão e defendido por peão", "4k3/8/7p/8/7P/5N2/8/4K3 w - - 0 1", "f3g5", 2),
    ("torre atacada por bispo, sem defesa", "4k3/8/8/8/8/8/2b5/R3K3 w - - 0 1", "a1a4", 5),
    ("dama atacada só por peão", "4k3/8/8/2p5/8/8/8/Q3K3 w - - 0 1", "a1d4", 9),
    ("peça defendida e atacada só pela dama não é entrega", "4k3/8/8/q7/8/8/3P4/3NK3 w - - 0 1", "d1c3", 0),
    ("captura com entrega desconta o que o lance capturou", "6k1/5ppp/8/8/8/3B4/8/4K3 w - - 0 1", "d3h7", 2),
    ("casa livre de ataque", "4k3/8/7p/8/8/5N2/8/4K3 w - - 0 1", "f3e5", 0),
    ("captura trocada por igual", "4k3/8/2p5/3r4/4P3/8/8/R3K3 w - - 0 1", "e4d5", 0),
    ("recaptura de mesmo valor", "3rk3/8/8/3r4/8/8/3R4/4K3 w - - 0 1", "d2d5", 0),
    ("lance de rei", "4k3/8/8/8/8/8/4p3/4K3 w - - 0 1", "e1d2", 0),
    ("promoção", "7r/P3k3/8/8/8/8/8/4K3 w - - 0 1", "a7a8q", 0),
    ("roque", "r3k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1g1", 0),
    ("peça que já estava pendurada e continua", "4k3/8/7p/8/6p1/5N2/8/4K3 w - - 0 1", "f3g5", 0),
]


@pytest.mark.parametrize(("name", "fen", "uci", "expected"), CASES, ids=[row[0] for row in CASES])
def test_entrega_da_peca_movida(name, fen, uci, expected):
    board = chess.Board(fen)
    assert moved_piece_sacrifice(board, chess.Move.from_uci(uci)) == expected


def test_peca_exposta_por_descoberta_nao_e_entrega_da_peca_movida():
    board = chess.Board("4r2k/8/8/8/4N3/8/8/4Q2K w - - 0 1")
    move = chess.Move.from_uci("e4c3")
    assert static_sacrifice_value(board, move) >= MIN_SACRIFICE
    assert moved_piece_sacrifice(board, move) == 0


def test_o_valor_da_peca_movida_nunca_passa_do_valor_estatico_de_qualquer_peca():
    for _, fen, uci, _ in CASES:
        board = chess.Board(fen)
        move = chess.Move.from_uci(uci)
        assert moved_piece_sacrifice(board, move) <= static_sacrifice_value(board, move)


class RecordedEngine:
    def __init__(self, infos):
        self.infos = infos
        self.calls = []

    def analyse(self, board, limit, multipv=None, game=None):
        self.calls.append((limit, multipv, game))
        return self.infos


def real_engine_with(infos, depth=12):
    engine = object.__new__(StockfishEngine)
    engine._engine = RecordedEngine(infos)
    engine._limit = chess.engine.Limit(depth=depth, time=stockfish.POSITION_TIME_LIMIT)
    engine._game = object()
    return engine


def lines_info(count, depth):
    board = chess.Board()
    moves = list(board.legal_moves)[:count]
    return [{"score": chess.engine.PovScore(chess.engine.Cp(30 - n), chess.WHITE), "pv": [move], "depth": depth} for n, move in enumerate(moves)]


def test_evaluate_lines_at_repassa_a_profundidade_pedida_e_devolve_a_alcancada():
    engine = real_engine_with(lines_info(4, 17), depth=12)
    lines = engine.evaluate_lines_at(chess.Board(), 4, 18)
    limit, multipv, game = engine._engine.calls[0]
    assert (limit.depth, limit.time, multipv) == (18, stockfish.POSITION_TIME_LIMIT, 4)
    assert game is engine._game
    assert [line.depth for line in lines] == [17, 17, 17, 17]
    assert [line.evaluation.cp for line in lines] == [30, 29, 28, 27]


def test_evaluate_lines_at_traz_menos_linhas_quando_ha_poucos_lances_legais():
    engine = real_engine_with(lines_info(2, 18))
    assert len(engine.evaluate_lines_at(chess.Board(), 4, 18)) == 2


def test_evaluate_lines_continua_na_profundidade_do_motor():
    engine = real_engine_with(lines_info(3, 12), depth=12)
    engine.evaluate_lines(chess.Board(), 3)
    assert engine._engine.calls[0][0].depth == 12


def test_evaluate_lines_at_com_motor_que_cai_levanta_engine_crashed():
    engine = real_engine_with([])

    def broken(*args, **kwargs):
        raise chess.engine.EngineTerminatedError()

    engine._engine.analyse = broken
    with pytest.raises(stockfish.EngineCrashed):
        engine.evaluate_lines_at(chess.Board(), 4, 18)


def test_todos_os_motores_falsos_cumprem_o_protocolo_com_evaluate_lines_at():
    board = chess.Board()
    for engine_class in (RecordingEngine, FakeLineEngine):
        assert callable(getattr(engine_class, "evaluate_lines_at", None)), engine_class
    for engine_class in (FullModeMixin, MotorPassoAPasso):
        assert callable(getattr(engine_class, "evaluate_lines_at", None)), engine_class

    fake = FakeLineEngine(default=[LineResult(Evaluation(cp=10), [next(iter(board.legal_moves))])])
    assert fake.evaluate_lines_at(board, 1, 18)[0].evaluation.cp == 10
    assert fake.calls_at == [(board.fen(), 18)]


def test_motor_falso_repassa_a_profundidade_e_devolve_menos_linhas_quando_ha_poucos_lances():
    engine = RecordingEngine.__new__(RecordingEngine)
    engine.calls = []
    engine.empty_lines = False
    engine.lines = {}
    board = chess.Board("7k/8/6K1/8/8/8/8/5Q2 b - - 0 1")
    lines = engine.evaluate_lines_at(board, 4, 18)
    assert engine.calls == [("lines_at", board.fen(), 18)]
    assert [line.depth for line in lines] == [18]


def test_migracao_0014_cria_e_remove_as_duas_colunas_nulas(tmp_path):
    _, engine = banco_em_arquivo(tmp_path)
    subir(engine, "0013")
    antes = {coluna["name"] for coluna in inspect(engine).get_columns("moves")}
    assert not {"sacrifice_loss", "sacrifice_depth"} & antes
    subir(engine, "0014")
    conferir_modelos(engine)
    colunas = {coluna["name"]: coluna for coluna in inspect(engine).get_columns("moves")}
    assert str(colunas["sacrifice_loss"]["type"]).upper().startswith(("FLOAT", "REAL", "DOUBLE"))
    assert str(colunas["sacrifice_depth"]["type"]).upper() == "INTEGER"
    assert colunas["sacrifice_loss"]["nullable"] and colunas["sacrifice_depth"]["nullable"]
    esquema = esquema_de(engine)
    descer(engine, "0013")
    assert revisao_atual(engine) == "0013"
    assert {coluna["name"] for coluna in inspect(engine).get_columns("moves")} == antes
    subir(engine, "0014")
    assert esquema_de(engine) == esquema
