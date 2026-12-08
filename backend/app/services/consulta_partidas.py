"""Lista de partidas e detalhe de uma partida (tabuleiro).

`queue` é o retorno de AnalysisManager.queue_states(), lido ANTES do banco.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, defer

from app.db.models import Game, GameAnalysis, Move
from app.schemas import (
    EngineUsed,
    EvaluationOut,
    GameDetail,
    GameItem,
    GameList,
    GameMove,
    MoveRef,
    Thresholds,
    UserErrors,
)
from app.services.analise import read_pgn
from app.services.classificador import THRESHOLDS, Evaluation, classify, game_phase, win_chance
from app.services.estatisticas import Filters
from app.services.estatisticas_erros import KINDS, loss_condition


@dataclass(frozen=True)
class GameFilters:
    base: Filters  # usuário, período, controle de tempo e cor
    result: str | None = None
    opening: str | None = None
    opening_group: str = "family"
    analyzed: bool | None = None
    opponent: str | None = None

    def conditions(self) -> list:
        """Supõe a consulta com outer join em GameAnalysis."""
        conditions = self.base.conditions()
        if self.result:
            conditions.append(Game.result == self.result)
        if self.opening:
            column = Game.opening_family if self.opening_group == "family" else Game.opening_name
            conditions.append(column == self.opening)
        if self.analyzed is True:
            conditions.append(GameAnalysis.status == "done")
        elif self.analyzed is False:
            conditions.append(or_(GameAnalysis.status.is_(None), GameAnalysis.status != "done"))
        if self.opponent:
            # autoescape: "%" e "_" digitados são texto, não curingas do LIKE.
            conditions.append(Game.opponent.icontains(self.opponent, autoescape=True))
        return conditions


def analysis_state(game_id: int, db_status: str | None, queue: dict[int, str]) -> str:
    """A fila em memória vale mais que o banco (ex.: partida com falha pedida de novo)."""
    return queue.get(game_id) or db_status or "pending"


def user_errors(session: Session, game_ids: Iterable[int]) -> dict[int, UserErrors]:
    """Contagem de erros do usuário em várias partidas com UMA consulta."""
    query = (
        select(
            Move.game_id,
            *[
                func.sum(case((loss_condition(name), 1), else_=0)).label(kind)
                for kind, name in KINDS.items()
            ],
        )
        .join(Game, Move.game_id == Game.id)
        .where(Move.game_id.in_(game_ids), Move.color == Game.color)
        .group_by(Move.game_id)
    )
    return {
        row["game_id"]: UserErrors(**{kind: row[kind] for kind in KINDS})
        for row in session.execute(query).mappings()
    }


def to_item(game: Game, status: str, errors: dict[int, UserErrors]) -> GameItem:
    counts = None
    if status == "done":  # partida analisada sem lances do usuário: tudo zero
        counts = errors.get(game.id) or UserErrors(inaccuracies=0, mistakes=0, blunders=0)
    return GameItem(
        id=game.id,
        url=game.url,
        end_time=game.end_time.replace(tzinfo=UTC),
        color=game.color,
        opponent=game.opponent,
        user_rating=game.user_rating,
        opponent_rating=game.opponent_rating,
        result=game.result,
        time_class=game.time_class,
        time_control=game.time_control,
        rated=game.rated,
        eco=game.eco,
        opening_name=game.opening_name,
        opening_family=game.opening_family,
        analysis_status=status,
        errors=counts,
    )


def list_games(
    session: Session, filters: GameFilters, queue: dict[int, str], limit: int, offset: int
) -> GameList:
    """Sempre três consultas (total, página, erros), qualquer que seja o tamanho da página."""
    conditions = filters.conditions()
    total = session.scalar(
        select(func.count()).select_from(Game).outerjoin(GameAnalysis).where(*conditions)
    )
    rows = session.execute(
        select(Game, GameAnalysis.status)
        .outerjoin(GameAnalysis)
        .where(*conditions)
        .order_by(Game.end_time.desc(), Game.id.desc())
        .limit(limit)
        .offset(offset)
        .options(defer(Game.pgn), defer(Game.raw_json))  # colunas grandes que a lista não usa
    ).all()
    errors = user_errors(session, [game.id for game, _ in rows])
    return GameList(
        total=total,
        limit=limit,
        offset=offset,
        games=[to_item(game, analysis_state(game.id, status, queue), errors) for game, status in rows],
    )


def get_game_detail(session: Session, game: Game, queue: dict[int, str]) -> GameDetail:
    analysis = session.get(GameAnalysis, game.id)
    status = analysis_state(game.id, analysis.status if analysis else None, queue)

    analyzed: dict[int, Move] = {}
    engine = None
    if status == "done":
        rows = session.scalars(select(Move).where(Move.game_id == game.id))
        analyzed = {row.ply: row for row in rows}
        engine = EngineUsed(version=analysis.engine_version, depth=analysis.depth)

    return GameDetail(
        game=to_item(game, status, user_errors(session, [game.id])),
        engine=engine,
        thresholds=Thresholds(**THRESHOLDS),
        moves=build_moves(game, analyzed),
    )


def build_moves(game: Game, analyzed: dict[int, Move]) -> list[GameMove]:
    """Lances e FENs vêm do PGN; avaliações, das linhas já analisadas (se houver)."""
    board, moves, _readable = read_pgn(game.pgn)
    result = []
    for ply, move in enumerate(moves, start=1):
        # Tudo que depende da posição antes do lance é lido antes do push.
        mover = "white" if board.turn else "black"
        before = {
            "move_number": board.fullmove_number,
            "san": board.san(move),
            "fen_before": board.fen(),
            "phase": game_phase(board),
        }
        board.push(move)
        item = GameMove(
            ply=ply,
            color=mover,
            by_user=mover == game.color,
            uci=move.uci(),
            fen_after=board.fen(),
            **before,
        )
        if row := analyzed.get(ply):
            add_evaluation(item, row)
        result.append(item)
    return result


def add_evaluation(item: GameMove, row: Move) -> None:
    before = Evaluation(row.eval_before_cp, row.eval_before_mate)
    after = Evaluation(row.eval_after_cp, row.eval_after_mate)
    chance_after = win_chance(after, row.color)
    item.phase = row.phase
    item.eval_before = EvaluationOut(cp=before.cp, mate=before.mate)
    item.eval_after = EvaluationOut(cp=after.cp, mate=after.mate)
    item.best = MoveRef(san=row.best_san, uci=row.best_uci) if row.best_uci else None
    item.win_chance_before = round(win_chance(before, row.color), 1)
    item.win_chance_after = round(chance_after, 1)
    item.win_chance_loss = round(row.win_chance_loss, 1)
    item.classification = classify(row.win_chance_loss)
    item.user_win_chance_after = round(chance_after if item.by_user else 100 - chance_after, 1)
