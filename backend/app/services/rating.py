from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Game, Puzzle, PuzzleAttempt

K = 16
BASE_RATING = 1200
DIFFICULTY_OFFSET = {"easy": -150, "medium": 0, "hard": 150}
HARD_MATE_MOVES = 3
MIN_ATTEMPTS = 5
MAX_BOX = 5
CATALOG_KIND = "lichess"


def difficulty_of(theme: str, color: str, best_mate: int | None) -> str:
    winning_mate = best_mate is not None and best_mate != 0 and (best_mate > 0) == (color == "white")
    if theme == "hanging" or (winning_mate and abs(best_mate) == 1):
        return "easy"
    if theme == "other" or (winning_mate and abs(best_mate) >= HARD_MATE_MOVES):
        return "hard"
    return "medium"


def points_of(user_rating: int | None, difficulty: str) -> int:
    return (user_rating or BASE_RATING) + DIFFICULTY_OFFSET[difficulty]


def delta_of(rating: float, points: int, hit: bool) -> float:
    expected = 1 / (1 + 10 ** ((points - rating) / 400))
    return K * ((1 if hit else 0) - expected)


@dataclass(frozen=True, slots=True)
class Attempt:
    puzzle_id: int
    day: date
    result: str
    theme: str
    phase: str
    points: int
    start: int
    box: int
    duration_ms: int | None = None
    threat_ignored: bool | None = None

    @property
    def hit(self) -> bool:
        return self.result == "correct"


def load_attempts(session: Session, username: str) -> list[Attempt]:
    query = (
        select(
            PuzzleAttempt.puzzle_id, PuzzleAttempt.attempted_on, PuzzleAttempt.result, Puzzle.theme, Puzzle.phase,
            Puzzle.color, Puzzle.eval_best_mate, Game.user_rating, PuzzleAttempt.duration_ms,
            PuzzleAttempt.threat_ignored,
        )
        .join(Puzzle, Puzzle.id == PuzzleAttempt.puzzle_id)
        .join(Game, Game.id == Puzzle.game_id)
        .where(Game.username == username.lower(), PuzzleAttempt.counted.is_(True))
        .order_by(PuzzleAttempt.attempted_at, PuzzleAttempt.id)
    )
    boxes: dict[int, int] = {}
    attempts = []
    for puzzle_id, day, result, theme, phase, color, best_mate, user_rating, duration_ms, threat_ignored in session.execute(query):
        box = boxes.get(puzzle_id, 1)
        attempts.append(Attempt(
            puzzle_id=puzzle_id, day=day, result=result, theme=theme, phase=phase,
            points=points_of(user_rating, difficulty_of(theme, color, best_mate)),
            start=user_rating or BASE_RATING, box=box, duration_ms=duration_ms, threat_ignored=threat_ignored,
        ))
        if result == "correct":
            boxes[puzzle_id] = min(box + 1, MAX_BOX)
        elif result != "hinted":
            boxes[puzzle_id] = 1
    return attempts


def load_catalog_attempts(session: Session, username: str) -> list[Attempt]:
    query = (
        select(
            PuzzleAttempt.puzzle_id, PuzzleAttempt.attempted_on, PuzzleAttempt.result, Puzzle.theme, Puzzle.phase,
            Puzzle.source_rating,
        )
        .join(Puzzle, Puzzle.id == PuzzleAttempt.puzzle_id)
        .where(Puzzle.kind == CATALOG_KIND, Puzzle.owner == username.lower(), PuzzleAttempt.counted.is_(True))
        .order_by(PuzzleAttempt.attempted_at, PuzzleAttempt.id)
    )
    return [
        Attempt(puzzle_id, day, result, theme, phase, points=rating, start=BASE_RATING, box=1)
        for puzzle_id, day, result, theme, phase, rating in session.execute(query)
    ]


def history(attempts: list[Attempt]) -> list[tuple[date, float]]:
    if not attempts:
        return []
    rating = float(attempts[0].start)
    steps = []
    for attempt in attempts:
        rating += delta_of(rating, attempt.points, attempt.hit)
        steps.append((attempt.day, rating))
    return steps


def current_rating(attempts: list[Attempt]) -> int | None:
    steps = history(attempts)
    return round(steps[-1][1]) if steps else None


def rating_until(steps: list[tuple[date, float]], day: date) -> int | None:
    reached = [rating for when, rating in steps if when <= day]
    return round(reached[-1]) if reached else None


def ratings_by(attempts: list[Attempt], key: Callable[[Attempt], object]) -> dict:
    groups = defaultdict(list)
    for attempt in attempts:
        groups[key(attempt)].append(attempt)
    return {name: current_rating(rows) for name, rows in groups.items() if len(rows) >= MIN_ATTEMPTS}


def rating_summary(attempts: list[Attempt], today: date, first_day: date) -> dict:
    steps = history(attempts)
    current = round(steps[-1][1]) if steps else None
    before = rating_until(steps, first_day - timedelta(days=1))
    if before is None and attempts:
        before = attempts[0].start
    ends = [today - timedelta(days=7 * back) for back in range(11, -1, -1)]
    return {
        "current": current,
        "delta": None if current is None else current - before,
        "weekly": [{"date": end, "rating": rating_until(steps, end)} for end in ends],
    }


def preview(attempts: list[Attempt], points: int, start: int) -> tuple[int, int]:
    steps = history(attempts)
    rating = steps[-1][1] if steps else float(start)
    return round(delta_of(rating, points, True)), round(delta_of(rating, points, False))
