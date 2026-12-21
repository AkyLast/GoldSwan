from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient

from tests.conftest import build_test_app, make_pgn, make_raw_game, run_sync_and_wait


def _ts(year: int, month: int, day: int, hour: int = 12, minute: int = 0, second: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, second, tzinfo=UTC).timestamp())


def test_empty_database_and_unconfigured_user_stats(tmp_path):
    app_no_user = build_test_app(tmp_path / "nouser", username=None)
    with TestClient(app_no_user) as client:
        for path in ("/api/stats/summary", "/api/stats/openings"):
            res = client.get(path)
            assert res.status_code == 409
            assert res.json()["error"]["code"] == "user_not_configured"

    app_empty = build_test_app(tmp_path / "empty", username="alice")
    with TestClient(app_empty) as client:
        summary = client.get("/api/stats/summary")
        assert summary.status_code == 200
        assert summary.json() == {
            "total": 0,
            "wins": 0,
            "draws": 0,
            "losses": 0,
            "score": None,
            "most_played_opening": None,
            "by_color": {
                "white": {
                    "total": 0,
                    "wins": 0,
                    "draws": 0,
                    "losses": 0,
                    "score": None,
                    "most_played_opening": None,
                },
                "black": {
                    "total": 0,
                    "wins": 0,
                    "draws": 0,
                    "losses": 0,
                    "score": None,
                    "most_played_opening": None,
                },
            },
            "first_game_at": None,
            "last_game_at": None,
            "by_time_class": [],
            "accuracy": {
                "average": None,
                "games": 0,
                "recent": None,
                "recent_games": 0,
                "previous": None,
                "previous_games": 0,
                "delta": None,
                "delta_state": "no_recent",
            },
        }

        openings = client.get("/api/stats/openings")
        assert openings.status_code == 200
        assert openings.json() == {"openings": []}


def test_stats_sums_filters_group_by_and_eco_mode(tmp_path):
    games = [
        # White, Italian Game (Giuoco Piano), C50, rapid, win, 2026-12-01 00:00:00
        make_raw_game(
            uuid="g1",
            white="Alice",
            black="opp1",
            white_result="win",
            black_result="resigned",
            time_class="rapid",
            end_time=_ts(2026, 12, 1, 0, 0, 0),
            pgn=make_pgn(
                eco="C50",
                eco_url="https://www.chess.com/openings/Italian-Game-Giuoco-Piano",
                moves="1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 1-0",
            ),
        ),
        # White, Italian Game (Two Knights), C55, rapid, draw, 2026-12-05 23:59:59
        make_raw_game(
            uuid="g2",
            white="alice",
            black="opp2",
            white_result="stalemate",
            black_result="stalemate",
            time_class="rapid",
            end_time=_ts(2026, 12, 5, 23, 59, 59),
            pgn=make_pgn(
                eco="C55",
                eco_url="https://www.chess.com/openings/Italian-Game-Two-Knights-Defense",
                moves="1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 1-0",
            ),
        ),
        # White, Italian Game (Giuoco Piano), C50, blitz, loss, 2026-11-30 23:59:59 (before from=2026-12-01)
        make_raw_game(
            uuid="g3",
            white="alice",
            black="opp3",
            white_result="timeout",
            black_result="win",
            time_class="blitz",
            end_time=_ts(2026, 11, 30, 23, 59, 59),
            pgn=make_pgn(
                eco="C50",
                eco_url="https://www.chess.com/openings/Italian-Game-Giuoco-Piano",
                moves="1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 1-0",
            ),
        ),
        # Black, French Defense, no ECO header, rapid, win, 2026-12-02
        make_raw_game(
            uuid="g4",
            white="opp4",
            black="ALICE",
            white_result="checkmated",
            black_result="win",
            time_class="rapid",
            end_time=_ts(2026, 12, 2, 15, 0, 0),
            pgn=make_pgn(
                eco=None,
                eco_url="https://www.chess.com/openings/French-Defense-Advance-Variation",
                moves="1. e4 e6 2. d4 d5 3. e5 1-0",
            ),
        ),
        # Black, Caro-Kann Defense, B12, bullet, loss, 2026-12-06 00:00:00 (after to=2026-12-05)
        make_raw_game(
            uuid="g5",
            white="opp5",
            black="alice",
            white_result="win",
            black_result="abandoned",
            time_class="bullet",
            end_time=_ts(2026, 12, 6, 0, 0, 0),
            pgn=make_pgn(
                eco="B12",
                eco_url="https://www.chess.com/openings/Caro-Kann-Defense",
                moves="1. e4 c6 2. d4 d5 1-0",
            ),
        ),
        # Black, Desconhecida (sem lances), rapid, draw, 2026-12-03
        make_raw_game(
            uuid="g6",
            white="opp6",
            black="alice",
            white_result="50move",
            black_result="50move",
            time_class="rapid",
            end_time=_ts(2026, 12, 3, 10, 0, 0),
            pgn=make_pgn(eco="A00", eco_url=None, moves=""),
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200, json={"archives": ["https://api.chess.com/pub/player/alice/games/2026/12"]}
            )
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(200, json={"games": games})
        return httpx.Response(404)

    app = build_test_app(tmp_path, username="Alice", handler=handler)
    with TestClient(app) as client:
        run_sync_and_wait(client)

        # Resumo geral: 6 partidas -> 2V, 2E, 2D -> score = 3/6 = 0.5
        summary = client.get("/api/stats/summary").json()
        assert summary["total"] == 6
        assert summary["wins"] == 2
        assert summary["draws"] == 2
        assert summary["losses"] == 2
        assert summary["score"] == 0.5
        assert summary["most_played_opening"] == {"name": "Italian Game", "games": 3}
        assert summary["by_color"]["white"] == {
            "total": 3,
            "wins": 1,
            "draws": 1,
            "losses": 1,
            "score": 0.5,
            "most_played_opening": {"name": "Italian Game", "games": 3},
        }
        # Pretas: 1V, 1E, 1D -> score 0.5; empate em aberturas (1 cada): ordem alfabética escolhe Caro-Kann Defense
        assert summary["by_color"]["black"] == {
            "total": 3,
            "wins": 1,
            "draws": 1,
            "losses": 1,
            "score": 0.5,
            "most_played_opening": {"name": "Caro-Kann Defense", "games": 1},
        }
        assert summary["total"] == summary["by_color"]["white"]["total"] + summary["by_color"]["black"]["total"]

        # Filtro inclusivo de data (2026-12-01 até 2026-12-05) + time_class=rapid
        filtered_summary = client.get(
            "/api/stats/summary?from=2026-12-01&to=2026-12-05&time_class=rapid"
        ).json()
        # Inclui g1 (W, win), g2 (W, draw), g4 (B, win), g6 (B, draw) => 4 partidas, 2V 2E 0D, score 0.75
        assert filtered_summary["total"] == 4
        assert filtered_summary["wins"] == 2
        assert filtered_summary["draws"] == 2
        assert filtered_summary["losses"] == 0
        assert filtered_summary["score"] == 0.75

        # Openings por família: Italian Game aparece com C50 (2x C50 vs 1x C55)
        openings_family = client.get("/api/stats/openings?group_by=family").json()["openings"]
        assert openings_family[0] == {
            "name": "Italian Game",
            "eco": "C50",
            "color": "white",
            "games": 3,
            "wins": 1,
            "draws": 1,
            "losses": 1,
            "score": 0.5,
            "accuracy": None,
            "theory_until_move": 3,
        }
        unknown_row = next(r for r in openings_family if r["name"] == "Desconhecida")
        assert unknown_row["eco"] is None

        # Openings por variação + filtro de cor + min_games + limit
        openings_var = client.get(
            "/api/stats/openings?color=white&group_by=variation&min_games=2&limit=1"
        ).json()["openings"]
        assert openings_var == [
            {
                "name": "Italian Game: Giuoco Piano",
                "eco": "C50",
                "color": "white",
                "games": 2,
                "wins": 1,
                "draws": 0,
                "losses": 1,
                "score": 0.5,
                "accuracy": None,
                "theory_until_move": 3,
            }
        ]

        # Filtro sem partidas -> 200 vazio
        empty_filter = client.get("/api/stats/summary?time_class=daily").json()
        assert empty_filter["total"] == 0
        assert empty_filter["score"] is None
        assert client.get("/api/stats/openings?time_class=daily").json() == {"openings": []}


def test_unknown_opening_excluded_from_most_played_and_can_be_null_with_games(tmp_path):
    games = [
        # 2 partidas de pretas com abertura Desconhecida + 1 de pretas com Sicilian Defense
        make_raw_game(
            uuid="unk-1",
            white="opp1",
            black="alice",
            white_result="resigned",
            black_result="win",
            time_class="rapid",
            pgn=make_pgn(eco="A00", eco_url=None, moves=""),
        ),
        make_raw_game(
            uuid="unk-2",
            white="opp2",
            black="alice",
            white_result="win",
            black_result="checkmated",
            time_class="rapid",
            pgn=make_pgn(eco=None, eco_url=None, moves=""),
        ),
        make_raw_game(
            uuid="sic-1",
            white="opp3",
            black="alice",
            white_result="resigned",
            black_result="win",
            time_class="rapid",
            pgn=make_pgn(eco="B20", eco_url="https://www.chess.com/openings/Sicilian-Defense"),
        ),
        # 1 partida de brancas exclusivamente Desconhecida
        make_raw_game(
            uuid="unk-w1",
            white="alice",
            black="opp4",
            white_result="win",
            black_result="timeout",
            time_class="blitz",
            pgn=make_pgn(eco=None, eco_url=None, moves=""),
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200, json={"archives": ["https://api.chess.com/pub/player/alice/games/2026/12"]}
            )
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(200, json={"games": games})
        return httpx.Response(404)

    app = build_test_app(tmp_path, username="alice", handler=handler)
    with TestClient(app) as client:
        run_sync_and_wait(client)

        # Geral e pretas: Desconhecida (2x) NÃO ganha de Sicilian Defense (1x)
        summary = client.get("/api/stats/summary").json()
        assert summary["total"] == 4
        assert summary["most_played_opening"] == {"name": "Sicilian Defense", "games": 1}
        assert summary["by_color"]["black"]["most_played_opening"] == {
            "name": "Sicilian Defense",
            "games": 1,
        }
        # Brancas: só há Desconhecida -> total > 0, mas most_played_opening é null
        assert summary["by_color"]["white"]["total"] == 1
        assert summary["by_color"]["white"]["most_played_opening"] is None

        # Filtrando só blitz (apenas Desconhecida): total=1 e most_played_opening=null no topo também
        blitz = client.get("/api/stats/summary?time_class=blitz").json()
        assert blitz["total"] == 1
        assert blitz["wins"] == 1
        assert blitz["score"] == 1.0
        assert blitz["most_played_opening"] is None

        # Mas /api/stats/openings continua listando Desconhecida
        openings = client.get("/api/stats/openings").json()["openings"]
        assert any(row["name"] == "Desconhecida" and row["eco"] is None for row in openings)


def test_http_error_format_across_404_405_422(tmp_path):
    app = build_test_app(tmp_path, username="alice")
    with TestClient(app) as client:
        r_404 = client.get("/api/rota-inexistente")
        assert r_404.status_code == 404
        assert r_404.json()["error"]["code"] == "not_found"
        assert r_404.json()["error"]["message"]

        r_405 = client.delete("/api/health")
        assert r_405.status_code == 405
        assert r_405.json()["error"]["code"] == "method_not_allowed"

        invalid_queries = [
            "/api/stats/summary?from=2026-12-10&to=2026-12-01",
            "/api/stats/summary?from=2026-13-45",
            "/api/stats/summary?time_class=classical",
            "/api/stats/openings?color=green",
            "/api/stats/openings?min_games=0",
            "/api/stats/openings?limit=501",
            "/api/stats/openings?group_by=other",
        ]
        for path in invalid_queries:
            res = client.get(path)
            assert res.status_code == 422, path
            body = res.json()
            assert set(body.keys()) == {"error"}
            assert body["error"]["code"] == "invalid_parameter"
            assert isinstance(body["error"]["message"], str) and body["error"]["message"]
