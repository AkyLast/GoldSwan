"""Estatísticas de resultados e aberturas.

O banco conta as partidas agrupadas; aqui só somamos esses grupos.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Game
from app.schemas import (
    ByColor,
    ColorSummary,
    OpeningCount,
    OpeningList,
    OpeningRow,
    Summary,
)
from app.services.aberturas import UNKNOWN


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


def get_summary(session: Session, filters: Filters) -> Summary:
    query = (
        select(Game.color, Game.opening_family, Game.result, func.count())
        .where(*filters.conditions())
        .group_by(Game.color, Game.opening_family, Game.result)
    )
    results = {"white": Counter(), "black": Counter()}
    openings = {"white": Counter(), "black": Counter()}
    for color, family, result, count in session.execute(query):
        results[color][result] += count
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
