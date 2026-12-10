"""Etapa 5 com o Stockfish de verdade (pula se não estiver instalado)."""

import shutil
from pathlib import Path

import chess
import httpx
import pytest
from sqlalchemy import select, text

from app.config import Settings
from app.main import create_app
from app.services.chesscom import ChessComClient
from app.services.stockfish import FALLBACK_PATH, StockfishEngine
from tests.puzzle_support import NOW, seed_game

STOCKFISH_BIN = shutil.which("stockfish") or (FALLBACK_PATH if Path(FALLBACK_PATH).exists() else None)
pytestmark = pytest.mark.skipif(STOCKFISH_BIN is None, reason="Stockfish não encontrado no ambiente")

FORK_FEN = "r3k3/8/8/3N4/8/8/PPP5/4K3 w - - 0 1"  # Nc7+ ganha a torre
QUIET_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"  # nada é único aqui


def test_evaluate_lines_devolve_duas_linhas_ordenadas_e_pv_legal():
    engine = StockfishEngine(None, 10)
    try:
        board = chess.Board(FORK_FEN)
        first, second = engine.evaluate_lines(board, 2)
        assert first.pv[0] == chess.Move.from_uci("d5c7")
        assert first.evaluation.cp > second.evaluation.cp  # brancas jogam: melhor = maior
        for move in first.pv:  # a variação é jogável
            assert move in board.legal_moves
            board.push(move)
        assert len(engine.evaluate_lines(chess.Board("7k/8/6K1/8/8/8/8/5Q2 b - - 0 1"), 2)) == 1  # um lance só
    finally:
        engine.close()


def test_geracao_real_gera_garfo_e_descarta_posicao_sem_lance_unico(tmp_path):
    app = create_app(
        Settings(username="alice", database_url=f"sqlite:///{tmp_path / 'real.db'}", puzzle_depth=12, puzzle_verify_depth=16),
        client_factory=lambda: ChessComClient(transport=httpx.MockTransport(lambda _: httpx.Response(404)), sleep=lambda _: None),
        clock=lambda: NOW,
    )
    game_id = seed_game(app, ["e2e4", "e7e5", "g1f3", "b8c6"], color="white", losses={1: 40.0, 3: 40.0}, best={1: "d2d4", 3: "d2d4"})
    with app.state.session_factory.begin() as session:  # troca as posições por duas escolhidas
        session.execute(text("UPDATE moves SET fen_before = :f, uci = 'e1d1', san = 'Kd1', best_uci = 'd5c7' WHERE ply = 1"), {"f": FORK_FEN})
        session.execute(text("UPDATE moves SET fen_before = :f, uci = 'a2a3', san = 'a3', best_uci = 'e2e4' WHERE ply = 3"), {"f": QUIET_FEN})
    app.state.puzzle_manager.start()
    assert app.state.puzzle_manager.wait(120), "a geração de puzzles não terminou"

    from app.db.models import Puzzle

    with app.state.session_factory() as session:
        by_ply = {p.ply: p for p in session.scalars(select(Puzzle))}
        status = app.state.puzzle_manager.status(session, "alice")
    fork = by_ply[1]
    assert (fork.status, fork.theme, fork.solution_uci) == ("ready", "fork", "d5c7")
    assert fork.line_uci.split()[0] == "d5c7" and fork.depth == 16 and "Stockfish" in fork.engine_version
    quiet = by_ply[3]
    assert (quiet.status, quiet.discard_reason) == ("discarded", "not_unique")
    assert (status.state, status.pending, status.error) == ("idle", 0, None)
