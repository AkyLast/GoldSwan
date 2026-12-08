"""Estatísticas dos erros do usuário, a partir dos lances já analisados."""

from collections import Counter
from datetime import UTC

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db.models import Game, GameAnalysis, Move
from app.schemas import (
    ColorErrorCounts,
    ErrorCount,
    ErrorCounts,
    ErrorsByColor,
    ErrorsByPhase,
    ErrorSummary,
    GameRef,
    MoveRef,
    Thresholds,
    WorstMove,
    WorstMoveList,
)
from app.services.classificador import (
    PHASES,
    THRESHOLDS,
    Evaluation,
    classify,
    loss_range,
    win_chance,
)
from app.services.estatisticas import Filters

# Nome do campo na resposta -> classificação
KINDS = {"inaccuracies": "inaccuracy", "mistakes": "mistake", "blunders": "blunder"}


def loss_condition(classification: str):
    lower, upper = loss_range(classification)
    condition = Move.win_chance_loss >= lower
    return condition if upper is None else condition & (Move.win_chance_loss < upper)


def error_fields(totals: Counter, games: int) -> dict:
    """Campos comuns aos blocos: lances do usuário e contagem de cada tipo de erro."""
    return {
        "user_moves": totals["user_moves"],
        **{
            kind: ErrorCount(count=totals[kind], per_game=round(totals[kind] / games, 2) if games else None)
            for kind in KINDS
        },
    }


def get_error_summary(session: Session, filters: Filters) -> ErrorSummary:
    conditions = filters.conditions()
    total_games = session.scalar(select(func.count()).select_from(Game).where(*conditions))

    # Partidas processadas por (cor, status)
    processed = Counter()
    query = (
        select(Game.color, GameAnalysis.status, func.count())
        .join(GameAnalysis)
        .where(*conditions)
        .group_by(Game.color, GameAnalysis.status)
    )
    for color, status, count in session.execute(query):
        processed[color, status] += count

    # Lances do usuário por (cor, fase). O banco conta; aqui só somamos os grupos.
    query = (
        select(
            Game.color,
            Move.phase,
            func.count().label("user_moves"),
            *[
                func.sum(case((loss_condition(name), 1), else_=0)).label(kind)
                for kind, name in KINDS.items()
            ],
        )
        .join(Game, Move.game_id == Game.id)
        .where(Move.color == Game.color, *conditions)
        .group_by(Game.color, Move.phase)
    )
    overall = Counter()
    by_phase = {phase: Counter() for phase in PHASES}
    by_color = {color: Counter() for color in ("white", "black")}
    for row in session.execute(query).mappings():
        counts = Counter({key: row[key] for key in ("user_moves", *KINDS)})
        for totals in (overall, by_phase[row["phase"]], by_color[row["color"]]):
            totals.update(counts)

    analyzed = processed["white", "done"] + processed["black", "done"]
    return ErrorSummary(
        total_games=total_games,
        analyzed_games=analyzed,
        failed_games=processed["white", "failed"] + processed["black", "failed"],
        thresholds=Thresholds(**THRESHOLDS),
        overall=ErrorCounts(**error_fields(overall, analyzed)),
        by_phase=ErrorsByPhase(
            **{phase: ErrorCounts(**error_fields(totals, analyzed)) for phase, totals in by_phase.items()}
        ),
        by_color=ErrorsByColor(
            **{
                color: ColorErrorCounts(
                    analyzed_games=processed[color, "done"],
                    **error_fields(totals, processed[color, "done"]),
                )
                for color, totals in by_color.items()
            }
        ),
    )


def get_worst_moves(
    session: Session, filters: Filters, phase: str | None, classification: str | None, limit: int
) -> WorstMoveList:
    conditions = [Move.color == Game.color, *filters.conditions()]
    if classification:
        conditions.append(loss_condition(classification))
    else:
        conditions.append(Move.win_chance_loss >= THRESHOLDS["inaccuracy"])
    if phase:
        conditions.append(Move.phase == phase)

    query = (
        select(Move, Game)
        .join(Game, Move.game_id == Game.id)
        .where(*conditions)
        .order_by(Move.win_chance_loss.desc(), Game.end_time.desc(), Game.id.desc(), Move.ply)
        .limit(limit)
    )
    return WorstMoveList(
        thresholds=Thresholds(**THRESHOLDS),
        moves=[to_worst_move(move, game) for move, game in session.execute(query)],
    )


def to_worst_move(move: Move, game: Game) -> WorstMove:
    before = Evaluation(move.eval_before_cp, move.eval_before_mate)
    after = Evaluation(move.eval_after_cp, move.eval_after_mate)
    return WorstMove(
        game=GameRef(
            id=game.id,
            url=game.url,
            end_time=game.end_time.replace(tzinfo=UTC),  # o banco guarda UTC sem fuso
            color=game.color,
            opponent=game.opponent,
            result=game.result,
            time_class=game.time_class,
            opening_name=game.opening_name,
        ),
        ply=move.ply,
        move_number=move.move_number,
        phase=move.phase,
        classification=classify(move.win_chance_loss),
        fen_before=move.fen_before,
        played=MoveRef(san=move.san, uci=move.uci),
        best=MoveRef(san=move.best_san, uci=move.best_uci) if move.best_uci else None,
        win_chance_before=round(win_chance(before, move.color), 1),
        win_chance_after=round(win_chance(after, move.color), 1),
        win_chance_loss=round(move.win_chance_loss, 1),
    )
