import threading

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.db.models import Game, GameAnalysis, Move
from app.services.classificador import PHASES
from app.services.estatisticas import has_current_accuracy
from app.services.estatisticas_erros import loss_condition


def fingerprint(session: Session, username: str) -> tuple:
    current = func.count(case((has_current_accuracy(), 1)))
    query = (
        select(
            func.count(), current, func.sum(GameAnalysis.game_id), func.max(GameAnalysis.analyzed_at),
            func.sum(GameAnalysis.accuracy_user), func.sum(GameAnalysis.analysis_version),
        )
        .select_from(Game)
        .join(GameAnalysis)
        .where(Game.username == username)
    )
    moves = select(func.count(Move.id), func.total(Move.win_chance_loss), func.total(Move.win_chance_loss * Move.id))
    return (*session.execute(query).one(), *session.execute(moves).one())


def measures_by_game(session: Session, username: str) -> dict[int, dict]:
    phase_losses = [func.avg(case((Move.phase == phase, Move.win_chance_loss))).label(phase) for phase in PHASES]
    query = (
        select(
            Game.id,
            GameAnalysis.accuracy_user.label("accuracy"),
            *phase_losses,
            func.sum(case((loss_condition("blunder"), 1), else_=0)).label("blunders"),
        )
        .select_from(Game)
        .join(GameAnalysis)
        .join(Move, and_(Move.game_id == Game.id, Move.color == Game.color))
        .where(Game.username == username, has_current_accuracy())
        .group_by(Game.id)
    )
    return {row["id"]: dict(row) for row in session.execute(query).mappings()}


class StandingCache:
    def __init__(self) -> None:
        self._entries: dict[str, tuple[tuple, dict[int, dict]]] = {}
        self._lock = threading.Lock()

    def others(self, session: Session, username: str, game_id: int) -> list[dict]:
        seen = fingerprint(session, username)
        with self._lock:
            cached = self._entries.get(username)
        if cached is None or cached[0] != seen:
            cached = (seen, measures_by_game(session, username))
            with self._lock:
                self._entries[username] = cached
        return [measures for other, measures in cached[1].items() if other != game_id]
