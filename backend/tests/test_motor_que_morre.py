import logging
import time
from datetime import UTC, datetime

import chess
import chess.engine
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db.models import GameAnalysis
from app.logging_setup import FEN_PATTERN, configure_logging
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.motor_interativo import EngineFailed
from app.services.stockfish import EngineCrashed, StockfishEngine
from tests import uci_falso
from tests.conftest import make_pgn, make_raw_game
from tests.motor_support import E4_FEN, MIDDLE_FEN, make_service, make_settings

START = chess.STARTING_FEN


@pytest.fixture(autouse=True)
def quiet_fen_filter():
    configure_logging()


@pytest.fixture
def morre(tmp_path):
    return uci_falso.install(tmp_path / "bin", uci_falso.MORRE_NO_POSITION)


def test_motor_que_morre_numa_posicao_vira_engine_crashed_sem_a_fen_no_texto_nem_no_log(morre, caplog):
    binary, _ = morre
    engine = StockfishEngine(binary, 8)
    try:
        with caplog.at_level(logging.DEBUG), pytest.raises(EngineCrashed) as caught:
            engine.evaluate(chess.Board(MIDDLE_FEN))
    finally:
        engine.close()
    assert FEN_PATTERN.search(str(caught.value)) is None
    assert FEN_PATTERN.search(caplog.text) is None


def test_texto_de_erro_do_python_chess_com_fen_passa_pelo_filtro(tmp_path, monkeypatch):
    binary, _ = uci_falso.install(tmp_path / "bin")
    engine = StockfishEngine(binary, 8)

    def analyse(*_args, **_kwargs):
        raise chess.engine.EngineError(f"engine says no to {MIDDLE_FEN}")

    monkeypatch.setattr(engine._engine, "analyse", analyse)
    try:
        for call in (
            lambda: engine.evaluate(chess.Board()),
            lambda: engine.evaluate_lines(chess.Board(), 2),
            lambda: engine.evaluate_moves(chess.Board(), [chess.Move.from_uci("e2e4")], 8),
        ):
            with pytest.raises(EngineCrashed) as caught:
                call()
            assert FEN_PATTERN.search(str(caught.value)) is None and "engine says no" in str(caught.value)
    finally:
        engine.close()


def test_duas_mortes_seguidas_viram_engine_failed_e_o_pedido_seguinte_com_motor_bom_funciona(tmp_path, morre, caplog):
    binary, mode_file = morre
    service, _, _ = make_service(tmp_path, lambda: StockfishEngine(binary, 8), probe=False)
    try:
        with caplog.at_level(logging.DEBUG), pytest.raises(EngineFailed) as caught:
            service.evaluate(MIDDLE_FEN, 8, 1, wait=20)
        assert FEN_PATTERN.search(str(caught.value)) is None
        assert service.status().restarts == 1
        mode_file.write_text(f"{uci_falso.BOM}\n{uci_falso.NOME}\n")
        assert service.evaluate(START, 8, 1, wait=20).source == "engine"
    finally:
        service.shutdown(timeout=5)
    assert FEN_PATTERN.search(caplog.text) is None


def test_rota_do_motor_responde_503_engine_failed_sem_a_fen(tmp_path, morre, caplog):
    binary, _ = morre
    app = create_app(make_settings(tmp_path, stockfish_path=binary))
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        response = client.get("/api/engine/eval", params={"fen": MIDDLE_FEN})
        status = client.get("/api/engine/status").json()["interactive"]
    assert response.status_code == 503 and response.json()["error"]["code"] == "engine_failed"
    assert FEN_PATTERN.search(response.text) is None and FEN_PATTERN.search(caplog.text) is None
    assert status["restarts"] == 1 and status["last_error"]["code"] == "engine_failed"


def test_motor_mudo_e_morto_pela_vigia_e_vira_engine_failed(tmp_path):
    binary, _ = uci_falso.install(tmp_path / "bin", uci_falso.MUDO)
    service, _, _ = make_service(
        tmp_path, lambda: StockfishEngine(binary, 8), probe=False, time_limit=0.3, kill_grace=0.3
    )
    started = time.monotonic()
    try:
        with pytest.raises(EngineFailed):
            service.evaluate(E4_FEN, 8, 1, wait=20)
        assert time.monotonic() - started < 15
        assert service.status().restarts == 1
    finally:
        service.shutdown(timeout=5)


def test_robo_com_motor_que_morre_responde_503_engine_failed(tmp_path, morre):
    binary, _ = morre
    app = create_app(make_settings(tmp_path, stockfish_path=binary))
    with TestClient(app) as client:
        response = client.post("/api/bot/move", json={"level": 2000, "moves": [], "color": "white", "start_fen": MIDDLE_FEN})
    assert response.status_code == 503 and response.json()["error"]["code"] == "engine_failed"
    assert FEN_PATTERN.search(response.text) is None


def test_fila_de_analise_com_motor_que_morre_grava_erro_sem_fen_e_o_log_tambem_nao_tem(tmp_path, morre, caplog):
    binary, _ = morre
    pgn = make_pgn(moves="1. e4 e5 2. Nf3 Nc6 1-0", result="1-0")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(200, json={"archives": ["https://api.chess.com/pub/player/bob/games/2026/12"]})
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(200, json={"games": [make_raw_game(
                uuid="morre-1", white="alice", black="bob", white_result="win", black_result="resigned", pgn=pgn
            )]})
        return httpx.Response(404)

    app = create_app(
        Settings(
            username="bob", database_url=f"sqlite:///{tmp_path / 'fila.db'}", stockfish_path=binary,
            analysis_depth=4, analysis_workers=1,
        ),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None),
        clock=lambda: datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
    )
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        client.post("/api/sync")
        assert app.state.sync_manager.wait(timeout=60)
        assert client.post("/api/analysis").status_code == 202
        assert app.state.analysis_manager.wait(timeout=60)
        status = client.get("/api/analysis").json()
    assert status["progress"]["games_failed"] == 1
    with app.state.session_factory() as session:
        errors = list(session.scalars(select(GameAnalysis.error)))
    assert len(errors) == 1 and errors[0].startswith("o motor falhou:")
    assert FEN_PATTERN.search(errors[0]) is None and FEN_PATTERN.search(caplog.text) is None
