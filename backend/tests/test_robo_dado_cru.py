import chess
import pytest
from fastapi.testclient import TestClient

from app.services.robo import IllegalGame, check_counters
from app.services.stockfish import StockfishEngine
from tests.motor_support import FakeEngines
from tests.puzzle_support import build_app
from tests.test_stockfish_real import STOCKFISH_BIN

KINGS = "4k3/8/8/8/8/8/8/4K2R w - - {half} {full}"
EP_NOT_CAPTURABLE = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"


def bot_move(client, fen, moves=(), color="white", level=1000):
    return client.post(
        "/api/bot/move", json={"start_fen": fen, "moves": list(moves), "level": level, "color": color, "seed": 3}
    )


@pytest.mark.parametrize("half, full", [(100, 1), (99999, 1), (7, 0), (0, 10000), (0, 99999)])
def test_contador_fora_do_limite_da_422_invalid_position_sem_abrir_motor(tmp_path, half, full):
    engines = FakeEngines()
    app = build_app(tmp_path, bot_engine_factory=engines)
    with TestClient(app) as client:
        response = bot_move(client, KINGS.format(half=half, full=full))
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_position"
    assert engines.engines == [] and engines.calls == []


@pytest.mark.parametrize("half, full", [(99, 9999), (0, 1)])
def test_contador_no_limite_passa_e_o_motor_falso_joga(tmp_path, half, full):
    engines = FakeEngines()
    app = build_app(tmp_path, bot_engine_factory=engines)
    with TestClient(app) as client:
        response = bot_move(client, KINGS.format(half=half, full=full))
    assert response.status_code == 200
    assert len(engines.calls) == 1


def test_casa_de_en_passant_que_nenhum_peao_captura_passa(tmp_path):
    engines = FakeEngines()
    app = build_app(tmp_path, bot_engine_factory=engines)
    with TestClient(app) as client:
        response = bot_move(client, EP_NOT_CAPTURABLE, color="black")
    assert response.status_code == 200


def test_contador_que_nao_e_numero_nao_passa():
    with pytest.raises(IllegalGame):
        check_counters("8/8/8/8/8/8/8/K6k w - - x 1")
    check_counters("8/8/8/8/8/8/8/K6k w - -")


@pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não encontrado no ambiente")
@pytest.mark.parametrize("half, full", [(99, 9999), (0, 1), (99, 1)])
def test_motor_real_joga_com_os_contadores_nos_limites(tmp_path, half, full):
    app = build_app(tmp_path, bot_engine_factory=lambda: StockfishEngine(STOCKFISH_BIN, 12, threads=1))
    fen = f"4k3/8/8/8/8/8/8/4K2R w - - {half} {full}"
    with TestClient(app) as client:
        response = bot_move(client, fen, level=1500)
    assert response.status_code == 200
    assert chess.Move.from_uci(response.json()["uci"]) in chess.Board(fen).legal_moves


@pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não encontrado no ambiente")
def test_motor_real_joga_com_en_passant_que_nenhum_peao_captura(tmp_path):
    app = build_app(tmp_path, bot_engine_factory=lambda: StockfishEngine(STOCKFISH_BIN, 12, threads=1))
    with TestClient(app) as client:
        response = bot_move(client, EP_NOT_CAPTURABLE, color="black", level=1500)
    assert response.status_code == 200
    assert chess.Move.from_uci(response.json()["uci"]) in chess.Board(EP_NOT_CAPTURABLE).legal_moves


FIVE_FIELDS = "4k3/8/8/8/8/8/4P3/4K3 w - - {half}"


@pytest.mark.parametrize("half", [100, 40000])
@pytest.mark.parametrize("moves, color", [([], "white"), (["e2e4"], "black")])
def test_fen_de_cinco_campos_com_halfmove_fora_do_limite_da_422_sem_abrir_motor(tmp_path, half, moves, color):
    engines = FakeEngines()
    app = build_app(tmp_path, bot_engine_factory=engines)
    with TestClient(app) as client:
        response = bot_move(client, FIVE_FIELDS.format(half=half), moves=moves, color=color)
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_position"
    assert engines.engines == [] and engines.calls == []


@pytest.mark.parametrize("fen", [FIVE_FIELDS.format(half=99), "4k3/8/8/8/8/8/4P3/4K3 w - -", "4k3/8/8/8/8/8/4P3/4K3 w"])
def test_fen_com_menos_de_seis_campos_dentro_do_limite_ou_sem_contadores_passa(tmp_path, fen):
    engines = FakeEngines()
    app = build_app(tmp_path, bot_engine_factory=engines)
    with TestClient(app) as client:
        response = bot_move(client, fen)
    assert response.status_code == 200 and len(engines.calls) == 1
