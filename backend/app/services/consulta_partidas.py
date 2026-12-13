"""Lista de partidas e detalhe de uma partida (tabuleiro).

`queue` é o retorno de AnalysisManager.queue_states() e `completion`, o de completion_states(),
lidos ANTES do banco.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, defer

from app.db.models import Game, GameAnalysis, Move
from app.schemas import (
    Accuracy,
    BookCounts,
    ClassCounts,
    ClassesIndex,
    ClassRulesOut,
    EngineUsed,
    EvaluationOut,
    GameDetail,
    GameItem,
    GameList,
    GameMove,
    MoveRef,
    Review,
    ReviewCounts,
    Thresholds,
    UserErrors,
)
from app.services.analise import read_pgn
from app.services.classes import (
    CLASS_ORDER,
    SACRIFICE_MIN_VALUE,
    ClassRules,
    MoveFacts,
    classify_move,
    count_classes,
    game_accuracy,
    is_obvious_capture,
    second_margin,
)
from app.services.classificador import PHASES, THRESHOLDS, Evaluation, classify, game_phase, win_chance
from app.services.chave_classes import accuracy_key, read_accuracy, read_counts, rules_key
from app.services.estatisticas import Filters, has_current_accuracy
from app.services.estatisticas_erros import KINDS, loss_condition
from app.services.indice import INDEX_VERSION
from app.services.revisao import annotate, insights

PGN_TAIL = 400
PGN_COMMENT = re.compile(r"\{[^}]*\}")
PGN_MOVE_NUMBER = re.compile(r"(\d+)\.")


@dataclass(frozen=True)
class GameFilters:
    base: Filters  # usuário, período, controle de tempo e cor
    result: str | None = None
    opening: str | None = None
    opening_group: str = "family"
    analyzed: bool | None = None
    opponent: str | None = None
    q: str | None = None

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
        if self.q:
            columns = (Game.opponent, Game.opening_name, Game.opening_family)
            conditions.append(or_(*[column.icontains(self.q, autoescape=True) for column in columns]))
        return conditions


def last_move_number(tail: str) -> int:
    text = PGN_COMMENT.sub(" ", tail)
    text = text[text.rfind("}") + 1 :]
    text = text[text.rfind("]") + 1 :]
    numbers = PGN_MOVE_NUMBER.findall(text)
    return int(numbers[-1]) if numbers else 0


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


def to_item(
    game: Game,
    status: str,
    errors: dict[int, UserErrors],
    version: int | None = None,
    reanalysis: str | None = None,
    classes: ClassCounts | None = None,
    accuracy: Accuracy | None = None,
    move_count: int = 0,
) -> GameItem:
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
        move_count=move_count,
        analysis_status=status,
        errors=counts,
        analysis_version=version if status == "done" else None,
        reanalysis=reanalysis,
        classes=classes if status == "done" else None,
        accuracy=accuracy if status == "done" else None,
    )


def list_games(
    session: Session, filters: GameFilters, queue: dict[int, str], limit: int, offset: int,
    completion: dict[int, str] | None = None, rules: ClassRules = ClassRules(),
    classes_index: ClassesIndex | None = None,
) -> GameList:
    """Sempre as mesmas consultas (total, página, erros; e a do `classes_index`, feita por quem chama),
    qualquer que seja o tamanho da página: as classes vêm guardadas em `game_analyses`, junto com a página."""
    current_key = rules_key(rules)
    current_accuracy_key = accuracy_key()
    completion = completion or {}
    conditions = filters.conditions()
    total = session.scalar(
        select(func.count()).select_from(Game).outerjoin(GameAnalysis).where(*conditions)
    )
    rows = session.execute(
        select(
            Game, GameAnalysis.status, GameAnalysis.analysis_version,
            GameAnalysis.class_counts, GameAnalysis.class_counts_key,
            GameAnalysis.accuracy_user, GameAnalysis.accuracy_opponent, GameAnalysis.accuracy_key,
            func.substr(Game.pgn, -PGN_TAIL),
        )
        .outerjoin(GameAnalysis)
        .where(*conditions)
        .order_by(Game.end_time.desc(), Game.id.desc())
        .limit(limit)
        .offset(offset)
        .options(defer(Game.pgn), defer(Game.raw_json))  # colunas grandes que a lista não usa
    ).all()
    ids = [game.id for game, *_rest in rows]
    errors = user_errors(session, ids)
    return GameList(
        total=total,
        limit=limit,
        offset=offset,
        games=[
            to_item(
                game, analysis_state(game.id, status, queue), errors, version, completion.get(game.id),
                read_counts(stored, key, current_key) if (version or 1) >= 2 else None,
                read_accuracy(user_accuracy, opponent_accuracy, stored_accuracy_key, current_accuracy_key),
                last_move_number(tail),
            )
            for game, status, version, stored, key, user_accuracy, opponent_accuracy, stored_accuracy_key, tail in rows
        ],
        classes_index=classes_index or ClassesIndex(state="idle", pending_games=0),
    )


def get_game_detail(
    session: Session, game: Game, queue: dict[int, str],
    rules: ClassRules = ClassRules(), completion: dict[int, str] | None = None,
) -> GameDetail:
    analysis = session.get(GameAnalysis, game.id)
    status = analysis_state(game.id, analysis.status if analysis else None, queue)

    analyzed: dict[int, Move] = {}
    engine = None
    version = None
    if status == "done":
        rows = session.scalars(select(Move).where(Move.game_id == game.id))
        analyzed = {row.ply: row for row in rows}
        engine = EngineUsed(version=analysis.engine_version, depth=analysis.depth)
        version = analysis.analysis_version

    moves = build_moves(game, analyzed, version or 1, rules)
    annotate(moves, analyzed, game.theory_plies if game.index_version == INDEX_VERSION else 0)
    review = build_review(moves, available=version is not None and version >= 2)
    classes = ClassCounts(**review.counts.model_dump()) if review.counts else None  # a mesma conta da lista
    item = to_item(
        game, status, user_errors(session, [game.id]), version, (completion or {}).get(game.id), classes,
        move_count=last_move_number(game.pgn[-PGN_TAIL:]),
    )
    accuracy = accuracy_of(game, analyzed) if status == "done" else None
    summary = None
    if review.available:
        others = other_games_measures(session, game)
        summary = insights(moves, analyzed, game.color, accuracy.user, others)
    return GameDetail(
        game=item.model_copy(update={"accuracy": accuracy}),
        engine=engine,
        thresholds=Thresholds(**THRESHOLDS),
        class_rules=ClassRulesOut(order=list(CLASS_ORDER), **vars(rules)),
        review=review,
        moves=moves,
        insights=summary,
    )


def other_games_measures(session: Session, game: Game) -> list:
    phase_losses = [func.avg(case((Move.phase == phase, Move.win_chance_loss))).label(phase) for phase in PHASES]
    query = (
        select(
            GameAnalysis.accuracy_user.label("accuracy"),
            *phase_losses,
            func.sum(case((loss_condition("blunder"), 1), else_=0)).label("blunders"),
        )
        .select_from(Game)
        .join(GameAnalysis)
        .join(Move, and_(Move.game_id == Game.id, Move.color == Game.color))
        .where(Game.username == game.username, Game.id != game.id, has_current_accuracy())
        .group_by(Game.id)
    )
    return session.execute(query).mappings().all()


def accuracy_of(game: Game, analyzed: dict[int, Move]) -> Accuracy:
    mine = [row.win_chance_loss for row in analyzed.values() if row.color == game.color]
    theirs = [row.win_chance_loss for row in analyzed.values() if row.color != game.color]
    return Accuracy(user=game_accuracy(mine), opponent=game_accuracy(theirs))


def build_review(moves: list[GameMove], available: bool) -> Review:
    book = BookCounts(
        user=sum(move.in_book for move in moves if move.by_user),
        opponent=sum(move.in_book for move in moves if not move.by_user),
    )
    if not available:
        return Review(available=False, counts=None, book=book, counts_off_book=None)
    return Review(
        available=True,
        counts=review_counts(moves),
        book=book,
        counts_off_book=review_counts([move for move in moves if not move.in_book]),
    )


def review_counts(moves: list[GameMove]) -> ReviewCounts:
    return ReviewCounts(
        user=count_classes([move.move_class for move in moves if move.by_user and move.move_class]),
        opponent=count_classes([move.move_class for move in moves if not move.by_user and move.move_class]),
    )


def build_moves(game: Game, analyzed: dict[int, Move], version: int = 1, rules: ClassRules = ClassRules()) -> list[GameMove]:
    """Lances e FENs vêm do PGN; avaliações, das linhas já analisadas (se houver)."""
    board, moves, _readable = read_pgn(game.pgn)
    result = []
    previous_capture: int | None = None
    previous_loss: float | None = None
    for ply, move in enumerate(moves, start=1):
        # Tudo que depende da posição antes do lance é lido antes do push.
        mover = "white" if board.turn else "black"
        before = {
            "move_number": board.fullmove_number,
            "san": board.san(move),
            "fen_before": board.fen(),
            "phase": game_phase(board),
        }
        obvious = is_obvious_capture(board, move, previous_capture)
        previous_capture = move.to_square if board.is_capture(move) else None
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
            if version >= 2:
                add_review(item, row, rules, obvious, previous_loss)
            previous_loss = row.win_chance_loss
        else:
            previous_loss = None
        result.append(item)
    return result


def add_review(
    item: GameMove, row: Move, rules: ClassRules, obvious_capture: bool, opponent_loss: float | None
) -> None:
    """Classe do lance (as nove), calculada dos fatos gravados e dos cortes de agora."""
    before = Evaluation(row.eval_before_cp, row.eval_before_mate)
    after = Evaluation(row.eval_after_cp, row.eval_after_mate)
    margin = None
    if row.eval_second_cp is not None or row.eval_second_mate is not None:
        second = Evaluation(row.eval_second_cp, row.eval_second_mate)
        margin = second_margin(before, second, row.color)
        item.eval_second = EvaluationOut(cp=second.cp, mate=second.mate)
        item.second_margin = round(margin, 1)
        item.only_move = margin >= rules.great_margin
    item.sacrifice_value = row.sacrifice_value
    item.is_sacrifice = (
        None
        if row.sacrifice_value is None
        else row.sacrifice_value >= SACRIFICE_MIN_VALUE and row.win_chance_loss < rules.excellent_loss
    )
    item.move_class = classify_move(
        MoveFacts(
            loss=row.win_chance_loss,
            chance_before=win_chance(before, row.color),
            chance_after=win_chance(after, row.color),
            played_best=row.uci == row.best_uci,
            second_margin=margin,
            sacrifice_value=row.sacrifice_value,
            obvious_capture=obvious_capture,
            opponent_loss=opponent_loss,
        ),
        rules,
    )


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
