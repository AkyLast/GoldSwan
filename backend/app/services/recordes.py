from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import TrainingRun
from app.schemas import TrainingRecords, TrainingRunResult


def register_run(
    session: Session, username: str, mode: str, score: int, today: date, now: datetime
) -> TrainingRunResult:
    user = username.lower()
    run = TrainingRun(username=user, mode=mode, score=score, finished_on=today, created_at=now)
    session.add(run)
    session.flush()
    previous = session.scalar(
        select(func.max(TrainingRun.score)).where(
            TrainingRun.username == user, TrainingRun.mode == mode, TrainingRun.id != run.id
        )
    ) or 0
    return TrainingRunResult(mode=mode, score=score, best=max(previous, score), is_record=score > previous)


def records_of(session: Session, username: str) -> TrainingRecords:
    best = dict(
        session.execute(
            select(TrainingRun.mode, func.max(TrainingRun.score))
            .where(TrainingRun.username == username.lower())
            .group_by(TrainingRun.mode)
        ).all()
    )
    return TrainingRecords(storm=best.get("storm"), streak=best.get("streak"))
