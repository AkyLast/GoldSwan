"""Etapa 8: fila de análise, geração de puzzles e motor interativo juntos (motores falsos, sem Stockfish)."""

import logging
import threading
import time
from datetime import UTC, datetime

import chess
import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.classificador import Evaluation
from app.services.stockfish import PositionResult
from tests.conftest import make_pgn, make_raw_game
from tests.motor_support import E4_FEN, FakeEngines, wait_until
from tests.puzzle_support import FakeLineEngine
from tests.test_analise_e_fila import FakeEngine

GAME_MOVES = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 1-0"


def build(tmp_path, count: int, analysis_engine, interactive: FakeEngines, **settings):
    base = int(datetime(2026, 12, 1, 12, 0, tzinfo=UTC).timestamp())
    games = [make_raw_game(uuid=f"c{i}", end_time=base + i, pgn=make_pgn(moves=GAME_MOVES)) for i in range(count)]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(200, json={"archives": ["https://api.chess.com/pub/player/alice/games/2026/12"]})
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(200, json={"games": games})
        return httpx.Response(404)

    return create_app(
        Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'conv.db'}", analysis_depth=8,
                 analysis_workers=2, **settings),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None),
        clock=lambda: datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
        engine_factory=lambda: analysis_engine(),
        puzzle_engine_factory=lambda: FakeLineEngine(),
        interactive_engine_factory=interactive,
    )


def eval_until_ready(client, **params):
    deadline = time.monotonic() + 120
    while True:
        body = client.get("/api/engine/eval", params={**params, "wait_ms": 5000}).json()
        if body["status"] == "ready" or time.monotonic() > deadline:
            return body


def test_eval_responde_na_hora_com_a_fila_de_analise_travada_no_motor(tmp_path):
    """O critério central do spec: o interativo não espera a fila (motores e filas são separados)."""
    gate = threading.Event()
    entered = threading.Semaphore(0)

    def stuck(board: chess.Board) -> PositionResult:
        entered.release()
        gate.wait()
        return PositionResult(Evaluation(cp=10), next(iter(board.legal_moves), None))

    interactive = FakeEngines()
    app = build(tmp_path, 6, lambda: FakeEngine(stuck), interactive)
    try:
        with TestClient(app) as client:
            client.post("/api/sync")
            assert app.state.sync_manager.wait(timeout=120), "a sincronização não terminou"
            assert client.post("/api/analysis?limit=6").status_code == 202
            assert entered.acquire(timeout=120) and entered.acquire(timeout=120), "os 2 motores da fila não ficaram ocupados"
            body = eval_until_ready(client, fen=E4_FEN, depth=14, multipv=3)
            assert body["status"] == "ready" and body["source"] == "engine"
            assert not gate.is_set()
            status = client.get("/api/engine/status").json()
            assert status["batch"]["analysis"] == "running" and status["interactive"]["state"] == "idle"
            assert client.get("/api/analysis").json()["state"] == "running"
            gate.set()
            assert app.state.analysis_manager.wait(timeout=120), "a análise não terminou"
            assert client.get("/api/analysis").json()["progress"]["games_done"] == 6
    finally:
        gate.set()


def test_estresse_gravando_no_banco_ao_mesmo_tempo_sem_erro_de_banco_travado(tmp_path, caplog):
    """Análise (2 threads) + geração de puzzles + 24 consultas ao interativo (2 motores), todos gravando."""
    caplog.set_level(logging.WARNING)
    interactive = FakeEngines()
    interactive.delay = 0.01
    app = build(tmp_path, 30, FakeEngine, interactive, engine_interactive_workers=2)
    failures = []
    with TestClient(app) as client:
        client.post("/api/sync")
        assert app.state.sync_manager.wait(timeout=120), "a sincronização não terminou"
        assert client.post("/api/analysis?limit=30").status_code == 202

        def ask(i: int) -> None:
            board = chess.Board()
            for step in range(i % 10):
                board.push(sorted(board.legal_moves, key=lambda m: m.uci())[(i + step) % 5])
            for depth in (8, 10):
                body = eval_until_ready(client, fen=board.fen(), depth=depth, multipv=2)
                if body["status"] != "ready":
                    failures.append(body)

        threads = [threading.Thread(target=ask, args=(i,)) for i in range(24)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert app.state.analysis_manager.wait(timeout=120), "a análise não terminou"
        assert app.state.puzzle_manager.wait(timeout=120), "a geração de puzzles não terminou"
        analysis = client.get("/api/analysis").json()
        assert analysis["progress"] == {"games_total": 30, "games_done": 30, "games_failed": 0}
        assert failures == []
        status = client.get("/api/engine/status").json()
        assert status["interactive"]["last_error"] is None and status["interactive"]["busy"] == 0
        assert status["cache"]["rows"] > 0
    problems = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert not [text for text in problems if "locked" in text or "OperationalError" in text], problems
    assert interactive.alive == 0
    assert interactive.max_running <= 2
