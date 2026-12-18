from collections.abc import Iterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.api.deps import PeriodDep, UsernameDep
from app.schemas import Color, TimeClass
from app.services.estatisticas import Filters
from app.services.exportacao import export_analyses_csv, export_pgn, guarded

router = APIRouter(prefix="/export")


def attachment(chunks: Iterator[str], media_type: str, filename: str) -> StreamingResponse:
    headers = {"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"}
    return StreamingResponse(guarded(chunks), media_type=media_type, headers=headers)


@router.get("/games.pgn", response_class=StreamingResponse)
def games_pgn(
    request: Request,
    username: UsernameDep,
    dates: PeriodDep,
    time_class: TimeClass | None = None,
    color: Color | None = None,
):
    chunks = export_pgn(request.app.state.session_factory, Filters(username, *dates, time_class, color))
    return attachment(chunks, "application/x-chess-pgn", "goldfish-partidas.pgn")


@router.get("/analyses.csv", response_class=StreamingResponse)
def analyses_csv(
    request: Request,
    username: UsernameDep,
    dates: PeriodDep,
    time_class: TimeClass | None = None,
    color: Color | None = None,
):
    chunks = export_analyses_csv(request.app.state.session_factory, Filters(username, *dates, time_class, color))
    return attachment(chunks, "text/csv", "goldfish-analises.csv")
