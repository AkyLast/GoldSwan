import os
import signal
import threading
import time

import chess
import pytest
from fastapi.testclient import TestClient

import app.services.robo as robo
from app.main import create_app
from app.services.robo import BotService
from app.services.stockfish import EngineCrashed, StockfishEngine
from tests import uci_falso
from tests.motor_support import make_settings

NIVEIS = [1000, "max", 1500]
PRAZO = 0.3
CORPO = {"moves": [], "color": "white"}


@pytest.fixture(autouse=True)
def prazos_curtos(monkeypatch):
    monkeypatch.setattr(robo, "SEARCH_SECONDS", PRAZO)
    monkeypatch.setattr(robo, "LIMITED_SECONDS", PRAZO)
    monkeypatch.setattr(robo, "KILL_GRACE", PRAZO)


def processes_of(mode_file):
    found = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            command = open(f"/proc/{entry}/cmdline", "rb").read().decode(errors="replace")
            state = open(f"/proc/{entry}/stat").read().rsplit(")", 1)[1].split()[0]
        except OSError:
            continue
        if str(mode_file) in command and state != "Z":
            found.append(int(entry))
    return found


def alive_within(call, seconds):
    outcome = {}

    def run():
        try:
            outcome["value"] = call()
        except BaseException as error:
            outcome["error"] = error

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(seconds)
    return None if thread.is_alive() else outcome


def clean_up(mode_file):
    for pid in processes_of(mode_file):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


@pytest.mark.parametrize("level", NIVEIS)
def test_motor_mudo_e_morto_e_o_robo_falha_dentro_do_prazo_sem_segurar_a_chamada_seguinte(tmp_path, level):
    binary, mode_file = uci_falso.install(tmp_path / "bin", uci_falso.MUDO)
    service = BotService(lambda: StockfishEngine(binary, 8))
    board = chess.Board()
    try:
        started = time.monotonic()
        outcome = alive_within(lambda: service.move(board, level, 1), 20)
        assert outcome is not None, "o robô ficou preso no motor mudo"
        assert isinstance(outcome.get("error"), EngineCrashed)
        assert time.monotonic() - started < 10
        mode_file.write_text(f"{uci_falso.BOM}\n{uci_falso.NOME}\n")
        outcome = alive_within(lambda: service.move(board, level, 1), 20)
        assert outcome is not None and "error" not in outcome
        assert outcome["value"][0] in board.legal_moves
    finally:
        mode_file.write_text(f"{uci_falso.BOM}\n{uci_falso.NOME}\n")
        clean_up(mode_file)
        service.shutdown()
        clean_up(mode_file)
    assert processes_of(mode_file) == []


def test_rota_do_robo_com_motor_mudo_responde_503_engine_failed_e_a_seguinte_200(tmp_path):
    binary, mode_file = uci_falso.install(tmp_path / "bin", uci_falso.MUDO)
    app = create_app(make_settings(tmp_path, stockfish_path=binary))
    body = CORPO | {"level": 1000}
    try:
        with TestClient(app) as client:
            started = time.monotonic()
            first = client.post("/api/bot/move", json=body)
            assert first.status_code == 503 and first.json()["error"]["code"] == "engine_failed"
            assert time.monotonic() - started < 10
            mode_file.write_text(f"{uci_falso.BOM}\n{uci_falso.NOME}\n")
            second = client.post("/api/bot/move", json=body)
            assert second.status_code == 200, second.text
    finally:
        clean_up(mode_file)
    assert processes_of(mode_file) == []
