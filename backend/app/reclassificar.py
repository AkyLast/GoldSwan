"""Recalcula perda de chance e fase de todos os lances, sem abrir o Stockfish.

Use depois de mudar a fórmula ou a regra de fase em services/classificador.py:

    uv run python -m app.reclassificar

(Mudar só os limites em THRESHOLDS não precisa disso.)
"""

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import load_settings
from app.db.database import create_db_engine
from app.db.migrate import upgrade_to_head
from app.db.models import Move
from app.services.classificador import Evaluation, game_phase, win_chance_loss

BATCH = 5000


def reclassify(session_factory: sessionmaker[Session]) -> int:
    """Devolve quantos lances foram recalculados."""
    total = last_id = 0
    while True:
        with session_factory.begin() as session:
            moves = session.scalars(
                select(Move).where(Move.id > last_id).order_by(Move.id).limit(BATCH)
            ).all()
            for move in moves:
                move.win_chance_loss = win_chance_loss(
                    Evaluation(move.eval_before_cp, move.eval_before_mate),
                    Evaluation(move.eval_after_cp, move.eval_after_mate),
                    move.color,
                    played_best=move.uci == move.best_uci,
                )
                move.phase = game_phase(chess.Board(move.fen_before))
            if not moves:
                return total
            total += len(moves)
            last_id = moves[-1].id


def main() -> None:
    engine = create_db_engine(load_settings().database_url)
    upgrade_to_head(engine)
    print(f"{reclassify(sessionmaker(engine))} lances recalculados.")


if __name__ == "__main__":
    main()
