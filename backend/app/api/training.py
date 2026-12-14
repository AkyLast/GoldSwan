from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.api.deps import GenerationDep, SessionDep, TheoryDep, TodayDep, UsernameDep
from app.schemas import Journey, Queue, QueueCounts, TrainingMap, TrainingStats, TrainingThemes
from app.services.estatisticas import Filters
from app.services.treino import (
    build_items,
    build_journey,
    build_map,
    build_queue,
    build_stats,
    build_themes,
    coverage_of,
    load_overview,
)

router = APIRouter(prefix="/training")
RECENT_GAMES = 20


@router.get("/queue")
def queue(
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    generation: GenerationDep,
    today: TodayDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Queue:
    overview = load_overview(session, username)
    counts, rows = build_queue(overview, today, limit)
    return Queue(
        generation=generation,
        today=today,
        counts=QueueCounts(**counts),
        items=build_items(session, rows, overview.locked, theory),
    )


@router.get("/map")
def training_map(
    request: Request,
    username: UsernameDep,
    session: SessionDep,
    generation: GenerationDep,
    today: TodayDep,
) -> TrainingMap:
    overview = load_overview(session, username)
    min_loss = request.app.state.puzzle_params.min_loss
    coverage = coverage_of(session, username, min_loss, len(overview.rows))
    return build_map(overview, today, coverage, generation)


@router.get("/journey")
def journey(username: UsernameDep, session: SessionDep, today: TodayDep) -> Journey:
    return build_journey(session, username, today)


@router.get("/themes")
def themes(request: Request, username: UsernameDep, session: SessionDep) -> TrainingThemes:
    cache = request.app.state.diagnosis_cache
    recent = cache.get(session, Filters(username), RECENT_GAMES, None, None).missed_themes
    return build_themes(session, username, load_overview(session, username), recent, RECENT_GAMES)


@router.get("/stats")
def stats(
    username: UsernameDep,
    session: SessionDep,
    generation: GenerationDep,
    today: TodayDep,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> TrainingStats:
    return build_stats(session, username, today, days, generation)
