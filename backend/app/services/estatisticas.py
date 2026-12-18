"""Estatísticas de resultados e aberturas.

O banco conta as partidas agrupadas; aqui só somamos esses grupos.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.db.models import Game, GameAnalysis
from app.schemas import (
    AccuracySummary,
    ByColor,
    ColorSummary,
    DeltaState,
    Granularity,
    OpeningCount,
    OpeningList,
    OpeningRow,
    Summary,
    TimeClassRecord,
    Timeline,
    TimelinePoint,
)
from app.services.aberturas import UNKNOWN
from app.services.chave_classes import accuracy_key
from app.services.classes import GAME_ACCURACY_DIGITS
from app.services.indice import INDEX_VERSION

RECENT_DAYS = 30
EARLY_EXIT_PLIES = 10
MIN_DELTA_GAMES = 5
DAY_MAX_SPAN = 16
WEEK_MAX_SPAN = 112
MAX_POINTS = {"day": 120, "week": 104, "month": 24}


@dataclass(frozen=True)
class Filters:
    username: str
    date_from: date | None = None
    date_to: date | None = None
    time_class: str | None = None
    color: str | None = None

    def conditions(self) -> list:
        conditions = [Game.username == self.username.lower()]
        if self.date_from:
            conditions.append(Game.end_time >= datetime.combine(self.date_from, time.min))
        if self.date_to:  # inclusivo: até o último instante do dia
            conditions.append(Game.end_time <= datetime.combine(self.date_to, time.max))
        if self.time_class:
            conditions.append(Game.time_class == self.time_class)
        if self.color:
            conditions.append(Game.color == self.color)
        return conditions


def score(results: Counter) -> float | None:
    """Aproveitamento: (V + 0,5 E) / total."""
    total = results.total()
    if total == 0:
        return None
    return round((results["win"] + 0.5 * results["draw"]) / total, 4)


def record_fields(results: Counter) -> dict:
    """Campos V/E/D comuns às respostas. `results` conta "win", "draw" e "loss"."""
    return {
        "wins": results["win"],
        "draws": results["draw"],
        "losses": results["loss"],
        "score": score(results),
    }


def has_current_accuracy():
    return and_(GameAnalysis.status == "done", GameAnalysis.accuracy_key == accuracy_key())


def rounded_accuracy(value: float | None) -> float | None:
    return None if value is None else round(value, GAME_ACCURACY_DIGITS)


def accuracy_delta(
    recent: float | None, recent_games: int, previous: float | None, previous_games: int
) -> tuple[float | None, DeltaState]:
    if recent_games == 0:
        return None, "no_recent"
    if previous_games == 0:
        return None, "short_history"
    if min(recent_games, previous_games) < MIN_DELTA_GAMES:
        return None, "few_games"
    return rounded_accuracy(recent - previous), "ok"


def accuracy_summary(session: Session, filters: Filters) -> AccuracySummary:
    all_dates = replace(filters, date_from=None, date_to=None)
    last = session.scalar(select(func.max(Game.end_time)).where(*all_dates.conditions()))
    windows = {"average": and_(*filters.conditions())}
    if last is not None:
        end = last.date()
        recent_start = end - timedelta(days=RECENT_DAYS - 1)
        previous_start = recent_start - timedelta(days=RECENT_DAYS)
        previous_end = recent_start - timedelta(days=1)
        windows["recent"] = and_(*replace(all_dates, date_from=recent_start, date_to=end).conditions())
        windows["previous"] = and_(*replace(all_dates, date_from=previous_start, date_to=previous_end).conditions())

    columns = []
    for condition in windows.values():
        value = case((condition, GameAnalysis.accuracy_user))
        columns += [func.avg(value), func.count(value)]
    row = session.execute(
        select(*columns).select_from(Game).join(GameAnalysis).where(*all_dates.conditions(), has_current_accuracy())
    ).one()

    found = {name: (row[2 * index], row[2 * index + 1]) for index, name in enumerate(windows)}
    average, games = found["average"]
    recent, recent_games = found.get("recent", (None, 0))
    previous, previous_games = found.get("previous", (None, 0))
    delta, delta_state = accuracy_delta(recent, recent_games, previous, previous_games)
    return AccuracySummary(
        average=rounded_accuracy(average), games=games,
        recent=rounded_accuracy(recent), recent_games=recent_games,
        previous=rounded_accuracy(previous), previous_games=previous_games,
        delta=delta, delta_state=delta_state,
    )


def as_utc(value: datetime | None) -> datetime | None:
    return None if value is None else value.replace(tzinfo=UTC)


def get_summary(session: Session, filters: Filters) -> Summary:
    query = (
        select(
            Game.color, Game.opening_family, Game.result, Game.time_class,
            func.count(), func.min(Game.end_time), func.max(Game.end_time),
        )
        .where(*filters.conditions())
        .group_by(Game.color, Game.opening_family, Game.result, Game.time_class)
    )
    results = {"white": Counter(), "black": Counter()}
    openings = {"white": Counter(), "black": Counter()}
    time_classes: dict[str, Counter] = defaultdict(Counter)
    first_games, last_games = [], []
    for color, family, result, time_class, count, first, last in session.execute(query):
        results[color][result] += count
        time_classes[time_class][result] += count
        first_games.append(first)
        last_games.append(last)
        if family != UNKNOWN:  # não é uma abertura: não disputa a mais jogada
            openings[color][family] += count

    def color_summary(result_count: Counter, opening_count: Counter) -> dict:
        return {
            "total": result_count.total(),
            **record_fields(result_count),
            "most_played_opening": most_played(opening_count),
        }

    return Summary(
        **color_summary(results["white"] + results["black"], openings["white"] + openings["black"]),
        by_color=ByColor(
            white=ColorSummary(**color_summary(results["white"], openings["white"])),
            black=ColorSummary(**color_summary(results["black"], openings["black"])),
        ),
        first_game_at=as_utc(min(first_games, default=None)),
        last_game_at=as_utc(max(last_games, default=None)),
        by_time_class=[
            TimeClassRecord(time_class=name, total=counts.total(), **record_fields(counts))
            for name, counts in sorted(time_classes.items(), key=lambda item: (-item[1].total(), item[0]))
        ],
        accuracy=accuracy_summary(session, filters),
    )


def period_start(step: str, day: date) -> date:
    if step == "week":
        return day - timedelta(days=day.weekday())
    if step == "month":
        return day.replace(day=1)
    return day


def next_period(step: str, start: date) -> date:
    if step == "month":
        return (start + timedelta(days=31)).replace(day=1)
    return start + timedelta(days=7 if step == "week" else 1)


def calendar_periods(step: str, first: date, last: date) -> list[date]:
    periods = [period_start(step, first)]
    while (following := next_period(step, periods[-1])) <= last:
        periods.append(following)
    return periods


def automatic_step(span_days: int) -> str:
    if span_days <= DAY_MAX_SPAN:
        return "day"
    return "week" if span_days <= WEEK_MAX_SPAN else "month"


@dataclass
class PeriodTotals:
    results: Counter = field(default_factory=Counter)
    analyzed_games: int = 0
    accuracy_sum: float = 0.0
    accuracy_games: int = 0

    def point(self, start: date, end: date, partial: bool) -> TimelinePoint:
        accuracy = self.accuracy_sum / self.accuracy_games if self.accuracy_games else None
        return TimelinePoint(
            start=start,
            end=end,
            games=self.results.total(),
            score=score(self.results),
            analyzed_games=self.analyzed_games,
            accuracy=rounded_accuracy(accuracy),
            partial=partial,
        )


def get_timeline(session: Session, filters: Filters, granularity: Granularity, limit: int | None) -> Timeline:
    all_dates = replace(filters, date_from=None, date_to=None)
    day = func.date(Game.end_time)
    accuracy = case((has_current_accuracy(), GameAnalysis.accuracy_user))
    query = (
        select(
            day, Game.result, func.count(), func.count(case((GameAnalysis.status == "done", 1))),
            func.sum(accuracy), func.count(accuracy),
        )
        .select_from(Game)
        .outerjoin(GameAnalysis)
        .where(*all_dates.conditions())
        .group_by(day, Game.result)
    )
    rows = [(date.fromisoformat(text), *totals) for text, *totals in session.execute(query)]
    empty = Timeline(granularity=None, date_from=None, date_to=None, games=0, points=[], weeks=[])
    if not rows:
        return empty

    days_played = [row[0] for row in rows]
    start = max(filters.date_from or date.min, min(days_played))
    end = min(filters.date_to or date.max, max(days_played))
    inside = [row for row in rows if start <= row[0] <= end]
    if not inside:
        return empty

    step = automatic_step((end - start).days + 1) if granularity == "auto" else granularity
    max_points = min(MAX_POINTS[step], limit or MAX_POINTS[step])
    periods = calendar_periods(step, start, end)[-max_points:]
    start = max(start, periods[0])

    by_period = {period: PeriodTotals() for period in periods}
    for played_on, result, games, analyzed, accuracy_sum, accuracy_games in inside:
        totals = by_period.get(period_start(step, played_on))
        if totals is None:
            continue
        totals.results[result] += games
        totals.analyzed_games += analyzed
        totals.accuracy_sum += accuracy_sum or 0.0
        totals.accuracy_games += accuracy_games

    points = []
    for period, totals in by_period.items():
        last_day = next_period(step, period) - timedelta(days=1)
        points.append(totals.point(period, last_day, partial=period < start or last_day > end))
    return Timeline(
        granularity=step,
        date_from=start,
        date_to=end,
        games=sum(point.games for point in points),
        points=points,
        weeks=points,
    )


def most_played(openings: Counter) -> OpeningCount | None:
    if not openings:
        return None
    # Mais partidas primeiro; empate em ordem alfabética.
    name, games = min(openings.items(), key=lambda item: (-item[1], item[0]))
    return OpeningCount(name=name, games=games)


@dataclass(frozen=True)
class OpeningQuality:
    accuracy_sum: float = 0.0
    accuracy_games: int = 0
    indexed_games: int = 0
    theory_plies: int = 0
    early_exits: int = 0

    @property
    def accuracy(self) -> float | None:
        return rounded_accuracy(self.accuracy_sum / self.accuracy_games) if self.accuracy_games else None

    @property
    def theory_until_move(self) -> int | None:
        if not self.indexed_games:
            return None
        return (round(self.theory_plies / self.indexed_games) + 1) // 2


def opening_quality(session: Session, columns: list, conditions: list) -> dict[tuple, OpeningQuality]:
    indexed = Game.index_version == INDEX_VERSION
    accuracy = case((has_current_accuracy(), GameAnalysis.accuracy_user))
    early_exit = and_(indexed, Game.theory_exit_uci.is_not(None), Game.theory_plies < EARLY_EXIT_PLIES)
    query = (
        select(
            *columns,
            func.coalesce(func.sum(accuracy), 0.0),
            func.count(accuracy),
            func.count(case((indexed, 1))),
            func.coalesce(func.sum(case((indexed, Game.theory_plies))), 0),
            func.count(case((early_exit, 1))),
        )
        .select_from(Game)
        .outerjoin(GameAnalysis)
        .where(*conditions)
        .group_by(*columns)
    )
    size = len(columns)
    return {tuple(row[:size]): OpeningQuality(*row[size:]) for row in session.execute(query)}


def get_openings(
    session: Session, filters: Filters, group_by: str, min_games: int, limit: int
) -> OpeningList:
    name_column = Game.opening_family if group_by == "family" else Game.opening_name
    query = (
        select(name_column, Game.color, Game.eco, Game.result, func.count())
        .where(*filters.conditions())
        .group_by(name_column, Game.color, Game.eco, Game.result)
    )
    # Chave de cada linha da resposta: (nome da abertura, cor)
    results: dict[tuple, Counter] = defaultdict(Counter)
    eco_codes: dict[tuple, Counter] = defaultdict(Counter)
    for name, color, eco, result, count in session.execute(query):
        results[name, color][result] += count
        if eco:
            eco_codes[name, color][eco] += count

    quality = opening_quality(session, [name_column, Game.color], filters.conditions())
    rows = [
        OpeningRow(
            accuracy=quality[name, color].accuracy,
            theory_until_move=quality[name, color].theory_until_move,
            name=name,
            eco=most_common_code(eco_codes[name, color]),
            color=color,
            games=result_count.total(),
            **record_fields(result_count),
        )
        for (name, color), result_count in results.items()
        if result_count.total() >= min_games
    ]
    rows.sort(key=lambda row: (-row.games, row.name, row.color))
    return OpeningList(openings=rows[:limit])


def most_common_code(codes: Counter) -> str | None:
    if not codes:
        return None
    return min(codes.items(), key=lambda item: (-item[1], item[0]))[0]
