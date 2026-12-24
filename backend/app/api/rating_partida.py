from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field

from app.api.deps import SessionDep, UsernameDep
from app.rating_partida_schemas import GameRatings
from app.services.rating_partida_leitura import ratings_das_partidas

router = APIRouter(prefix="/game-ratings")

MAX_ID = 2**63 - 1
MAX_IDS = 100
GameRatingId = Annotated[int, Field(ge=1, le=MAX_ID)]


@router.get("")
def game_ratings(
    request: Request,
    response: Response,
    username: UsernameDep,
    session: SessionDep,
    ids: Annotated[list[GameRatingId], Query(min_length=1, max_length=MAX_IDS)],
) -> GameRatings:
    settings = request.app.state.settings
    response.headers["Cache-Control"] = "no-store"
    return ratings_das_partidas(
        session, username, ids,
        publicacao_configurada=settings.rating_publication,
        ajuste_mediana=settings.rating_median_adjust,
        ancora=settings.rating_anchor,
    )
