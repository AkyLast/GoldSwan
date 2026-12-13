"""Estatísticas de resultados e aberturas.

O banco conta as partidas agrupadas; aqui só somamos esses grupos.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.db.models import Game, GameAnalysis
from app.schemas import (
    AccuracySummary,
    ByColor,
    ColorSummary,
    OpeningCount,
    OpeningList,
    OpeningRow,
    Summary,
    TimeClassRecord,
    Timeline,
    TimelineWeek,
)
from app.services.aberturas import UNKNOWN
from app.services.chave_classes import accuracy_key
from app.services.classes import GAME_ACCURACY_DIGITS

RECENT_DAYS = 30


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
    return AccuracySummary(
        average=rounded_accuracy(average), games=games,
        recent=rounded_accuracy(recent), recent_games=recent_games,
        previous=rounded_accuracy(previous), previous_games=previous_games,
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


def get_timeline(session: Session, filters: Filters, weeks: int) -> Timeline:
    day = func.date(Game.end_time)
    accuracy = case((has_current_accuracy(), GameAnalysis.accuracy_user))
    query = (
        select(
            day, Game.result, func.count(), func.count(case((GameAnalysis.status == "done", 1))),
            func.sum(accuracy), func.count(accuracy),
        )
        .select_from(Game)
        .outerjoin(GameAnalysis)
        .where(*filters.conditions())
        .group_by(day, Game.result)
    )
    rows = session.execute(query).all()
    if not rows:
        return Timeline(weeks=[])

    end = max(date.fromisoformat(row[0]) for row in rows)
    newest_first = [Counter() for _ in range(weeks)]
    analyzed, accuracy_sum, accuracy_games = [0] * weeks, [0.0] * weeks, [0] * weeks
    for text, result, games, done, total, counted in rows:
        week = (end - date.fromisoformat(text)).days // 7
        if week < weeks:
            newest_first[week][result] += games
            analyzed[week] += done
            accuracy_sum[week] += total or 0.0
            accuracy_games[week] += counted

    return Timeline(
        weeks=[
            TimelineWeek(
                start=end - timedelta(days=7 * week + 6),
                end=end - timedelta(days=7 * week),
                games=newest_first[week].total(),
                score=score(newest_first[week]),
                analyzed_games=analyzed[week],
                accuracy=rounded_accuracy(accuracy_sum[week] / accuracy_games[week]) if accuracy_games[week] else None,
            )
            for week in reversed(range(weeks))
        ]
    )


def most_played(openings: Counter) -> OpeningCount | None:
    if not openings:
        return None
    # Mais partidas primeiro; empate em ordem alfabética.
    name, games = min(openings.items(), key=lambda item: (-item[1], item[0]))
    return OpeningCount(name=name, games=games)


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

    rows = [
        OpeningRow(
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
