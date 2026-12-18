import csv
import io
import logging
from collections.abc import Iterator

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.models import Game, GameAnalysis, Move
from app.services.estatisticas import Filters

logger = logging.getLogger(__name__)

PGN_BLOCK = 200
CSV_BLOCK = 2000
CSV_COLUMNS = (
    "game_id", "end_time", "ply", "move_number", "color", "san", "best_san", "eval_before_cp", "eval_before_mate",
    "eval_after_cp", "eval_after_mate", "win_chance_loss", "phase",
)
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


class ExportInterrupted(Exception):
    pass


def export_pgn(session_factory: sessionmaker, filters: Filters) -> Iterator[str]:
    query = select(Game.pgn).where(*filters.conditions()).order_by(Game.end_time, Game.id)
    with session_factory() as session:
        result = session.execute(query.execution_options(yield_per=PGN_BLOCK))
        for block in result.scalars().partitions():
            yield "".join(f"{pgn.strip()}\n\n" for pgn in block)


def safe_text(value: str | None) -> str | None:
    if value and value.startswith(FORMULA_STARTS):
        return "'" + value
    return value


def csv_text(rows: list) -> str:
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)
    return buffer.getvalue()


def csv_row(move) -> tuple:
    return (
        move.game_id, move.end_time.strftime("%Y-%m-%dT%H:%M:%SZ"), move.ply, move.move_number, move.color,
        safe_text(move.san), safe_text(move.best_san), move.eval_before_cp, move.eval_before_mate,
        move.eval_after_cp, move.eval_after_mate, move.win_chance_loss, move.phase,
    )


def export_analyses_csv(session_factory: sessionmaker, filters: Filters) -> Iterator[str]:
    query = (
        select(
            Move.game_id, Game.end_time, Move.ply, Move.move_number, Move.color, Move.san, Move.best_san,
            Move.eval_before_cp, Move.eval_before_mate, Move.eval_after_cp, Move.eval_after_mate,
            Move.win_chance_loss, Move.phase,
        )
        .select_from(Game)
        .join(GameAnalysis, GameAnalysis.game_id == Game.id)
        .join(Move, Move.game_id == Game.id)
        .where(GameAnalysis.status == "done", *filters.conditions())
        .order_by(Game.end_time, Game.id, Move.ply)
    )
    yield csv_text([CSV_COLUMNS])
    with session_factory() as session:
        result = session.connection().execute(query.execution_options(yield_per=CSV_BLOCK))
        for block in result.partitions():
            yield csv_text([csv_row(move) for move in block])


def guarded(chunks: Iterator[str]) -> Iterator[str]:
    try:
        yield from chunks
    except Exception as error:
        logger.error("exportação interrompida: %s", type(error).__name__)
        raise ExportInterrupted("exportação interrompida") from None
