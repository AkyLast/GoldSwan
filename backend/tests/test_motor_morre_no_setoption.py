import logging

import chess
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.stockfish import EngineNotFound, StockfishEngine
from tests import uci_falso
from tests.motor_support import make_settings

RESERVA = "Stockfish 16"


def test_principal_que_morre_no_setoption_abre_a_reserva_e_avisa_sem_caminho(tmp_path, caplog):
    principal, _ = uci_falso.install(tmp_path / "principal", uci_falso.MORRE_NO_SETOPTION)
    reserva, _ = uci_falso.install(tmp_path / "reserva", engine=RESERVA)
    with caplog.at_level(logging.WARNING):
        engine = StockfishEngine(principal, 8, fallback_path=reserva)
    try:
        assert engine.name == RESERVA
        assert engine.evaluate(chess.Board()).best_move is not None
    finally:
        engine.close()
    assert "usando a reserva" in caplog.text and str(tmp_path) not in caplog.text


def test_principal_que_morre_no_setoption_sem_reserva_diz_que_nao_abriu(tmp_path, caplog):
    principal, principal_file = uci_falso.install(tmp_path / "principal", uci_falso.MORRE_NO_SETOPTION)
    with caplog.at_level(logging.DEBUG), pytest.raises(EngineNotFound) as caught:
        StockfishEngine(principal, 8)
    assert "não abriu" in str(caught.value) and str(tmp_path) not in str(caught.value) + caplog.text
    assert uci_falso.starts(principal_file) == 1


def test_app_com_principal_que_morre_no_setoption_responde_503_engine_not_found(tmp_path):
    principal, _ = uci_falso.install(tmp_path / "principal", uci_falso.MORRE_NO_SETOPTION)
    app = create_app(make_settings(tmp_path, stockfish_path=principal))
    with TestClient(app) as client:
        response = client.get("/api/engine/eval", params={"fen": "8/8/4k3/8/8/4K3/8/7R w - - 0 1"})
    assert response.status_code == 503 and response.json()["error"]["code"] == "engine_not_found"


def test_app_com_principal_que_morre_no_setoption_usa_a_reserva(tmp_path):
    principal, _ = uci_falso.install(tmp_path / "principal", uci_falso.MORRE_NO_SETOPTION)
    reserva, _ = uci_falso.install(tmp_path / "reserva", engine=RESERVA)
    app = create_app(make_settings(tmp_path, stockfish_path=principal, stockfish_fallback_path=reserva))
    with TestClient(app) as client:
        response = client.get("/api/engine/eval", params={"fen": "8/8/4k3/8/8/4K3/8/7R w - - 0 1"})
        version = client.get("/api/engine/status").json()["interactive"]["version"]
    assert response.status_code == 200 and version == RESERVA
