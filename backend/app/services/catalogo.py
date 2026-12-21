import random
from bisect import bisect_left
from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime
from itertools import pairwise

import chess
from sqlalchemy import func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.db.models import Game, LichessImport, LichessPuzzle, Puzzle, TrainingProgress
from app.schemas import (
    Catalog,
    CatalogStats,
    CatalogThemeItem,
    MissedTheme,
    OpeningCatalog,
    OpeningCatalogItem,
    PuzzleRating,
    RunPuzzle,
)
from app.services.classificador import game_phase
from app.services.lichess_aberturas import OpeningFamilies
from app.services.lichess_importacao import is_mate_tag
from app.services.lichess_temas import CATALOG_THEMES, GROUP_OF
from app.services.rating import (
    BASE_RATING,
    CATALOG_KIND as KIND,
    current_rating,
    load_catalog_attempts,
    preview,
)
from app.services.treino import PuzzleRow

RATING_WINDOWS = (100, 200, 400, None)
EASY_BELOW = 1200
HARD_FROM = 1800
DAILY_STEP = 1_000_003
DAILY_MARK = "daily:"
RUN_LOW = 600
RUN_HIGH = 2400
APP_THEME_TAGS = (("fork", "fork"), ("skewer", "skewer"), ("pin", "pin"), ("hangingPiece", "hanging"))


def difficulty_by_rating(rating: int) -> str:
    return "easy" if rating < EASY_BELOW else "hard" if rating >= HARD_FROM else "medium"


def app_theme(tags: Iterable[str]) -> str:
    tags = set(tags)
    if any(map(is_mate_tag, tags)):
        return "mate"
    return next((theme for tag, theme in APP_THEME_TAGS if tag in tags), "other")


def phase_of(tags: list[str], board: chess.Board) -> str:
    return next((phase for phase in ("opening", "middlegame", "endgame") if phase in tags), game_phase(board))


def has_catalog(session: Session) -> bool:
    return session.scalar(select(LichessPuzzle.id).limit(1)) is not None


def copies_of(username: str, *conditions):
    return (
        select(Puzzle.lichess_id)
        .join(TrainingProgress, TrainingProgress.puzzle_id == Puzzle.id)
        .where(Puzzle.kind == KIND, Puzzle.owner == username.lower(), *conditions)
    )


def build_catalog(session: Session, username: str, recent: list[MissedTheme]) -> Catalog:
    attempts = load_catalog_attempts(session, username)
    solved_ids = copies_of(username, TrainingProgress.hits > 0)
    stats = CatalogStats(
        rating=current_rating(attempts),
        attempts=len(attempts),
        solved=session.scalar(select(func.count()).select_from(solved_ids.subquery())),
        accuracy=round(sum(a.hit for a in attempts) / len(attempts), 4) if attempts else None,
    )
    imported_at = session.scalar(select(LichessImport.imported_at).order_by(LichessImport.id.desc()).limit(1))
    by_theme = select(LichessPuzzle.catalog_theme, func.count()).group_by(LichessPuzzle.catalog_theme)
    totals = dict(session.execute(by_theme).all())
    if not totals:
        return Catalog(available=False, imported_at=imported_at, stats=stats, themes=[])
    solved = dict(session.execute(by_theme.where(LichessPuzzle.lichess_id.in_(solved_ids))).all())
    missed = {item.theme: item.missed for item in recent if item.theme != "other"}
    return Catalog(
        available=True,
        imported_at=imported_at,
        stats=stats,
        themes=[
            CatalogThemeItem(
                theme=theme, group=GROUP_OF[theme], total=totals.get(theme, 0), solved=solved.get(theme, 0),
                missed_recent=missed.get(app_theme([theme]), 0),
            )
            for theme in CATALOG_THEMES
        ],
    )


def build_openings(session: Session, username: str, families: OpeningFamilies) -> OpeningCatalog:
    imported_at = session.scalar(select(LichessImport.imported_at).order_by(LichessImport.id.desc()).limit(1))
    by_opening = (
        select(LichessPuzzle.opening, func.count())
        .where(LichessPuzzle.opening.is_not(None))
        .group_by(LichessPuzzle.opening)
    )
    totals, solved, games = Counter(), Counter(), Counter()
    for opening, count in session.execute(by_opening):
        totals[families.of_opening(opening)] += count
    solved_ids = copies_of(username, TrainingProgress.hits > 0)
    for opening, count in session.execute(by_opening.where(LichessPuzzle.lichess_id.in_(solved_ids))):
        solved[families.of_opening(opening)] += count
    by_family = select(Game.opening_family, func.count()).where(Game.username == username.lower())
    games.update(dict(session.execute(by_family.group_by(Game.opening_family)).all()))
    return OpeningCatalog(
        available=bool(totals),
        imported_at=imported_at,
        openings=[
            OpeningCatalogItem(family=family, total=totals[family], solved=solved[family], games=games[family])
            for family in sorted(totals, key=lambda name: (-games[name], -totals[name], name))
        ],
    )


def choose_puzzle(session: Session, username: str, theme: str) -> LichessPuzzle | None:
    return choose_where(session, username, LichessPuzzle.catalog_theme == theme)


def choose_opening_puzzle(
    session: Session, username: str, family: str, families: OpeningFamilies
) -> LichessPuzzle | None:
    openings = session.scalars(select(LichessPuzzle.opening).where(LichessPuzzle.opening.is_not(None)).distinct())
    wanted = [opening for opening in openings if families.of_opening(opening) == family]
    return choose_where(session, username, LichessPuzzle.opening.in_(wanted)) if wanted else None


def choose_where(session: Session, username: str, condition) -> LichessPuzzle | None:
    rating = current_rating(load_catalog_attempts(session, username)) or BASE_RATING
    for skipped in (copies_of(username), copies_of(username, TrainingProgress.hits > 0)):
        fresh = select(LichessPuzzle).where(condition, LichessPuzzle.lichess_id.not_in(skipped))
        for window in RATING_WINDOWS:
            query = fresh if window is None else fresh.where(LichessPuzzle.rating.between(rating - window, rating + window))
            found = session.scalar(query.order_by(func.random()).limit(1))
            if found is not None:
                return found
    return None


def run_puzzles(session: Session, count: int, seed: int | None) -> list[RunPuzzle]:
    query = (
        select(LichessPuzzle.id, LichessPuzzle.rating)
        .where(LichessPuzzle.rating.between(RUN_LOW, RUN_HIGH))
        .order_by(LichessPuzzle.rating, LichessPuzzle.id)
    )
    rows = session.execute(query).all()
    ratings = [rating for _, rating in rows]
    width = (RUN_HIGH + 1 - RUN_LOW) / count
    edges = [bisect_left(ratings, RUN_LOW + width * step) for step in range(count + 1)]
    rng = random.Random(seed)  # noqa: S311
    picked = {rng.randrange(start, end) for start, end in pairwise(edges) if start < end}
    spare = [index for index in range(len(rows)) if index not in picked]
    picked.update(rng.sample(spare, min(count - len(picked), len(spare))))
    ids = [rows[index].id for index in sorted(picked)]
    found = {row.id: row for row in session.scalars(select(LichessPuzzle).where(LichessPuzzle.id.in_(ids)))}
    return [
        RunPuzzle(lichess_id=row.lichess_id, fen=row.fen, moves=row.moves.split(), rating=row.rating)
        for row in map(found.get, ids)
    ]


def copy_puzzle(session: Session, username: str, source: LichessPuzzle, now: datetime) -> Puzzle:
    opening, *line = source.moves.split()
    board = chess.Board(source.fen)
    opening_move = chess.Move.from_uci(opening)
    opening_san = board.san(opening_move)
    board.push(opening_move)
    tags = source.tags.split()
    owner = username.lower()
    session.execute(
        insert(Puzzle)
        .values(
            kind=KIND, status="ready", owner=owner, lichess_id=source.lichess_id, source_rating=source.rating,
            tags=source.tags, fen=board.fen(), epd=board.epd(), color="white" if board.turn else "black",
            phase=phase_of(tags, board), theme=app_theme(tags), last_move_uci=opening, last_move_san=opening_san,
            solution_uci=line[0], line_uci=" ".join(line), generation=KIND, generated_at=now,
        )
        .on_conflict_do_nothing()
    )
    return session.scalars(
        select(Puzzle).where(Puzzle.kind == KIND, Puzzle.owner == owner, Puzzle.lichess_id == source.lichess_id)
    ).one()


def daily_source(session: Session, today: date) -> LichessPuzzle | None:
    medium = LichessPuzzle.rating.between(EASY_BELOW, HARD_FROM - 1)
    for conditions in ((medium,), ()):
        total = session.scalar(select(func.count()).select_from(LichessPuzzle).where(*conditions))
        if total:
            position = today.toordinal() * DAILY_STEP % total
            query = select(LichessPuzzle).where(*conditions).order_by(LichessPuzzle.id)
            return session.scalar(query.offset(position).limit(1))
    return None


def daily_catalog_row(session: Session, username: str, today: date, now: datetime) -> PuzzleRow | None:
    owner = username.lower()
    mark = f"{DAILY_MARK}{today.isoformat()}"
    puzzle_id = session.scalar(select(Puzzle.id).where(Puzzle.kind == KIND, Puzzle.owner == owner, Puzzle.generation == mark))
    if puzzle_id is None:
        source = daily_source(session, today)
        if source is None:
            return None
        puzzle_id = copy_puzzle(session, username, source, now).id
        session.execute(update(Puzzle).where(Puzzle.id == puzzle_id).values(generation=mark))
    return catalog_rows(session, Puzzle.id == puzzle_id)[0]


def catalog_rows(session: Session, *conditions) -> list[PuzzleRow]:
    query = (
        select(
            Puzzle.id, Puzzle.phase, Puzzle.theme, Puzzle.epd, Puzzle.source_rating, TrainingProgress.box,
            TrainingProgress.due_on, TrainingProgress.attempts, TrainingProgress.hits,
            TrainingProgress.first_seen_on, TrainingProgress.last_counted_on,
        )
        .outerjoin(TrainingProgress, TrainingProgress.puzzle_id == Puzzle.id)
        .where(Puzzle.kind == KIND, Puzzle.status == "ready", *conditions)
        .order_by(Puzzle.id)
    )
    return [
        PuzzleRow(
            puzzle_id, KIND, None, phase, theme, None, epd, None, None, box, due_on, attempts or 0, hits or 0,
            first_seen_on, last_on, difficulty_by_rating(rating), rating,
        )
        for puzzle_id, phase, theme, epd, rating, box, due_on, attempts, hits, first_seen_on, last_on
        in session.execute(query)
    ]


def review_rows(session: Session, username: str) -> list[PuzzleRow]:
    return catalog_rows(
        session, Puzzle.owner == username.lower(), TrainingProgress.attempts > TrainingProgress.hits
    )


def catalog_rating(session: Session, username: str, row: PuzzleRow, today) -> PuzzleRating:
    attempts = load_catalog_attempts(session, username)
    if row.last_on is not None and row.last_on >= today:
        return PuzzleRating(current=current_rating(attempts), gain=None, loss=None)
    gain, loss = preview(attempts, row.rating, BASE_RATING)
    return PuzzleRating(current=current_rating(attempts), gain=gain, loss=loss)
