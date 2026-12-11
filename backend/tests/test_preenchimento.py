"""Etapa 4: preenchimento do índice em segundo plano e migração 0003."""

import logging
import threading
import time
from datetime import datetime
from pathlib import Path

import chess
import httpx
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update

from app.config import Settings
from app.db.database import create_db_engine
from app.db.models import Game, GameAnalysis, GamePosition, Move
from app.main import create_app
from app.services import preenchimento
from app.services.aberturas import get_theory
from app.services.chesscom import ChessComClient
from app.services.classificador import Evaluation
from app.services.indice import INDEX_VERSION
from app.services.stockfish import PositionResult
from tests.conftest import make_pgn, make_raw_game
from tests.classificacao_support import FullModeMixin

BACKEND_DIR = Path(__file__).resolve().parents[1]
PGN = make_pgn(moves="1. d4 d5 2. Bf4 Nf6 3. e3 e6 1-0")
OLD_GAME = text(
    "INSERT INTO games (username, uuid, url, end_time, color, opponent, result, result_detail,"
    " rated, time_class, time_control, eco, opening_name, opening_family, pgn, raw_json)"
    " VALUES ('alice', :uuid, 'u', '2026-12-01 12:00:00.000000', 'white', 'bob', 'win', 'win',"
    " 1, 'rapid', '600', 'D00', 'Nome antigo', 'Familia antiga', :pgn, '{}')"
)


def database_at(tmp_path, revision: str, games: int):
    """Banco numa versão antiga do esquema, com partidas inseridas em SQL puro."""
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_db_engine(url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)
        for number in range(games):
            connection.execute(OLD_GAME, {"uuid": f"g{number}", "pgn": PGN})
    return url, engine, config


def count(app, model) -> int:
    with app.state.session_factory() as session:
        return session.scalar(select(func.count()).select_from(model))


def pending(app) -> int:
    with app.state.session_factory() as session:
        return session.scalar(
            select(func.count()).select_from(Game).where(Game.index_version != INDEX_VERSION)
        )


def test_migration_0002_with_data_to_0003_then_fill(tmp_path):
    url, engine, config = database_at(tmp_path, "0002", games=3)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO game_analyses VALUES (1, 'done', NULL, 'SF', 12, '2026-12-08 12:00:00')"
        ))
        connection.execute(text(
            "INSERT INTO moves (game_id, ply, move_number, color, san, uci, fen_before,"
            " eval_before_cp, eval_after_cp, phase, win_chance_loss)"
            " VALUES (1, 3, 2, 'white', 'Bf4', 'c1f4', 'rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2', 0, 0, 'opening', 0)"
        ))

    app = create_app(Settings(username="alice", database_url=url))  # migra para a 0003
    assert (count(app, Game), count(app, GameAnalysis), count(app, Move)) == (3, 1, 1)
    assert pending(app) == 3  # a migração não preenche: isso é trabalho do segundo plano
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.check(config)  # modelos batem com as migrações

    with TestClient(app) as client:
        app.state.index_manager.wait(30)
        assert pending(app) == 0
        node = client.get("/api/openings/position?color=white&line=d2d4,d7d5").json()
        assert node["index"] == {"state": "idle", "total_games": 3, "pending_games": 0}
        assert node["moves"][0]["games"] == 3
        assert node["moves"][0]["analyzed_games"] == 1
        game = client.get("/api/games/1").json()["game"]
        assert game["opening_family"] == "London System"  # nome antigo substituído


def test_downgrade_to_0002_and_back(tmp_path):
    url, engine, config = database_at(tmp_path, "head", games=0)
    for step, revision in ((command.downgrade, "0002"), (command.upgrade, "head")):
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            step(config, revision)
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.check(config)


def test_partial_results_while_pending(tmp_path):
    url, _, _ = database_at(tmp_path, "0002", games=2)
    app = create_app(Settings(username="alice", database_url=url))
    client = TestClient(app)  # sem "with": o preenchimento não começa
    body = client.get("/api/openings/ranking?color=white").json()
    assert body["openings"] == []  # nomes antigos não entram no ranking
    assert body["index"] == {"state": "idle", "total_games": 2, "pending_games": 2}


def test_stop_in_the_middle_resumes_and_redo_is_idempotent(tmp_path, monkeypatch):
    url, _, _ = database_at(tmp_path, "0002", games=25)
    app = create_app(Settings(username="alice", database_url=url))
    manager = app.state.index_manager
    monkeypatch.setattr(preenchimento, "BATCH", 10)

    original = preenchimento.index_pgn
    calls = []

    def stop_at_13th(pgn):
        calls.append(1)
        if len(calls) == 13:
            manager._stop.set()  # como se o app desligasse no meio do 2º lote
        return original(pgn)

    monkeypatch.setattr(preenchimento, "index_pgn", stop_at_13th)
    manager.start()
    manager.wait(30)
    assert pending(app) == 12  # 13 calculadas e gravadas

    monkeypatch.setattr(preenchimento, "index_pgn", original)
    manager.start()  # a próxima subida continua de onde parou
    manager.wait(30)
    assert pending(app) == 0
    rows = count(app, GamePosition)
    assert rows == 25 * 7  # 6 lances + posição final

    # Nova versão do índice (ou refazer): nada duplica.
    with app.state.session_factory.begin() as session:
        session.execute(update(Game).values(index_version=0))
    manager.start()
    manager.wait(30)
    assert (pending(app), count(app, GamePosition)) == (0, rows)


def test_failure_sets_state_and_is_retried_on_next_start(tmp_path, monkeypatch):
    url, _, _ = database_at(tmp_path, "0002", games=1)
    app = create_app(Settings(username="alice", database_url=url))
    original = preenchimento.index_pgn

    def broken(_pgn):
        raise RuntimeError("falhou")

    monkeypatch.setattr(preenchimento, "index_pgn", broken)
    with TestClient(app) as client:
        app.state.index_manager.wait(30)
        assert client.get("/api/openings/index").json()["index"] == {
            "state": "failed", "total_games": 1, "pending_games": 1
        }
        monkeypatch.setattr(preenchimento, "index_pgn", original)
        app.state.index_manager.start()
        app.state.index_manager.wait(30)
        assert client.get("/api/openings/index").json()["index"]["state"] == "idle"
        assert pending(app) == 0


def test_startup_and_shutdown_do_not_wait_for_the_fill(tmp_path, monkeypatch):
    url, _, _ = database_at(tmp_path, "0002", games=300)
    original = preenchimento.index_pgn

    calls = []

    def slow(pgn):
        calls.append(1)
        time.sleep(0.05)  # 300 partidas levariam 15 s
        return original(pgn)

    monkeypatch.setattr(preenchimento, "index_pgn", slow)
    get_theory()  # a carga da base não entra nas medidas
    app = create_app(Settings(username="alice", database_url=url))
    started = time.monotonic()
    with TestClient(app) as client:
        assert client.get("/api/openings/index").json()["index"]["state"] == "running"
        startup = time.monotonic() - started
        deadline = time.monotonic() + 10
        while len(calls) < 5 and time.monotonic() < deadline:  # esperar algum progresso
            time.sleep(0.01)
        stopping = time.monotonic()
    shutdown = time.monotonic() - stopping
    assert startup < 5  # bem menos que os 15 s do preenchimento
    assert shutdown < preenchimento.SHUTDOWN_TIMEOUT
    assert 0 < pending(app) < 300  # o que foi calculado ficou gravado


class FakeEngine(FullModeMixin):
    name = "Falso"

    def new_game(self):
        pass

    def evaluate(self, board: chess.Board) -> PositionResult:
        return PositionResult(Evaluation(cp=10), next(iter(board.legal_moves)))

    def close(self):
        pass


def test_fill_runs_together_with_sync_and_analysis(tmp_path, monkeypatch, caplog):
    url, _, _ = database_at(tmp_path, "0002", games=600)
    monkeypatch.setattr(preenchimento, "BATCH", 5)  # muitas transações, mais disputa
    months = [f"2026-{number:02d}" for number in range(1, 7)]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(200, json={"archives": [
                f"https://api.chess.com/pub/player/alice/games/{m[:4]}/{m[5:]}" for m in months
            ]})
        month = request.url.path[-7:].replace("/", "-")
        games = [make_raw_game(uuid=f"{month}-{i}", pgn=PGN) for i in range(40)]
        return httpx.Response(200, json={"games": games})

    app = create_app(
        Settings(username="alice", database_url=url),
        client_factory=lambda: ChessComClient(
            transport=httpx.MockTransport(handler), sleep=lambda _: None
        ),
        engine_factory=FakeEngine,
    )
    errors = []
    with caplog.at_level(logging.WARNING), TestClient(app) as client:
        assert client.post("/api/analysis?limit=200").status_code == 202
        assert client.post("/api/sync").status_code == 202

        def mark_and_read():  # escritas e leituras da API enquanto isso
            for _ in range(40):
                for response in (
                    client.put("/api/repertoire", json={"color": "white", "line": [], "move": "d2d4"}),
                    client.get("/api/openings/position?color=white"),
                    client.get("/api/repertoire/deviations?color=white"),
                ):
                    if response.status_code != 200:
                        errors.append(response.text)

        reader = threading.Thread(target=mark_and_read)
        reader.start()
        reader.join(60)
        app.state.sync_manager.wait(60)
        app.state.analysis_manager.wait(60)
        app.state.index_manager.wait(60)

        assert errors == []
        assert client.get("/api/sync").json()["state"] == "completed"
        assert client.get("/api/analysis").json()["progress"] == {
            "games_total": 200, "games_done": 200, "games_failed": 0
        }
        assert client.get("/api/openings/index").json()["index"] == {
            "state": "idle", "total_games": 840, "pending_games": 0
        }
    assert count(app, GamePosition) == 840 * 7
    assert "database is locked" not in caplog.text
