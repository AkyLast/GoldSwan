import logging
import re
import sys
import time

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.models import GameAnalysis
from app.main import create_app
from tests.motor_support import E4_FEN, wait_until
from tests.puzzle_support import seed_game

FAKE_ENGINE = '''#!{python}
import sys

import chess


def position(command):
    words = command.split()
    moves = words[words.index("moves") + 1:] if "moves" in words else []
    board = chess.Board() if words[1] == "startpos" else chess.Board(" ".join(words[2:8]))
    for uci in moves:
        board.push_uci(uci)
    return board


board = chess.Board()
multipv = 1
for raw in sys.stdin:
    command = raw.strip()
    if command == "uci":
        print("id name MotorFalso")
        print("option name Threads type spin default 1 min 1 max 64")
        print("option name Hash type spin default 16 min 1 max 1024")
        print("option name MultiPV type spin default 1 min 1 max 500")
        print("uciok", flush=True)
    elif command == "isready":
        print("readyok", flush=True)
    elif command.startswith("setoption name MultiPV value"):
        multipv = int(command.split()[-1])
    elif command.startswith("position"):
        board = position(command)
    elif command.startswith("go"):
        words = command.split()
        depth = words[words.index("depth") + 1]
        legal = [move.uci() for move in board.legal_moves]
        for rank, move in enumerate(legal[:multipv], start=1):
            print(f"info depth {{depth}} multipv {{rank}} score cp {{50 - rank}} pv {{move}}")
        print({bestmove}, flush=True)
    elif command == "quit":
        break
'''
BESTMOVE = {"lance": '"bestmove a1a8"', "ponder": 'f"bestmove {legal[0]} ponder a1a8"'}
BOARD = re.compile(r"(?:[pnbrqkPNBRQK1-8]+/){7}")
UCIS = ["e2e4", "e7e5", "g1f3", "b8c6"]
LIMIT = 15.0


@pytest.fixture(params=list(BESTMOVE))
def kind(request) -> str:
    return request.param


def build(tmp_path, caplog, kind):
    path = tmp_path / "motor_falso"
    path.write_text(FAKE_ENGINE.format(python=sys.executable, bestmove=BESTMOVE[kind]))
    path.chmod(0o755)
    app = create_app(
        Settings(
            username="alice", database_url=f"sqlite:///{tmp_path / 'app.db'}", stockfish_path=str(path),
            analysis_depth=4, analysis_mode="fast", puzzle_depth=4, puzzle_verify_depth=4, engine_deep_depth=12,
        )
    )
    caplog.set_level(logging.INFO)
    return app


def logged(caplog) -> str:
    formatter = logging.Formatter("%(levelname)s %(name)s: %(message)s")
    records = [r for when in ("setup", "call") for r in caplog.get_records(when) if r.name != "httpx"]
    return "\n".join(formatter.format(record) for record in records)


def check(caplog, kind, *expected: str) -> None:
    text = logged(caplog)
    assert not BOARD.search(text), text
    for piece in expected if kind == "lance" else ("Engine sent invalid ponder move", "IllegalMoveError"):
        assert piece in text, text


def test_analise_em_lote(tmp_path, caplog, kind):
    app = build(tmp_path, caplog, kind)
    game_id = seed_game(app, UCIS, analysis=None)
    with TestClient(app) as client:
        started = time.monotonic()
        assert client.post("/api/analysis").status_code == 202
        assert app.state.analysis_manager.wait(timeout=LIMIT)
        assert time.monotonic() - started < LIMIT
        progress = client.get("/api/analysis").json()["progress"]
    with app.state.session_factory() as session:
        error = session.get(GameAnalysis, game_id).error
    if kind == "lance":
        assert progress["games_failed"] == 1 and error == "o motor falhou: EngineError"
    else:
        assert progress["games_done"] == 1 and error is None
    check(caplog, kind, f"Motor falhou na partida {game_id} (tentativa 2), EngineError: EngineError")


def test_geracao_de_puzzles(tmp_path, caplog, kind):
    app = build(tmp_path, caplog, kind)
    game_id = seed_game(app, UCIS, losses={3: 55.0}, best={3: "d2d4"})
    with TestClient(app) as client:
        generation = lambda: client.get("/api/puzzles").json()["generation"]
        wait_until(lambda: generation()["state"] != "running", LIMIT, "a geração de puzzles não terminou")
        final = generation()
    assert (final["state"], final["pending"]) == (("failed", 1) if kind == "lance" else ("idle", 0))
    check(caplog, kind, f"O motor falhou duas vezes na partida {game_id}: pulada", "EngineCrashed: EngineError")


def test_motor_interativo(tmp_path, caplog, kind):
    app = build(tmp_path, caplog, kind)
    with TestClient(app) as client:
        started = time.monotonic()
        response = client.get("/api/engine/eval", params={"fen": E4_FEN})
        assert time.monotonic() - started < LIMIT
    if kind == "lance":
        assert response.status_code == 503 and response.json()["error"]["code"] == "engine_failed"
    else:
        assert response.status_code == 200 and response.json()["status"] == "ready"
    assert not BOARD.search(response.text) or kind == "ponder"
    check(caplog, kind, "O motor interativo caiu (tentativa 2): EngineError")


def test_analise_profunda(tmp_path, caplog, kind):
    app = build(tmp_path, caplog, kind)
    with TestClient(app) as client:
        view = client.post("/api/analysis/deep", json={"fen": E4_FEN}).json()
        wait_until(
            lambda: client.get(f"/api/analysis/deep/{view['id']}").json()["status"] not in ("queued", "running"),
            LIMIT, "a análise profunda não terminou",
        )
        final = client.get(f"/api/analysis/deep/{view['id']}").json()
    if kind == "lance":
        assert final["status"] == "failed" and final["error"]["code"] == "engine_failed"
    else:
        assert final["status"] == "done"
    check(caplog, kind, "O motor da análise profunda caiu (tentativa 2): EngineError")
