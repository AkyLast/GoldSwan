from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import (
    ColorFiltersDep,
    IndexStatusDep,
    LineQuery,
    SessionDep,
    TheoryDep,
    invalid_parameter,
    read_line,
)
from app.schemas import IndexResponse, PositionDetail, PositionGameList, Ranking
from app.services.arvore import get_position, get_position_games, get_ranking
from app.services.linha import InvalidLine, parse_move

router = APIRouter(prefix="/openings")

MAX_ID = 2**63 - 1


@router.get("/index")
def index_status(index: IndexStatusDep) -> IndexResponse:
    return IndexResponse(index=index)


@router.get("/ranking")
def ranking(
    index: IndexStatusDep,  # primeiro: lido antes das consultas
    filters: ColorFiltersDep,
    session: SessionDep,
    theory: TheoryDep,
    min_games: Annotated[int, Query(ge=1, le=MAX_ID)] = 1,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> Ranking:
    return get_ranking(session, filters, theory, min_games, limit, index)


@router.get("/position")
def position(
    index: IndexStatusDep,
    filters: ColorFiltersDep,
    session: SessionDep,
    theory: TheoryDep,
    line: LineQuery = "",
) -> PositionDetail:
    return get_position(session, filters, read_line(line, theory), theory, index)


@router.get("/position/games")
def position_games(
    index: IndexStatusDep,
    filters: ColorFiltersDep,
    session: SessionDep,
    theory: TheoryDep,
    line: LineQuery = "",
    move: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
) -> PositionGameList:
    parsed = read_line(line, theory)
    if move:
        try:
            move = parse_move(parsed.board, move).uci()
        except InvalidLine as error:
            raise invalid_parameter(str(error)) from None
    return get_position_games(session, filters, parsed.epd, move, limit, offset, index)
