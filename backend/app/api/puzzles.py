from datetime import date
from typing import Annotated

import chess
from fastapi import APIRouter, Path, Query
from sqlalchemy import select

from app.api.deps import (
    ClockDep,
    GenerationDep,
    SessionDep,
    TheoryDep,
    TodayDep,
    UsernameDep,
    invalid_parameter,
    resolve_today,
)
from app.api.errors import ApiError
from app.db.models import Game, GameAnalysis, Puzzle
from app.schemas import (
    AttemptRequest,
    Difficulty,
    Phase,
    PuzzleAttemptResult,
    PuzzleDetail,
    PuzzleGeneration,
    PuzzleHint,
    OwnPuzzleKind,
    PuzzleList,
    PuzzleState,
    Theme,
    Thresholds,
)
from app.services.catalogo import KIND as CATALOG_KIND, catalog_rating, catalog_row
from app.services.aberturas import Theory
from app.services.classificador import THRESHOLDS
from app.services.treino import (
    IllegalMove,
    ListFilters,
    MalformedMove,
    build_items,
    filter_rows,
    load_overview,
    load_single,
    parse_move,
    puzzle_game,
    puzzle_rating,
    register_attempt,
    sort_rows,
)

router = APIRouter(prefix="/puzzles")

MAX_ID = 2**63 - 1
PuzzleId = Annotated[int, Path(le=MAX_ID)]
Sort = Annotated[str, Query(pattern="^(loss|recent|due)$")]


def find_puzzle(session: SessionDep, puzzle_id: int, username: str) -> Puzzle:
    """Só puzzle pronto e de partida do usuário; descartado ou alheio responde como inexistente."""
    copy = session.scalar(
        select(Puzzle).where(
            Puzzle.id == puzzle_id, Puzzle.status == "ready", Puzzle.kind == CATALOG_KIND,
            Puzzle.owner == username.lower(),
        )
    )
    if copy is not None:
        return copy
    puzzle = session.scalar(
        select(Puzzle)
        .join(Game, Game.id == Puzzle.game_id)
        .join(GameAnalysis, GameAnalysis.game_id == Game.id)
        .where(
            Puzzle.id == puzzle_id, Puzzle.status == "ready", Game.username == username.lower(),
            GameAnalysis.status == "done",  # reanálise que falhou: o puzzle some até a análise voltar
        )
    )
    if puzzle is None:
        raise ApiError(404, "puzzle_not_found", "Puzzle não encontrado.")
    return puzzle


@router.get("")
def puzzles(
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    generation: GenerationDep,
    today: TodayDep,
    phase: Phase | None = None,
    theme: Theme | None = None,
    state: PuzzleState | None = None,
    due: bool | None = None,
    locked: bool | None = None,
    game_id: Annotated[int | None, Query(le=MAX_ID)] = None,
    kind: OwnPuzzleKind | None = None,
    family: Annotated[str | None, Query(max_length=100)] = None,
    epd: Annotated[str | None, Query(max_length=100)] = None,
    difficulty: Difficulty | None = None,
    sort: Sort = "loss",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
) -> PuzzleList:
    overview = load_overview(session, username)
    filters = ListFilters(phase, theme, state, due, locked, game_id, kind, family, epd, difficulty)
    rows = sort_rows(filter_rows(overview, filters, today), sort)
    return PuzzleList(
        generation=generation,
        today=today,
        thresholds=Thresholds(**THRESHOLDS),
        total=len(rows),
        items=build_items(session, rows[offset : offset + limit], overview.locked, theory),
    )


@router.get("/{puzzle_id}")
def puzzle_detail(
    puzzle_id: PuzzleId,
    username: UsernameDep,
    session: SessionDep,
    theory: TheoryDep,
    generation: GenerationDep,
    today: TodayDep,
) -> PuzzleDetail:
    puzzle = find_puzzle(session, puzzle_id, username)
    return detail_of(session, puzzle, username, theory, generation, today)


def detail_of(
    session: SessionDep,
    puzzle: Puzzle,
    username: str,
    theory: Theory,
    generation: PuzzleGeneration,
    today: date,
) -> PuzzleDetail:
    if puzzle.kind == CATALOG_KIND:
        row, locked, game = catalog_row(session, puzzle), False, None
        rating = catalog_rating(session, username, row, today)
    else:
        single = load_single(session, username, puzzle.id)  # sem carregar os outros puzzles
        if single is None:
            raise ApiError(404, "puzzle_not_found", "Puzzle não encontrado.")
        row, locked = single
        game = session.get(Game, puzzle.game_id) if puzzle.game_id is not None else None
        rating = puzzle_rating(session, username, row, game, today)
    has_engine = puzzle.engine_version is not None and puzzle.depth is not None
    return PuzzleDetail(
        generation=generation,
        today=today,
        thresholds=Thresholds(**THRESHOLDS),
        puzzle=build_items(session, [row], {row.id} if locked else set(), theory)[0],
        game=puzzle_game(game) if game else None,
        engine={"version": puzzle.engine_version, "depth": puzzle.depth} if has_engine else None,
        rating=rating,
    )


@router.get("/{puzzle_id}/hint")
def puzzle_hint(puzzle_id: PuzzleId, username: UsernameDep, session: SessionDep) -> PuzzleHint:
    puzzle = find_puzzle(session, puzzle_id, username)
    return PuzzleHint(puzzle_id=puzzle.id, square=puzzle.solution_uci[:2])


@router.post("/{puzzle_id}/attempts")
def attempt(
    puzzle_id: PuzzleId,
    body: AttemptRequest,
    username: UsernameDep,
    session: SessionDep,
    clock: ClockDep,
) -> PuzzleAttemptResult:
    # Exatamente um dos dois: um lance, ou "ver solução".
    if (body.move is None) == (not body.give_up):
        raise invalid_parameter("envie move ou give_up: true, só um dos dois")
    now = clock()
    today = resolve_today(now, body.today)
    puzzle = find_puzzle(session, puzzle_id, username)

    move: chess.Move | None = None
    if body.move is not None:
        try:
            _, move = parse_move(puzzle, body.move)
        except MalformedMove:
            raise invalid_parameter("move deve ser um lance em UCI, como e2e4") from None
        except IllegalMove:
            raise ApiError(422, "illegal_move", "Esse lance é ilegal na posição do puzzle.") from None

    result = register_attempt(
        session, puzzle, move, today, now.replace(tzinfo=None), body.hinted, body.duration_ms
    )
    session.commit()
    return result
