import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.stockfish import FALLBACK_PATH
from tests.conftest import make_pgn, make_raw_game

STOCKFISH_BIN = (
    os.environ.get("STOCKFISH_PATH")
    or shutil.which("stockfish")
    or (FALLBACK_PATH if Path(FALLBACK_PATH).exists() else None)
)


@pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não encontrado no ambiente")
def test_real_stockfish_analyzes_scholars_mate_and_populates_errors(tmp_path):
    # Mate do pastor: 3...Nf6?? é uma capivarada clara e 4. Qxf7# termina com mate=0
    scholars_mate_pgn = make_pgn(
        eco="C20",
        eco_url="https://www.chess.com/openings/Kings-Pawn-Opening-Wayward-Queen-Attack",
        moves="1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0",
        result="1-0",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/archives"):
            return httpx.Response(
                200, json={"archives": ["https://api.chess.com/pub/player/bob/games/2026/12"]}
            )
        if request.url.path.endswith("/2026/12"):
            return httpx.Response(
                200,
                json={
                    "games": [
                        make_raw_game(
                            uuid="sf-real-1",
                            white="alice",
                            black="bob",
                            white_result="win",
                            black_result="checkmated",
                            pgn=scholars_mate_pgn,
                        )
                    ]
                },
            )
        return httpx.Response(404)

    app = create_app(
        Settings(
            username="bob",
            database_url=f"sqlite:///{tmp_path / 'real_sf.db'}",
            stockfish_path=STOCKFISH_BIN,
            analysis_depth=4,
            analysis_workers=1,
        ),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(handler), sleep=lambda _: None),
        clock=lambda: datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
    )

    with TestClient(app) as client:
        client.post("/api/sync")
        assert app.state.sync_manager.wait(timeout=120), "a sincronização não terminou"

        start_res = client.post("/api/analysis")
        assert start_res.status_code == 202
        assert app.state.analysis_manager.wait(timeout=120), "a análise não terminou"

        status = client.get("/api/analysis").json()
        assert status["state"] == "completed"
        assert status["engine"]["available"] is True
        assert "Stockfish" in (status["engine"]["version"] or "")
        assert status["engine"]["depth"] == 4
        assert status["progress"] == {"games_total": 1, "games_done": 1, "games_failed": 0}
        assert status["pending_games"] == 0

        errors = client.get("/api/stats/errors").json()
        assert errors["analyzed_games"] == 1
        assert errors["overall"]["user_moves"] == 3
        assert errors["overall"]["blunders"]["count"] >= 1

        worst = client.get("/api/stats/worst-moves").json()
        assert len(worst["moves"]) >= 1
        top = worst["moves"][0]
        assert top["played"] == {"san": "Nf6", "uci": "g8f6"}
        assert top["classification"] == "blunder"
        assert top["win_chance_after"] == 0.0
        assert top["best"] is not None and top["best"]["uci"] != "g8f6"
