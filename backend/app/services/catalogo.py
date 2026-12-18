from collections.abc import Iterable
from datetime import datetime

import chess
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.db.models import LichessImport, LichessPuzzle, Puzzle, PuzzleAttempt, TrainingProgress
from app.schemas import Catalog, CatalogStats, CatalogThemeItem, MissedTheme, PuzzleRating
from app.services.classificador import game_phase
from app.services.lichess_importacao import is_mate_tag
from app.services.lichess_temas import CATALOG_THEMES, GROUP_OF
from app.services.rating import BASE_RATING, Attempt, current_rating, preview
from app.services.treino import PuzzleRow

KIND = "lichess"
RATING_WINDOWS = (100, 200, 400, None)
EASY_BELOW = 1200
HARD_FROM = 1800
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


def catalog_attempts(session: Session, username: str) -> list[Attempt]:
    query = (
        select(
            PuzzleAttempt.puzzle_id, PuzzleAttempt.attempted_on, PuzzleAttempt.result, Puzzle.theme, Puzzle.phase,
            Puzzle.source_rating,
        )
        .join(Puzzle, Puzzle.id == PuzzleAttempt.puzzle_id)
        .where(Puzzle.kind == KIND, Puzzle.owner == username.lower(), PuzzleAttempt.counted.is_(True))
        .order_by(PuzzleAttempt.attempted_at, PuzzleAttempt.id)
    )
    return [
        Attempt(puzzle_id, day, result, theme, phase, points=rating, start=BASE_RATING, box=1)
        for puzzle_id, day, result, theme, phase, rating in session.execute(query)
    ]


def copies_of(username: str, *conditions):
    return (
        select(Puzzle.lichess_id)
        .join(TrainingProgress, TrainingProgress.puzzle_id == Puzzle.id)
        .where(Puzzle.kind == KIND, Puzzle.owner == username.lower(), *conditions)
    )


def build_catalog(session: Session, username: str, recent: list[MissedTheme]) -> Catalog:
    attempts = catalog_attempts(session, username)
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


def choose_puzzle(session: Session, username: str, theme: str) -> LichessPuzzle | None:
    rating = current_rating(catalog_attempts(session, username)) or BASE_RATING
    for skipped in (copies_of(username), copies_of(username, TrainingProgress.hits > 0)):
        fresh = select(LichessPuzzle).where(
            LichessPuzzle.catalog_theme == theme, LichessPuzzle.lichess_id.not_in(skipped)
        )
        for window in RATING_WINDOWS:
            query = fresh if window is None else fresh.where(LichessPuzzle.rating.between(rating - window, rating + window))
            found = session.scalar(query.order_by(func.random()).limit(1))
            if found is not None:
                return found
    return None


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


def catalog_row(session: Session, puzzle: Puzzle) -> PuzzleRow:
    progress = session.execute(
        select(
            TrainingProgress.box, TrainingProgress.due_on, TrainingProgress.attempts, TrainingProgress.hits,
            TrainingProgress.first_seen_on, TrainingProgress.last_counted_on,
        ).where(TrainingProgress.puzzle_id == puzzle.id)
    ).first()
    box, due_on, attempts, hits, first_seen_on, last_on = progress or (None, None, 0, 0, None, None)
    return PuzzleRow(
        puzzle.id, puzzle.kind, None, puzzle.phase, puzzle.theme, None, puzzle.epd, None, None, box, due_on,
        attempts, hits, first_seen_on, last_on, difficulty_by_rating(puzzle.source_rating), puzzle.source_rating,
    )


def catalog_rating(session: Session, username: str, row: PuzzleRow, today) -> PuzzleRating:
    attempts = catalog_attempts(session, username)
    if row.last_on is not None and row.last_on >= today:
        return PuzzleRating(current=current_rating(attempts), gain=None, loss=None)
    gain, loss = preview(attempts, row.rating, BASE_RATING)
    return PuzzleRating(current=current_rating(attempts), gain=gain, loss=loss)
