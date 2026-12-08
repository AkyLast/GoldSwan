from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import SessionDep, UsernameDep
from app.api.errors import ApiError
from app.schemas import (
    Classification,
    Color,
    ErrorSummary,
    GroupBy,
    OpeningList,
    Phase,
    Summary,
    TimeClass,
    WorstMoveList,
)
from app.services.estatisticas import Filters, get_openings, get_summary
from app.services.estatisticas_erros import get_error_summary, get_worst_moves

router = APIRouter(prefix="/stats")


def period(
    date_from: Annotated[date | None, Query(alias="from")] = None,  # "from" é palavra do Python
    date_to: Annotated[date | None, Query(alias="to")] = None,
) -> tuple[date | None, date | None]:
    if date_from and date_to and date_from > date_to:
        raise ApiError(422, "invalid_parameter", "Parâmetro inválido: from é depois de to.")
    return date_from, date_to


PeriodDep = Annotated[tuple[date | None, date | None], Depends(period)]


@router.get("/summary")
def summary(
    username: UsernameDep,
    session: SessionDep,
    dates: PeriodDep,
    time_class: TimeClass | None = None,
) -> Summary:
    return get_summary(session, Filters(username, *dates, time_class))


@router.get("/openings")
def openings(
    username: UsernameDep,
    session: SessionDep,
    dates: PeriodDep,
    time_class: TimeClass | None = None,
    color: Color | None = None,
    group_by: GroupBy = "family",
    min_games: Annotated[int, Query(ge=1)] = 1,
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
