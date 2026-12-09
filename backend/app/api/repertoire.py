from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import (
    ClockDep,
    ColorFiltersDep,
    IndexStatusDep,
    LineQuery,
    SessionDep,
    TheoryDep,
    UsernameDep,
    invalid_parameter,
    read_line,
)
from app.schemas import (
    Color,
    DeviationList,
    Repertoire,
    RepertoireRemoved,
    RepertoireRequest,
    RepertoireSaved,
)
from app.services.estatisticas import Filters
from app.services.linha import InvalidLine
from app.services.repertorio import get_deviations, list_marks, remove_mark, save_mark

router = APIRouter(prefix="/repertoire")

MAX_ID = 2**63 - 1


@router.get("")
def repertoire(
    index: IndexStatusDep,
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    color: Color,
) -> Repertoire:
    return list_marks(session, Filters(username, color=color), theory, index)  # sem filtros


@router.put("")
def save(
    body: RepertoireRequest,
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    clock: ClockDep,
) -> RepertoireSaved:
    try:
        return save_mark(session, username, body.color, body.line, body.move, theory, clock())
    except InvalidLine as error:
        raise invalid_parameter(str(error)) from None


@router.delete("")
def remove(
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    color: Color,
    line: LineQuery = "",
) -> RepertoireRemoved:
    epd = read_line(line, theory).epd
    return RepertoireRemoved(removed=remove_mark(session, username, color, epd))


@router.get("/deviations")
def deviations(
    index: IndexStatusDep,
    filters: ColorFiltersDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
) -> DeviationList:
    return get_deviations(session, filters, limit, offset, index)
