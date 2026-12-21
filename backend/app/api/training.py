from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.api.deps import ClockDep, GenerationDep, SessionDep, TheoryDep, TodayDep, UsernameDep, resolve_today
from app.api.errors import ApiError
from app.api.puzzles import detail_of
from app.schemas import (
    Catalog,
    CatalogPuzzleRequest,
    CatalogTheme,
    Journey,
    OpeningCatalog,
    OpeningPuzzleRequest,
    PuzzleDetail,
    Queue,
    QueueCounts,
    RunMode,
    RunPuzzles,
    TrainingMap,
    TrainingRunRequest,
    TrainingRunResult,
    TrainingStats,
    TrainingThemes,
)
from app.services.catalogo import (
    build_catalog,
    build_openings,
    choose_opening_puzzle,
    choose_puzzle,
    copy_puzzle,
    daily_catalog_row,
    has_catalog,
    review_rows,
    run_puzzles,
)
from app.services.estatisticas import Filters
from app.services.lichess_aberturas import OpeningFamilies
from app.services.recordes import register_run
from app.services.treino import (
    build_items,
    build_journey,
    build_map,
    build_queue,
    build_stats,
    build_themes,
    coverage_of,
    daily_of,
    load_overview,
)

router = APIRouter(prefix="/training")
RECENT_GAMES = 20
NOT_IMPORTED = "Importe a base de puzzles do Lichess (python -m app.importar_lichess)."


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
    counts, rows = build_queue(overview, today, limit, review_rows(session, username))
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
def journey(username: UsernameDep, session: SessionDep, today: TodayDep, clock: ClockDep) -> Journey:
    result = build_journey(session, username, today)
    if result.daily.puzzle_id is None:
        row = daily_catalog_row(session, username, today, clock().replace(tzinfo=None))
        if row is not None:
            result.daily = daily_of(session, row, today)
            session.commit()
    return result


@router.post("/runs")
def training_run(
    body: TrainingRunRequest,
    username: UsernameDep,
    session: SessionDep,
    clock: ClockDep,
) -> TrainingRunResult:
    now = clock()
    today = resolve_today(now, body.today)
    result = register_run(session, username, body.mode, body.score, today, now.replace(tzinfo=None))
    session.commit()
    return result


@router.get("/run-puzzles")
def training_run_puzzles(
    username: UsernameDep,
    session: SessionDep,
    mode: RunMode,
    count: Annotated[int, Query(ge=1, le=100)] = 30,
    seed: Annotated[int | None, Query(ge=0, le=2_147_483_647)] = None,
) -> RunPuzzles:
    if not has_catalog(session):
        raise ApiError(409, "catalog_not_imported", NOT_IMPORTED)
    return RunPuzzles(mode=mode, puzzles=run_puzzles(session, count, seed))


def recent_misses(request: Request, username: str, session: SessionDep) -> list:
    cache = request.app.state.diagnosis_cache
    return cache.get(session, Filters(username), RECENT_GAMES, None, None).missed_themes


@router.get("/themes")
def themes(request: Request, username: UsernameDep, session: SessionDep) -> TrainingThemes:
    recent = recent_misses(request, username, session)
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


@router.get("/catalog")
def catalog(request: Request, username: UsernameDep, session: SessionDep) -> Catalog:
    return build_catalog(session, username, recent_misses(request, username, session))


@router.post("/catalog/{theme}/puzzle")
def catalog_puzzle(
    theme: CatalogTheme,
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    generation: GenerationDep,
    clock: ClockDep,
    body: CatalogPuzzleRequest | None = None,
) -> PuzzleDetail:
    now = clock()
    today = resolve_today(now, body.today if body else None)
    if not has_catalog(session):
        raise ApiError(409, "catalog_not_imported", NOT_IMPORTED)
    source = choose_puzzle(session, username, theme)
    if source is None:
        raise ApiError(404, "catalog_empty", "Não há puzzle sem resolver neste tema.")
    puzzle = copy_puzzle(session, username, source, now.replace(tzinfo=None))
    session.commit()
    return detail_of(session, puzzle, username, theory, generation, today)


@router.get("/openings")
def openings(username: UsernameDep, session: SessionDep, theory: TheoryDep) -> OpeningCatalog:
    return build_openings(session, username, OpeningFamilies(theory))


@router.post("/openings/puzzle")
def opening_puzzle(
    body: OpeningPuzzleRequest,
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    generation: GenerationDep,
    clock: ClockDep,
) -> PuzzleDetail:
    now = clock()
    today = resolve_today(now, body.today)
    if not has_catalog(session):
        raise ApiError(409, "catalog_not_imported", NOT_IMPORTED)
    source = choose_opening_puzzle(session, username, body.family, OpeningFamilies(theory))
    if source is None:
        raise ApiError(404, "catalog_empty", "Não há puzzle sem resolver nesta abertura.")
    puzzle = copy_puzzle(session, username, source, now.replace(tzinfo=None))
    session.commit()
    return detail_of(session, puzzle, username, theory, generation, today)
