import threading
from datetime import UTC, datetime

import chess
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db.models import Game, GameAnalysis, Move
from app.main import create_app
from app.services.analise import evaluate_position
from app.services.chesscom import ChessComClient
from app.services.classificador import Evaluation
from app.services.stockfish import EngineCrashed, EngineNotFound, PositionResult
from tests.conftest import make_pgn, make_raw_game
from tests.classificacao_support import FullModeMixin


class FakeEngine(FullModeMixin):
    name = "FakeStockfish 1.0"

    def __init__(self, evaluator=None):
        self._evaluator = evaluator
        self.closed = False
        self.new_game_calls = 0

    def new_game(self) -> None:
        self.new_game_calls += 1

    def evaluate(self, board: chess.Board) -> PositionResult:
        if self._evaluator is not None:
            return self._evaluator(board)
        best = next(iter(board.legal_moves), None)
        return PositionResult(Evaluation(cp=20), best)

    def close(self) -> None:
        self.closed = True


def _seed_games(tmp_path, games: list[dict], *, username: str = "alice", engine_factory=None, workers: int = 1):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200, json={"archives": [f"https://api.chess.com/pub/player/{username.lower()}/games/2026/12"]}
            )
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(200, json={"games": games})
        return httpx.Response(404)

    app = create_app(
        Settings(
            username=username,
            database_url=f"sqlite:///{tmp_path / 'analysis.db'}",
            analysis_depth=8,
            analysis_workers=workers,
        ),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None),
        clock=lambda: datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
        engine_factory=engine_factory or FakeEngine,
    )
    with TestClient(app) as client:
        client.post("/api/sync")
        app.state.sync_manager.wait(timeout=5)
    return app


def test_evaluate_position_skips_engine_on_terminal_positions():
    called = {"count": 0}

    def fail_if_called(_board):
        called["count"] += 1
        return PositionResult(Evaluation(cp=0), None)

    engine = FakeEngine(fail_if_called)

    # Xeque-mate (mate do louco): mate=0 sem chamar o motor
    mate_board = chess.Board()
    for uci in ("f2f3", "e7e5", "g2g4", "d8h4"):
        mate_board.push_uci(uci)
    res_mate = evaluate_position(mate_board, engine)
    assert res_mate == PositionResult(Evaluation(mate=0), None)

    # Material insuficiente (K vs K): cp=0 sem chamar o motor
    insuff_board = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    res_insuff = evaluate_position(insuff_board, engine)
    assert res_insuff == PositionResult(Evaluation(cp=0), None)
    assert called["count"] == 0


def test_analysis_order_limit_time_class_and_resume(tmp_path):
    evaluated_first_moves: list[str] = []

    def evaluator(board: chess.Board) -> PositionResult:
        if board.ply() == 0:
            pass
        elif board.ply() == 1:
            evaluated_first_moves.append(board.move_stack[0].uci())
        best = next(iter(board.legal_moves), None)
        return PositionResult(Evaluation(cp=15), best)

    ts_base = int(datetime(2026, 12, 1, 12, 0, tzinfo=UTC).timestamp())
    games = [
        # Mais antiga (e2e4), rapid
        make_raw_game(
            uuid="old-rapid",
            end_time=ts_base + 100,
            time_class="rapid",
            pgn=make_pgn(moves="1. e4 e5 1-0"),
        ),
        # Meio (d2d4), blitz
        make_raw_game(
            uuid="mid-blitz",
            end_time=ts_base + 200,
            time_class="blitz",
            pgn=make_pgn(moves="1. d4 d5 1-0"),
        ),
        # Mais recente (c2c4), rapid
        make_raw_game(
            uuid="new-rapid",
            end_time=ts_base + 300,
            time_class="rapid",
            pgn=make_pgn(moves="1. c4 c5 1-0"),
        ),
    ]
    app = _seed_games(tmp_path, games, engine_factory=lambda: FakeEngine(evaluator))

    with TestClient(app) as client:
        st0 = client.get("/api/analysis").json()
        assert st0["state"] == "idle"
        assert st0["pending_games"] == 3
        assert st0["engine"] == {"available": True, "version": "FakeStockfish 1.0", "depth": 8}

        # limit=1 e time_class=rapid -> analisa só a rapid mais recente (c2c4)
        res = client.post("/api/analysis?limit=1&time_class=rapid")
        assert res.status_code == 202
        app.state.analysis_manager.wait(timeout=5)

        st1 = client.get("/api/analysis").json()
        assert st1["state"] == "completed"
        assert st1["progress"] == {"games_total": 1, "games_done": 1, "games_failed": 0}
        assert st1["pending_games"] == 2
        assert evaluated_first_moves == ["c2c4"]

        # Retomada sem time_class -> analisa as 2 restantes (mid-blitz e old-rapid), sem repetir new-rapid
        evaluated_first_moves.clear()
        client.post("/api/analysis?limit=10")
        app.state.analysis_manager.wait(timeout=5)

        st2 = client.get("/api/analysis").json()
        assert st2["progress"] == {"games_total": 2, "games_done": 2, "games_failed": 0}
        assert st2["pending_games"] == 0
        assert evaluated_first_moves == ["d2d4", "e2e4"]


def test_analysis_stop_and_409_conflict(tmp_path):
    entered_second = threading.Event()
    release_second = threading.Event()
    call_num = {"n": 0}

    def slow_eval(board: chess.Board) -> PositionResult:
        call_num["n"] += 1
        # Trava na segunda partida (depois que a primeira já terminou)
        if call_num["n"] > 4:
            entered_second.set()
            release_second.wait(timeout=5)
        best = next(iter(board.legal_moves), None)
        return PositionResult(Evaluation(cp=10), best)

    ts_base = int(datetime(2026, 12, 1, 12, 0, tzinfo=UTC).timestamp())
    games = [
        make_raw_game(uuid="g1", end_time=ts_base + 200, pgn=make_pgn(moves="1. e4 e5 1-0")),
        make_raw_game(uuid="g2", end_time=ts_base + 100, pgn=make_pgn(moves="1. d4 d5 1-0")),
    ]
    app = _seed_games(tmp_path, games, engine_factory=lambda: FakeEngine(slow_eval))

    with TestClient(app) as client:
        # Stop quando idle não dá erro
        idle_stop = client.post("/api/analysis/stop")
        assert idle_stop.status_code == 200
        assert idle_stop.json()["state"] == "idle"

        start_res = client.post("/api/analysis")
        assert start_res.status_code == 202
        assert entered_second.wait(timeout=3)

        # POST durante execução -> 409 analysis_in_progress
        conflict = client.post("/api/analysis")
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "analysis_in_progress"

        # Stop -> estado vira stopping; ao soltar o motor, vira stopped preservando g1 e descartando g2
        stop_res = client.post("/api/analysis/stop")
        assert stop_res.status_code == 200
        assert stop_res.json()["state"] == "stopping"

        # 409 também vale enquanto stopping
        conflict_stopping = client.post("/api/analysis")
        assert conflict_stopping.status_code == 409
        assert conflict_stopping.json()["error"]["code"] == "analysis_in_progress"

        release_second.set()
        app.state.analysis_manager.wait(timeout=5)

        stopped = client.get("/api/analysis").json()
        assert stopped["state"] == "stopped"
        assert stopped["progress"] == {"games_total": 2, "games_done": 1, "games_failed": 0}
        assert stopped["pending_games"] == 1

        with app.state.session_factory() as session:
            done_ids = session.scalars(select(GameAnalysis.game_id)).all()
            assert len(done_ids) == 1
            moves = session.scalars(select(Move)).all()
            assert len(moves) == 2


def test_analysis_single_game_failure_and_retry_failed(tmp_path):
    # PGN com lance ilegal falha isoladamente; partida válida conclui; retry_failed reprocessa a falha
    bad_pgn = make_pgn(moves="1. Qh5#? invalidmove 1-0")
    good_pgn = make_pgn(moves="1. e4 e5 1-0")
    ts_base = int(datetime(2026, 12, 1, 12, 0, tzinfo=UTC).timestamp())
    games = [
        make_raw_game(uuid="bad-game", end_time=ts_base + 200, pgn=bad_pgn),
        make_raw_game(uuid="good-game", end_time=ts_base + 100, pgn=good_pgn),
    ]
    app = _seed_games(tmp_path, games)

    with TestClient(app) as client:
        client.post("/api/analysis")
        app.state.analysis_manager.wait(timeout=5)

        st = client.get("/api/analysis").json()
        assert st["state"] == "completed"
        assert st["progress"] == {"games_total": 2, "games_done": 1, "games_failed": 1}
        assert st["pending_games"] == 0

        # Sem retry_failed: 0 pendentes
        client.post("/api/analysis")
        app.state.analysis_manager.wait(timeout=5)
        assert client.get("/api/analysis").json()["progress"]["games_total"] == 0

        # Conserta PGN da partida no banco e roda com retry_failed=true
        with app.state.session_factory.begin() as session:
            bad = session.scalar(select(Game).where(Game.uuid == "bad-game"))
            bad.pgn = good_pgn

        client.post("/api/analysis?retry_failed=true")
        app.state.analysis_manager.wait(timeout=5)
        retried = client.get("/api/analysis").json()
        assert retried["state"] == "completed"
        assert retried["progress"] == {"games_total": 1, "games_done": 1, "games_failed": 0}


def test_analysis_engine_missing_503_and_consecutive_crashes_abort(tmp_path):
    def missing_factory():
        raise EngineNotFound("stockfish não encontrado")

    app_missing = _seed_games(
        tmp_path / "missing",
        [make_raw_game(uuid="g1", pgn=make_pgn(moves="1. e4 e5 1-0"))],
        engine_factory=missing_factory,
    )
    with TestClient(app_missing) as client:
        st = client.get("/api/analysis").json()
        assert st["engine"] == {"available": False, "version": None, "depth": 8}

        res = client.post("/api/analysis")
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "engine_not_found"

    # Motor que sempre cai depois do probe inicial -> 3 partidas seguidas falham e encerram com engine_failed
    probe_done = {"ready": False}

    def flaky_factory():
        if not probe_done["ready"]:
            probe_done["ready"] = True
            return FakeEngine()

        def crash(_board):
            raise EngineCrashed("died")

        return FakeEngine(crash)

    ts_base = int(datetime(2026, 12, 1, 12, 0, tzinfo=UTC).timestamp())
    four_games = [
        make_raw_game(uuid=f"g{i}", end_time=ts_base + i, pgn=make_pgn(moves="1. e4 e5 1-0"))
        for i in range(4)
    ]
    app_crash = _seed_games(tmp_path / "crash", four_games, engine_factory=flaky_factory)
    with TestClient(app_crash) as client:
        assert client.post("/api/analysis").status_code == 202
        app_crash.state.analysis_manager.wait(timeout=5)
        st = client.get("/api/analysis").json()
        assert st["state"] == "failed"
        assert st["error"]["code"] == "engine_failed"
        assert st["progress"]["games_failed"] == 3
        assert st["pending_games"] == 1
