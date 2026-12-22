import asyncio
import concurrent.futures
from datetime import UTC, datetime

import chess
import chess.engine
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db.models import GameAnalysis
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.stockfish import EngineCrashed, EngineNotFound, StockfishEngine, StopFlag
from tests import uci_falso
from tests.conftest import make_pgn, make_raw_game
from tests.motor_support import make_service, make_settings, wait_until

START = chess.STARTING_FEN
E2E4 = [chess.Move.from_uci("e2e4")]
CHAMADAS = {
    "evaluate": lambda engine: engine.evaluate(chess.Board()),
    "evaluate_lines": lambda engine: engine.evaluate_lines(chess.Board(), 2),
    "evaluate_moves": lambda engine: engine.evaluate_moves(chess.Board(), E2E4, 8),
    "search": lambda engine: engine.search(chess.Board(), 8, 1, 2.0, StopFlag()),
    "deep_search": lambda engine: engine.deep_search(chess.Board(), 8, 1, 2.0, StopFlag(), lambda lines: None),
}
ALVOS_DO_PYTHON_CHESS = {
    "evaluate": "analyse",
    "evaluate_lines": "analyse",
    "evaluate_moves": "analyse",
    "play_limited": "play",
    "search": "analysis",
    "deep_search": "analysis",
}
CHAMADAS_COM_PLAY = {**CHAMADAS, "play_limited": lambda engine: engine.play_limited(chess.Board(), 1500, 0.1)}


def process_alive(pid):
    try:
        return open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def refuses_with(error):
    def refuse(*_args, **_kwargs):
        raise error

    return refuse


@pytest.fixture
def morre_na_preparacao(tmp_path):
    return uci_falso.install(tmp_path / "bin", uci_falso.BOM)


@pytest.mark.parametrize("nome", list(CHAMADAS))
def test_motor_que_morre_antes_de_a_busca_comecar_vira_engine_crashed(morre_na_preparacao, nome):
    binary, mode_file = morre_na_preparacao
    engine = StockfishEngine(binary, 8)
    mode_file.write_text(f"{uci_falso.MORRE_EM}isready\n{uci_falso.NOME}\n")
    try:
        with pytest.raises(EngineCrashed):
            CHAMADAS[nome](engine)
    finally:
        engine.close()


@pytest.mark.parametrize("nome", list(CHAMADAS_COM_PLAY))
def test_cancelamento_de_future_do_python_chess_vira_engine_crashed(morre_na_preparacao, monkeypatch, nome):
    binary, _ = morre_na_preparacao
    engine = StockfishEngine(binary, 8)
    monkeypatch.setattr(engine._engine, ALVOS_DO_PYTHON_CHESS[nome], refuses_with(concurrent.futures.CancelledError()))
    try:
        with pytest.raises(EngineCrashed) as caught:
            CHAMADAS_COM_PLAY[nome](engine)
    finally:
        monkeypatch.undo()
        engine.close()
    assert "CancelledError" in str(caught.value)


@pytest.mark.parametrize("nome", list(CHAMADAS_COM_PLAY))
def test_cancelamento_legitimo_da_tarefa_continua_propagando(morre_na_preparacao, monkeypatch, nome):
    binary, _ = morre_na_preparacao
    engine = StockfishEngine(binary, 8)
    monkeypatch.setattr(engine._engine, ALVOS_DO_PYTHON_CHESS[nome], refuses_with(asyncio.CancelledError()))
    try:
        with pytest.raises(asyncio.CancelledError):
            CHAMADAS_COM_PLAY[nome](engine)
    finally:
        monkeypatch.undo()
        engine.close()


def test_as_duas_classes_de_cancelamento_nao_se_confundem():
    assert concurrent.futures.CancelledError is not asyncio.CancelledError
    assert not issubclass(asyncio.CancelledError, concurrent.futures.CancelledError)
    assert not issubclass(concurrent.futures.CancelledError, asyncio.CancelledError)


def test_cancelamento_no_configure_da_abertura_vira_engine_not_found(morre_na_preparacao, monkeypatch):
    binary, _ = morre_na_preparacao
    monkeypatch.setattr(chess.engine.SimpleEngine, "configure", refuses_with(concurrent.futures.CancelledError()))
    with pytest.raises(EngineNotFound):
        StockfishEngine(binary, 8)


def test_cancelamento_ao_fechar_nao_escapa_e_o_processo_acaba(morre_na_preparacao, monkeypatch):
    binary, _ = morre_na_preparacao
    engine = StockfishEngine(binary, 8)
    pid = engine._pid()
    monkeypatch.setattr(engine._engine, "quit", refuses_with(concurrent.futures.CancelledError()))
    engine.close()
    monkeypatch.undo()
    wait_until(lambda: not process_alive(pid), 5, "o processo ficou vivo")


@pytest.fixture
def morre_uma_vez(tmp_path):
    return uci_falso.install(tmp_path / "bin", f"{uci_falso.MORRE_UMA_VEZ_EM}isready")


def test_motor_ao_vivo_recomeca_depois_de_uma_morte_antes_da_busca(tmp_path, morre_uma_vez):
    binary, _ = morre_uma_vez
    service, _, _ = make_service(tmp_path, lambda: StockfishEngine(binary, 8), probe=False)
    try:
        assert service.evaluate(START, 8, 1, wait=20).source == "engine"
        assert service.status().restarts == 1
    finally:
        service.shutdown(timeout=5)


def test_robo_nivel_1000_responde_200_depois_de_uma_morte_antes_da_busca(tmp_path, morre_uma_vez):
    binary, _ = morre_uma_vez
    app = create_app(make_settings(tmp_path, stockfish_path=binary))
    with TestClient(app) as client:
        response = client.post("/api/bot/move", json={"level": 1000, "moves": [], "color": "white"})
    assert response.status_code == 200, response.text


def test_fila_de_tres_partidas_completa_depois_de_uma_morte_antes_da_busca(tmp_path, morre_uma_vez):
    binary, _ = morre_uma_vez
    jogos = {
        "queda-1": "1. e4 e5 2. Nf3 Nc6 1-0",
        "queda-2": "1. d4 d5 2. c4 e6 1-0",
        "queda-3": "1. e4 c5 2. Nf3 d6 1-0",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(200, json={"archives": ["https://api.chess.com/pub/player/bob/games/2026/12"]})
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(200, json={"games": [
                make_raw_game(
                    uuid=uuid, white="alice", black="bob", white_result="win", black_result="resigned",
                    pgn=make_pgn(moves=moves, result="1-0"),
                )
                for uuid, moves in jogos.items()
            ]})
        return httpx.Response(404)

    app = create_app(
        Settings(
            username="bob", database_url=f"sqlite:///{tmp_path / 'fila.db'}", stockfish_path=binary,
            analysis_depth=4, analysis_workers=1,
        ),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None),
        clock=lambda: datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
    )
    with TestClient(app) as client:
        client.post("/api/sync")
        assert app.state.sync_manager.wait(timeout=60)
        assert client.post("/api/analysis").status_code == 202
        assert app.state.analysis_manager.wait(timeout=60)
        status = client.get("/api/analysis").json()
    assert status["progress"]["games_failed"] == 0 and status["state"] != "failed"
    with app.state.session_factory() as session:
        gravadas = list(session.scalars(select(GameAnalysis.status)))
    assert gravadas == ["done"] * 3
