from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.api.deps import PeriodDep, SessionDep, TodayDep, UsernameDep
from app.schemas import (
    Classification,
    Color,
    Diagnosis,
    ErrorSummary,
    Granularity,
    GroupBy,
    OpeningList,
    Phase,
    Summary,
    TimeClass,
    Timeline,
    WorstMoveList,
)
from app.services.diagnostico import with_practice
from app.services.estatisticas import Filters, get_openings, get_summary, get_timeline
from app.services.estatisticas_erros import get_error_summary, get_worst_moves

MAX_ID = 2**63 - 1  # maior inteiro que o SQLite aceita: acima disso a consulta estoura (OverflowError)

router = APIRouter(prefix="/stats")


@router.get("/summary")
def summary(
    username: UsernameDep,
    session: SessionDep,
    dates: PeriodDep,
    time_class: TimeClass | None = None,
) -> Summary:
    return get_summary(session, Filters(username, *dates, time_class))


@router.get("/timeline")
def timeline(
    username: UsernameDep,
    session: SessionDep,
    dates: PeriodDep,
    time_class: TimeClass | None = None,
    granularity: Granularity = "auto",
    weeks: Annotated[int | None, Query(ge=1, le=52)] = None,
) -> Timeline:
    return get_timeline(session, Filters(username, *dates, time_class), granularity, weeks)


@router.get("/diagnosis")
def diagnosis(
    request: Request,
    username: UsernameDep,
    session: SessionDep,
    dates: PeriodDep,
    today: TodayDep,
    games: Annotated[int, Query(ge=5, le=100)] = 20,
    time_class: TimeClass | None = None,
) -> Diagnosis:
    cache = request.app.state.diagnosis_cache
    built = cache.get(session, Filters(username, time_class=time_class), games, *dates)
    return with_practice(session, username, today, built)


@router.get("/openings")
def openings(
    username: UsernameDep,
    session: SessionDep,
    dates: PeriodDep,
    time_class: TimeClass | None = None,
    color: Color | None = None,
    group_by: GroupBy = "family",
    min_games: Annotated[int, Query(ge=1, le=MAX_ID)] = 1,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> OpeningList:
    filters = Filters(username, *dates, time_class, color)
    return get_openings(session, filters, group_by, min_games, limit)


@router.get("/errors")
def errors(
    username: UsernameDep,
    session: SessionDep,
    dates: PeriodDep,
    time_class: TimeClass | None = None,
) -> ErrorSummary:
    return get_error_summary(session, Filters(username, *dates, time_class))


@router.get("/worst-moves")
def worst_moves(
    username: UsernameDep,
    session: SessionDep,
    dates: PeriodDep,
    time_class: TimeClass | None = None,
    color: Color | None = None,
    phase: Phase | None = None,
    classification: Classification | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
) -> WorstMoveList:
    filters = Filters(username, *dates, time_class, color)
    return get_worst_moves(session, filters, phase, classification, limit)
