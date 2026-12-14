from datetime import date, datetime

import chess
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.models import Base, PuzzleAttempt, TrainingProgress
from app.services.avaliacoes import NewLine
from app.services.classificador import Evaluation
from tests.puzzle_support import build_app, make_puzzle, seed_game
from tests.test_treino import CHESS


def counts(app):
    with app.state.session_factory() as session:
        return {
            table.name: session.scalar(select(func.count()).select_from(table))
            for table in Base.metadata.sorted_tables
        }


def test_limpar_apaga_so_o_cache_e_recusa_outra_origem(tmp_path):
    app = build_app(tmp_path)
    game_id = seed_game(app, CHESS, color="black")
    with app.state.session_factory.begin() as session:
        puzzle = make_puzzle(session, game_id)
        session.add(TrainingProgress(
            puzzle_id=puzzle.id, box=2, due_on=date(2026, 12, 3), attempts=1, hits=1,
            first_seen_on=date(2026, 12, 2), last_counted_on=date(2026, 12, 2), updated_at=datetime(2026, 12, 2),
        ))
        session.add(PuzzleAttempt(
            puzzle_id=puzzle.id, attempted_at=datetime(2026, 12, 2), attempted_on=date(2026, 12, 2),
            move_uci="g7g6", result="correct", counted=True,
        ))
    line = NewLine(Evaluation(cp=10), [chess.Move.from_uci("e2e4")])
    app.state.eval_cache.store(chess.Board().epd(), "Falso", 10, [line])
    client = TestClient(app)
    before = counts(app)
    app.state.eval_cache.counters.hit()
    app.state.eval_cache.counters.miss()

    refused = client.delete("/api/engine/cache", headers={"Origin": "http://exemplo.invalid"})
    after_refusal = counts(app)
    removed = client.delete("/api/engine/cache")
    after = counts(app)
    again = client.delete("/api/engine/cache")

    assert refused.status_code == 403 and after_refusal == before
    assert before["position_evals"] == 1 and removed.json() == {"removed": 1}
    assert after == before | {"position_evals": 0}
    assert app.state.eval_cache.rows_snapshot() == 0
    assert (app.state.eval_cache.counters.hits, app.state.eval_cache.counters.misses) == (0, 0)
    assert again.json() == {"removed": 0}
