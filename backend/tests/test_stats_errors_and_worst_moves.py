from datetime import UTC, datetime

import chess
import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.models import Game, GameAnalysis, Move
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.classificador import Evaluation
from app.services.stockfish import PositionResult
from tests.conftest import make_pgn, make_raw_game


def _ts(year: int, month: int, day: int, hour: int = 12) -> int:
    return int(datetime(year, month, day, hour, 0, tzinfo=UTC).timestamp())


def test_stats_errors_and_worst_moves_empty_and_validation(tmp_path):
    app_no_user = create_app(Settings(username=None, database_url=f"sqlite:///{tmp_path / 'no.db'}"))
    with TestClient(app_no_user) as client:
        for path in ("/api/stats/errors", "/api/stats/worst-moves", "/api/analysis"):
            if path == "/api/analysis":
                res = client.post(path)
            else:
                res = client.get(path)
            assert res.status_code == 409
            assert res.json()["error"]["code"] == "user_not_configured"

    app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'empty.db'}"))
    with TestClient(app) as client:
        err = client.get("/api/stats/errors")
        assert err.status_code == 200
        assert err.json() == {
            "total_games": 0,
            "analyzed_games": 0,
            "failed_games": 0,
            "thresholds": {"inaccuracy": 5.0, "mistake": 10.0, "blunder": 20.0},
            "overall": {
                "user_moves": 0,
                "inaccuracies": {"count": 0, "per_game": None},
                "mistakes": {"count": 0, "per_game": None},
                "blunders": {"count": 0, "per_game": None},
            },
            "by_phase": {
                phase: {
                    "user_moves": 0,
                    "inaccuracies": {"count": 0, "per_game": None},
                    "mistakes": {"count": 0, "per_game": None},
                    "blunders": {"count": 0, "per_game": None},
                }
                for phase in ("opening", "middlegame", "endgame")
            },
            "by_color": {
                color: {
                    "analyzed_games": 0,
                    "user_moves": 0,
                    "inaccuracies": {"count": 0, "per_game": None},
                    "mistakes": {"count": 0, "per_game": None},
                    "blunders": {"count": 0, "per_game": None},
                }
                for color in ("white", "black")
            },
        }

        worst = client.get("/api/stats/worst-moves")
        assert worst.status_code == 200
        assert worst.json() == {
            "thresholds": {"inaccuracy": 5.0, "mistake": 10.0, "blunder": 20.0},
            "moves": [],
        }

        for bad_url in (
            "/api/stats/errors?from=2026-12-10&to=2026-12-01",
            "/api/stats/worst-moves?phase=other",
            "/api/stats/worst-moves?classification=genius",
            "/api/stats/worst-moves?limit=0",
            "/api/stats/worst-moves?limit=201",
            "/api/analysis?limit=0",
            "/api/analysis?limit=10001",
        ):
            method = "POST" if bad_url.startswith("/api/analysis") else "GET"
            res = client.request(method, bad_url)
            assert res.status_code == 422, bad_url
            assert res.json()["error"]["code"] == "invalid_parameter"


def test_stats_errors_sums_per_game_filters_and_worst_moves_with_best_null(tmp_path):
    app = create_app(Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'stats.db'}"))

    with app.state.session_factory.begin() as session:
        g_white = Game(
            username="alice",
            uuid="gw",
            url="https://www.chess.com/game/live/1",
            end_time=datetime(2026, 12, 2, 10, 0),
            color="white",
            opponent="bob",
            user_rating=1500,
            opponent_rating=1500,
            result="win",
            result_detail="win",
            rated=True,
            time_class="rapid",
            time_control="600",
            eco="C50",
            eco_url=None,
            opening_name="Italian Game",
            opening_family="Italian Game",
            pgn=make_pgn(),
            raw_json="{}",
        )
        g_black = Game(
            username="alice",
            uuid="gb",
            url="https://www.chess.com/game/live/2",
            end_time=datetime(2026, 12, 5, 15, 0),
            color="black",
            opponent="carol",
            user_rating=1510,
            opponent_rating=1490,
            result="loss",
            result_detail="resigned",
            rated=True,
            time_class="rapid",
            time_control="600",
            eco="B20",
            eco_url=None,
            opening_name="Sicilian Defense",
            opening_family="Sicilian Defense",
            pgn=make_pgn(),
            raw_json="{}",
        )
        g_failed = Game(
            username="alice",
            uuid="gf",
            url="https://www.chess.com/game/live/3",
            end_time=datetime(2026, 12, 6, 15, 0),
            color="white",
            opponent="dan",
            user_rating=1500,
            opponent_rating=1500,
            result="loss",
            result_detail="timeout",
            rated=True,
            time_class="blitz",
            time_control="180",
            eco=None,
            eco_url=None,
            opening_name="Desconhecida",
            opening_family="Desconhecida",
            pgn=make_pgn(),
            raw_json="{}",
        )
        g_pending = Game(
            username="alice",
            uuid="gp",
            url="https://www.chess.com/game/live/4",
            end_time=datetime(2026, 12, 7, 15, 0),
            color="black",
            opponent="erin",
            user_rating=1500,
            opponent_rating=1500,
            result="draw",
            result_detail="agreed",
            rated=True,
            time_class="rapid",
            time_control="600",
            eco=None,
            eco_url=None,
            opening_name="Desconhecida",
            opening_family="Desconhecida",
            pgn=make_pgn(),
            raw_json="{}",
        )
        session.add_all([g_white, g_black, g_failed, g_pending])
        session.flush()

        now = datetime(2026, 12, 8, 12, 0)
        session.add_all(
            [
                GameAnalysis(game_id=g_white.id, status="done", error=None, engine_version="SF", depth=12, analyzed_at=now),
                GameAnalysis(game_id=g_black.id, status="done", error=None, engine_version="SF", depth=12, analyzed_at=now),
                GameAnalysis(game_id=g_failed.id, status="failed", error="bad pgn", engine_version="SF", depth=12, analyzed_at=now),
            ]
        )

        # Lances de g_white (usuário = white):
        # 1) white opening normal (loss=1.0)
        # 2) black opponent blunder (loss=30.0) -> NÃO deve entrar nos erros do usuário!
        # 3) white middlegame inaccuracy (loss=5.0)
        # 4) white endgame blunder com best=None (loss=25.0)
        # Lances de g_black (usuário = black):
        # 5) black opening mistake (loss=12.4)
        # 6) black middlegame blunder empatado em perda (loss=25.0, partida mais recente!)
        fen = chess.STARTING_FEN
        session.add_all(
            [
                Move(
                    game_id=g_white.id, ply=1, move_number=1, color="white", san="e4", uci="e2e4",
                    fen_before=fen, eval_before_cp=20, eval_after_cp=10, best_uci="d2d4", best_san="d4",
                    phase="opening", win_chance_loss=1.0,
                ),
                Move(
                    game_id=g_white.id, ply=2, move_number=1, color="black", san="f6", uci="f7f6",
                    fen_before=fen, eval_before_cp=10, eval_after_cp=900, best_uci="e7e5", best_san="e5",
                    phase="opening", win_chance_loss=30.0,
                ),
                Move(
                    game_id=g_white.id, ply=25, move_number=13, color="white", san="h3", uci="h2h3",
                    fen_before=fen, eval_before_cp=50, eval_after_cp=-10, best_uci="d2d4", best_san="d4",
                    phase="middlegame", win_chance_loss=5.0,
                ),
                Move(
                    game_id=g_white.id, ply=61, move_number=31, color="white", san="Kg2", uci="g1g2",
                    fen_before=fen, eval_before_cp=100, eval_after_cp=-300, best_uci=None, best_san=None,
                    phase="endgame", win_chance_loss=25.0,
                ),
                Move(
                    game_id=g_black.id, ply=2, move_number=1, color="black", san="b6", uci="b7b6",
                    fen_before=fen, eval_before_cp=0, eval_after_cp=140, best_uci="e7e5", best_san="e5",
                    phase="opening", win_chance_loss=12.4,
                ),
                Move(
                    game_id=g_black.id, ply=30, move_number=15, color="black", san="Qe7", uci="d8e7",
                    fen_before=fen, eval_before_cp=-100, eval_after_cp=300, best_uci="c7c5", best_san="c5",
                    phase="middlegame", win_chance_loss=25.0,
                ),
            ]
        )

    with TestClient(app) as client:
        # Geral: 4 partidas (2 done, 1 failed, 1 pending), 5 user_moves (1 inacc, 1 mistake, 2 blunders)
        err = client.get("/api/stats/errors").json()
        assert err["total_games"] == 4
        assert err["analyzed_games"] == 2
        assert err["failed_games"] == 1
        assert err["overall"] == {
            "user_moves": 5,
            "inaccuracies": {"count": 1, "per_game": 0.5},
            "mistakes": {"count": 1, "per_game": 0.5},
            "blunders": {"count": 2, "per_game": 1.0},
        }
        assert err["by_phase"]["opening"] == {
            "user_moves": 2,
            "inaccuracies": {"count": 0, "per_game": 0.0},
            "mistakes": {"count": 1, "per_game": 0.5},
            "blunders": {"count": 0, "per_game": 0.0},
        }
        assert err["by_phase"]["middlegame"] == {
            "user_moves": 2,
            "inaccuracies": {"count": 1, "per_game": 0.5},
            "mistakes": {"count": 0, "per_game": 0.0},
            "blunders": {"count": 1, "per_game": 0.5},
        }
        assert err["by_phase"]["endgame"] == {
            "user_moves": 1,
            "inaccuracies": {"count": 0, "per_game": 0.0},
            "mistakes": {"count": 0, "per_game": 0.0},
            "blunders": {"count": 1, "per_game": 0.5},
        }
        # Soma das fases = overall
        assert (
            sum(err["by_phase"][p]["user_moves"] for p in ("opening", "middlegame", "endgame"))
            == err["overall"]["user_moves"]
        )
        assert err["by_color"]["white"] == {
            "analyzed_games": 1,
            "user_moves": 3,
            "inaccuracies": {"count": 1, "per_game": 1.0},
            "mistakes": {"count": 0, "per_game": 0.0},
            "blunders": {"count": 1, "per_game": 1.0},
        }
        assert err["by_color"]["black"] == {
            "analyzed_games": 1,
            "user_moves": 2,
            "inaccuracies": {"count": 0, "per_game": 0.0},
            "mistakes": {"count": 1, "per_game": 1.0},
            "blunders": {"count": 1, "per_game": 1.0},
        }

        # Filtro time_class=blitz -> só g_failed (0 analisadas, 1 falhada)
        blitz_err = client.get("/api/stats/errors?time_class=blitz").json()
        assert blitz_err["total_games"] == 1
        assert blitz_err["analyzed_games"] == 0
        assert blitz_err["failed_games"] == 1
        assert blitz_err["overall"]["blunders"] == {"count": 0, "per_game": None}

        # worst-moves: 4 lances >= 5; empate 25.0 desempata pela partida mais recente (g_black antes de g_white)
        worst = client.get("/api/stats/worst-moves").json()
        assert len(worst["moves"]) == 4
        assert [m["played"]["san"] for m in worst["moves"]] == ["Qe7", "Kg2", "b6", "h3"]
        assert [m["classification"] for m in worst["moves"]] == [
            "blunder",
            "blunder",
            "mistake",
            "inaccuracy",
        ]
        # Kg2 tem best=None
        assert worst["moves"][1]["best"] is None
        assert worst["moves"][0]["best"] == {"san": "c5", "uci": "c7c5"}

        # Filtros em worst-moves (phase, classification, color, limit)
        filtered = client.get(
            "/api/stats/worst-moves?color=white&phase=endgame&classification=blunder&limit=1"
        ).json()
        assert len(filtered["moves"]) == 1
        assert filtered["moves"][0]["played"] == {"san": "Kg2", "uci": "g1g2"}
