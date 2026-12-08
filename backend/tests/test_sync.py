from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import ArchiveMonth, Game
from tests.conftest import build_test_app, make_raw_game, run_sync_and_wait


def test_health_and_sync_without_configured_user(tmp_path):
    app = build_test_app(tmp_path, username=None)
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "username": None}

        sync_get = client.get("/api/sync")
        assert sync_get.status_code == 200
        assert sync_get.json() == {
            "state": "idle",
            "started_at": None,
            "finished_at": None,
            "progress": None,
            "error": None,
            "last_success_at": None,
        }

        sync_post = client.post("/api/sync")
        assert sync_post.status_code == 409
        body = sync_post.json()
        assert body["error"]["code"] == "user_not_configured"
        assert isinstance(body["error"]["message"], str) and body["error"]["message"]


def test_first_sync_incremental_closed_months_and_deduplication(tmp_path):
    requested_paths: list[str] = []
    seen_user_agents: set[str] = set()
    december_games = [
        make_raw_game(uuid="dec-1", white="Alice_Chess"),
        make_raw_game(uuid="dec-2", white="Alice_Chess", rated=False),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        seen_user_agents.add(request.headers.get("User-Agent", ""))
        if request.url.path == "/pub/player/alice_chess/games/archives":
            return httpx.Response(
                200,
                json={
                    "archives": [
                        "https://api.chess.com/pub/player/alice_chess/games/2026/10",
                        "https://api.chess.com/pub/player/alice_chess/games/2026/12",
                    ]
                },
            )
        if request.url.path == "/pub/player/alice_chess/games/2026/10":
            return httpx.Response(
                200,
                json={
                    "games": [
                        make_raw_game(uuid="oct-1", white="Alice_Chess"),
                        # Duplicata no mesmo mês + variante ignorada + erro de dados incompletos
                        make_raw_game(uuid="oct-1", white="Alice_Chess"),
                        make_raw_game(uuid="oct-960", rules="chess960", white="Alice_Chess"),
                        {"rules": "chess", "pgn": '[White "Alice_Chess"]\n\n1. e4 e5', "white": {"username": "other"}, "black": {"username": "other2"}},
                    ]
                },
            )
        if request.url.path == "/pub/player/alice_chess/games/2026/12":
            return httpx.Response(200, json={"games": december_games})
        return httpx.Response(404)

    app = build_test_app(
        tmp_path,
        username="Alice_Chess",
        handler=handler,
        now=datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC),
    )
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "username": "Alice_Chess"}

        start_res = run_sync_and_wait(client)
        assert start_res.status_code == 202
        start_body = start_res.json()
        assert start_body["state"] == "running"
        assert start_body["error"] is None

        done = client.get("/api/sync").json()
        assert done["state"] == "completed"
        assert done["error"] is None
        assert done["started_at"] is not None
        assert done["finished_at"] is not None
        assert done["last_success_at"] is not None
        assert done["progress"] == {
            "months_total": 2,
            "months_done": 2,
            "current_month": None,
            "games_added": 3,
            "games_ignored": 2,
        }
        assert any("GoldFish" in ua for ua in seen_user_agents)

        # Segunda execução incremental: mês fechado (2026-10) NÃO é rebaixado; 2026-12 é rebaixado
        requested_paths.clear()
        december_games.append(make_raw_game(uuid="dec-3", white="Alice_Chess"))
        second_res = run_sync_and_wait(client)
        assert second_res.status_code == 202

        done2 = client.get("/api/sync").json()
        assert done2["state"] == "completed"
        assert done2["progress"] == {
            "months_total": 1,
            "months_done": 1,
            "current_month": None,
            "games_added": 1,
            "games_ignored": 0,
        }
        assert "/pub/player/alice_chess/games/2026/10" not in requested_paths
        assert "/pub/player/alice_chess/games/2026/12" in requested_paths


def test_month_closed_only_one_day_after_ending(tmp_path):
    current_now = [datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200,
                json={"archives": ["https://api.chess.com/pub/player/alice/games/2026/11"]},
            )
        if request.url.path.endswith("/2026/11"):
            return httpx.Response(200, json={"games": [make_raw_game(uuid="nov-1")]})
        return httpx.Response(404)

    app = build_test_app(tmp_path, handler=handler, now=lambda: current_now[0])
    with TestClient(app) as client:
        # Em 2026-12-01, 2026-11 ainda NÃO está fechado (folga de 1 dia)
        run_sync_and_wait(client)
        with app.state.session_factory() as session:
            nov = session.get(ArchiveMonth, ("alice", "2026-11"))
            assert nov is not None and nov.complete is False

        # Em 2026-12-02, 2026-11 passa a ficar fechado ao sincronizar
        current_now[0] = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)
        run_sync_and_wait(client)
        with app.state.session_factory() as session:
            nov = session.get(ArchiveMonth, ("alice", "2026-11"))
            assert nov is not None and nov.complete is True


def test_sync_429_retry_success_and_rate_limited_failure(tmp_path):
    sleep_calls: list[float] = []
    attempts = {"count": 0}

    def retry_then_ok(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            attempts["count"] += 1
            if attempts["count"] <= 2:
                return httpx.Response(429, headers={"Retry-After": "3"})
            return httpx.Response(200, json={"archives": []})
        return httpx.Response(404)

    app = build_test_app(tmp_path, handler=retry_then_ok, sleep_calls=sleep_calls)
    with TestClient(app) as client:
        run_sync_and_wait(client)
        status = client.get("/api/sync").json()
        assert status["state"] == "completed"
        assert sleep_calls == [3, 3]

    # Agora sempre 429 -> rate_limited após esgotar tentativas
    sleep_calls_fail: list[float] = []

    def always_429(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "999"})  # capado em MAX_WAIT (120)

    app_fail = build_test_app(tmp_path / "fail", handler=always_429, sleep_calls=sleep_calls_fail)
    with TestClient(app_fail) as client:
        run_sync_and_wait(client)
        status = client.get("/api/sync").json()
        assert status["state"] == "failed"
        assert status["error"]["code"] == "rate_limited"
        assert status["last_success_at"] is None
        assert sleep_calls_fail == [120, 120, 120]


def test_sync_user_not_found_and_network_unavailable(tmp_path):
    app_404 = build_test_app(tmp_path / "u404", handler=lambda _r: httpx.Response(404))
    with TestClient(app_404) as client:
        run_sync_and_wait(client)
        status = client.get("/api/sync").json()
        assert status["state"] == "failed"
        assert status["error"]["code"] == "user_not_found"
        assert status["last_success_at"] is None

    def network_down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    app_net = build_test_app(tmp_path / "net", handler=network_down)
    with TestClient(app_net) as client:
        run_sync_and_wait(client)
        status = client.get("/api/sync").json()
        assert status["state"] == "failed"
        assert status["error"]["code"] == "chesscom_unavailable"


def test_sync_failure_mid_run_persists_progress_and_resumes(tmp_path):
    fail_second_month = {"active": True}
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200,
                json={
                    "archives": [
                        "https://api.chess.com/pub/player/alice/games/2026/09",
                        "https://api.chess.com/pub/player/alice/games/2026/10",
                    ]
                },
            )
        if request.url.path.endswith("/2026/09"):
            return httpx.Response(200, json={"games": [make_raw_game(uuid="sep-1")]})
        if request.url.path.endswith("/2026/10"):
            if fail_second_month["active"]:
                raise httpx.ReadTimeout("timeout", request=request)
            return httpx.Response(200, json={"games": [make_raw_game(uuid="oct-1")]})
        return httpx.Response(404)

    app = build_test_app(tmp_path, handler=handler)
    with TestClient(app) as client:
        run_sync_and_wait(client)
        failed = client.get("/api/sync").json()
        assert failed["state"] == "failed"
        assert failed["error"]["code"] == "chesscom_unavailable"
        assert failed["progress"] == {
            "months_total": 2,
            "months_done": 1,
            "current_month": None,
            "games_added": 1,
            "games_ignored": 0,
        }
        assert failed["last_success_at"] is None

        # Mês 2026-09 ficou salvo no banco
        with app.state.session_factory() as session:
            saved_uuids = list(session.scalars(select(Game.uuid)))
            assert saved_uuids == ["sep-1"]

        # Retomada: só baixa 2026-10 e conclui
        requested.clear()
        fail_second_month["active"] = False
        run_sync_and_wait(client)
        resumed = client.get("/api/sync").json()
        assert resumed["state"] == "completed"
        assert resumed["error"] is None
        assert resumed["last_success_at"] is not None
        assert resumed["progress"] == {
            "months_total": 1,
            "months_done": 1,
            "current_month": None,
            "games_added": 1,
            "games_ignored": 0,
        }
        assert "/pub/player/alice/games/2026/09" not in requested
        assert "/pub/player/alice/games/2026/10" in requested


def test_concurrent_sync_returns_409_sync_in_progress(tmp_path):
    import threading

    entered = threading.Event()
    release = threading.Event()

    def slow_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            entered.set()
            release.wait(timeout=5)
            return httpx.Response(200, json={"archives": []})
        return httpx.Response(404)

    app = build_test_app(tmp_path, handler=slow_handler)
    with TestClient(app) as client:
        first = client.post("/api/sync")
        assert first.status_code == 202
        assert entered.wait(timeout=2)

        second = client.post("/api/sync")
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "sync_in_progress"

        release.set()
        app.state.sync_manager.wait(timeout=5)
        assert client.get("/api/sync").json()["state"] == "completed"


def test_bad_month_skipped_others_saved_remains_open_and_retries_next_sync(tmp_path):
    fail_bad_months = {"active": True}
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200,
                json={
                    "archives": [
                        "https://api.chess.com/pub/player/alice/games/2026/09",
                        "https://api.chess.com/pub/player/alice/games/2026/10",
                        "https://api.chess.com/pub/player/alice/games/2026/11",
                        "https://api.chess.com/pub/player/alice/games/2026/12",
                    ]
                },
            )
        if request.url.path.endswith("/2026/09"):
            return httpx.Response(200, json={"games": [make_raw_game(uuid="sep-1")]})
        if request.url.path.endswith("/2026/10"):
            if fail_bad_months["active"]:
                return httpx.Response(500)
            return httpx.Response(200, json={"games": [make_raw_game(uuid="oct-1")]})
        if request.url.path.endswith("/2026/11"):
            if fail_bad_months["active"]:
                return httpx.Response(200, content=b"{invalid-json")
            return httpx.Response(200, json={"games": [make_raw_game(uuid="nov-1")]})
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(200, json={"games": [make_raw_game(uuid="dec-1")]})
        return httpx.Response(404)

    app = build_test_app(
        tmp_path,
        handler=handler,
        now=datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC),
    )
    with TestClient(app) as client:
        run_sync_and_wait(client)
        status = client.get("/api/sync").json()
        assert status["state"] == "failed"
        assert status["error"]["code"] == "chesscom_unavailable"
        assert "2026-10" in status["error"]["message"]
        assert "2026-11" in status["error"]["message"]
        assert status["last_success_at"] is None
        assert status["progress"] == {
            "months_total": 4,
            "months_done": 2,
            "current_month": None,
            "games_added": 2,
            "games_ignored": 0,
        }

        with app.state.session_factory() as session:
            assert set(session.scalars(select(Game.uuid))) == {"sep-1", "dec-1"}
            assert session.get(ArchiveMonth, ("alice", "2026-09")) is not None
            assert session.get(ArchiveMonth, ("alice", "2026-10")) is None
            assert session.get(ArchiveMonth, ("alice", "2026-11")) is None
            assert session.get(ArchiveMonth, ("alice", "2026-12")) is not None

        # Nova sync tenta os meses que ficaram abertos (10, 11 e 12), sem rebaixar o 09 fechado
        requested.clear()
        fail_bad_months["active"] = False
        run_sync_and_wait(client)
        resumed = client.get("/api/sync").json()
        assert resumed["state"] == "completed"
        assert resumed["error"] is None
        assert resumed["last_success_at"] is not None
        assert resumed["progress"] == {
            "months_total": 3,
            "months_done": 3,
            "current_month": None,
            "games_added": 2,
            "games_ignored": 0,
        }
        assert "/pub/player/alice/games/2026/09" not in requested
        assert "/pub/player/alice/games/2026/10" in requested
        assert "/pub/player/alice/games/2026/11" in requested


def test_network_error_and_429_abort_sync_without_fetching_subsequent_months(tmp_path):
    requested_net: list[str] = []

    def net_fail_handler(request: httpx.Request) -> httpx.Response:
        requested_net.append(request.url.path)
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200,
                json={
                    "archives": [
                        "https://api.chess.com/pub/player/alice/games/2026/09",
                        "https://api.chess.com/pub/player/alice/games/2026/10",
                    ]
                },
            )
        if request.url.path.endswith("/2026/09"):
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(200, json={"games": [make_raw_game(uuid="oct-1")]})

    app_net = build_test_app(tmp_path / "net_abort", handler=net_fail_handler)
    with TestClient(app_net) as client:
        run_sync_and_wait(client)
        st = client.get("/api/sync").json()
        assert st["state"] == "failed"
        assert st["error"]["code"] == "chesscom_unavailable"
        assert "/pub/player/alice/games/2026/10" not in requested_net

    requested_429: list[str] = []

    def rate_limit_handler(request: httpx.Request) -> httpx.Response:
        requested_429.append(request.url.path)
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200,
                json={
                    "archives": [
                        "https://api.chess.com/pub/player/alice/games/2026/09",
                        "https://api.chess.com/pub/player/alice/games/2026/10",
                    ]
                },
            )
        if request.url.path.endswith("/2026/09"):
            return httpx.Response(429)
        return httpx.Response(200, json={"games": [make_raw_game(uuid="oct-1")]})

    app_429 = build_test_app(tmp_path / "r429_abort", handler=rate_limit_handler)
    with TestClient(app_429) as client:
        run_sync_and_wait(client)
        st = client.get("/api/sync").json()
        assert st["state"] == "failed"
        assert st["error"]["code"] == "rate_limited"
        assert "/pub/player/alice/games/2026/10" not in requested_429
