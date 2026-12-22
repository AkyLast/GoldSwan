import logging
from datetime import UTC, datetime

import chess
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db.models import GameAnalysis
from app.logging_setup import FEN_PATTERN, configure_logging
from app.main import create_app
from app.services.analise import read_pgn
from app.services.chesscom import ChessComClient
from tests import uci_falso
from tests.conftest import make_pgn, make_raw_game
from tests.test_stockfish_real import STOCKFISH_BIN

BOARD = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -"
MOVES = "1. e4 e5 2. Nf3 Nc6 1-0"
ABSURDOS = {"halfmove": f"{BOARD} 40000 1", "fullmove": f"{BOARD} 0 200000", "os dois": f"{BOARD} 65535 999999"}


@pytest.fixture(autouse=True)
def quiet_fen_filter():
    configure_logging()


@pytest.mark.parametrize("fen", list(ABSURDOS.values()), ids=list(ABSURDOS))
def test_read_pgn_zera_os_contadores_quando_o_inicio_e_o_padrao(fen):
    board, moves, readable = read_pgn(make_pgn(fen=fen, moves=MOVES))
    assert readable and len(moves) == 4
    assert (board.halfmove_clock, board.fullmove_number) == (0, 1)
    assert board.fen() == chess.STARTING_FEN


def test_read_pgn_sem_cabecalho_fen_continua_igual():
    board, moves, readable = read_pgn(make_pgn(moves=MOVES))
    assert readable and board.fen() == chess.STARTING_FEN and len(moves) == 4


def test_read_pgn_nao_mexe_nos_contadores_de_posicao_que_nao_e_a_inicial():
    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 17 40"
    board, _, readable = read_pgn(make_pgn(fen=fen, moves="1. e4 Kd7 1-0"))
    assert readable and board.fen() == fen


def games_app(tmp_path, binary, pgns):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(200, json={"archives": ["https://api.chess.com/pub/player/bob/games/2026/12"]})
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(200, json={"games": [
                make_raw_game(
                    uuid=f"absurdo-{index}", white="alice", black="bob", white_result="win", black_result="resigned",
                    pgn=pgn, end_time=1_765_000_000 + index,
                )
                for index, pgn in enumerate(pgns)
            ]})
        return httpx.Response(404)

    return create_app(
        Settings(
            username="bob", database_url=f"sqlite:///{tmp_path / 'absurdo.db'}", stockfish_path=binary,
            analysis_depth=4, analysis_workers=1,
        ),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None),
        clock=lambda: datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
    )


def analyse_and_export(app):
    with TestClient(app) as client:
        client.post("/api/sync")
        assert app.state.sync_manager.wait(timeout=60)
        assert client.post("/api/analysis").status_code == 202
        assert app.state.analysis_manager.wait(timeout=120)
        exported = client.get("/api/export/games.pgn").text
    with app.state.session_factory() as session:
        rows = list(session.execute(select(GameAnalysis.status, GameAnalysis.error)))
    return rows, exported


def test_partida_com_contadores_absurdos_e_analisada_sem_quebrar_o_motor_e_o_pgn_exportado_nao_muda(tmp_path, caplog):
    binary, _ = uci_falso.install(tmp_path / "bin")
    pgns = [make_pgn(fen=fen, moves=MOVES) for fen in ABSURDOS.values()]
    app = games_app(tmp_path, binary, pgns)
    with caplog.at_level(logging.DEBUG):
        rows, exported = analyse_and_export(app)
    assert rows == [("done", None)] * 3
    for pgn in pgns:
        assert pgn.strip() in exported
    assert FEN_PATTERN.search(caplog.text) is None


@pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não encontrado no ambiente")
def test_partida_com_contadores_absurdos_e_analisada_com_o_motor_real(tmp_path):
    pgns = [make_pgn(fen=fen, moves=MOVES) for fen in ABSURDOS.values()]
    app = games_app(tmp_path, STOCKFISH_BIN, pgns)
    rows, exported = analyse_and_export(app)
    assert rows == [("done", None)] * 3
    assert all(pgn.strip() in exported for pgn in pgns)
