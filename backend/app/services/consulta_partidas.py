"""Lista de partidas e detalhe de uma partida (tabuleiro).

`queue` é o retorno de AnalysisManager.queue_states() e `completion`, o de completion_states(),
lidos ANTES do banco.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC
from itertools import islice

import chess
from sqlalchemy import case, func, or_, select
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
    GameAnalysisFailure,
    GameAnalysisPlies,
    GameAnalysisState,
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
from app.services.analise import GameWork, read_pgn
from app.services.classes import (
    CLASS_ORDER,
    SACRIFICE_MIN_VALUE,
    ClassRules,
    MoveFacts,
    classify_move,
    count_classes,
    game_accuracy,
    has_unique_forced_mate,
    is_obvious_capture,
    is_sacrifice,
    second_margin,
)
from app.services.classificador import THRESHOLDS, Evaluation, classify, game_phase, win_chance
from app.services.chave_classes import accuracy_key, read_accuracy, read_counts, rules_key
from app.services.comparacao import StandingCache
from app.services.estatisticas import Filters
from app.services.estatisticas_erros import KINDS, loss_condition
from app.services.indice import INDEX_VERSION
from app.services.revisao import add_badges, annotate, insights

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


ETA_MIN_PLIES = 3
FAILURES = (
    ("o motor falhou", "engine_failed", "O motor falhou durante a análise."),
    ("PGN", "invalid_game", "A partida não pôde ser lida para análise."),
)
UNKNOWN_FAILURE = ("analysis_failed", "A análise não terminou.")


def failure_of(stored: str | None) -> GameAnalysisFailure:
    for prefix, code, message in FAILURES:
        if (stored or "").startswith(prefix):
            return GameAnalysisFailure(code=code, message=message)
    return GameAnalysisFailure(code=UNKNOWN_FAILURE[0], message=UNKNOWN_FAILURE[1])


def eta_of(work: GameWork) -> int | None:
    if work.plies_done is None or work.elapsed is None or work.plies_done < ETA_MIN_PLIES:
        return None
    return round(work.elapsed / work.plies_done * (work.plies_total - work.plies_done) * 1000)


def get_game_analysis(session: Session, game_id: int, work: GameWork | None) -> GameAnalysisState:
    analysis = session.get(GameAnalysis, game_id)
    stored = analysis.status if analysis else None
    status = work.state if work and not work.completing else stored or "pending"
    progress = None
    if work and work.plies_total is not None:
        progress = GameAnalysisPlies(plies_done=work.plies_done, plies_total=work.plies_total)
    return GameAnalysisState(
        game_id=game_id,
        analysis_status=status,
        reanalysis=work.state if work and work.completing else None,
        review_available=status == "done" and analysis.analysis_version >= 2,
        queue_position=work.position if work else None,
        progress=progress,
        eta_ms=eta_of(work) if work else None,
        error=failure_of(analysis.error) if status == "failed" else None,
    )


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
    standing_cache: StandingCache | None = None,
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

    boards: list[chess.Board] = []
    moves = build_moves(game, analyzed, version or 1, rules, boards)
    annotate(moves, boards, analyzed, game.theory_plies if game.index_version == INDEX_VERSION else 0)
    review = build_review(moves, available=version is not None and version >= 2)
    classes = ClassCounts(**review.counts.model_dump()) if review.counts else None  # a mesma conta da lista
    item = to_item(
        game, status, user_errors(session, [game.id]), version, (completion or {}).get(game.id), classes,
        move_count=last_move_number(game.pgn[-PGN_TAIL:]),
    )
    accuracy = accuracy_of(game, analyzed) if status == "done" else None
    summary = None
    if review.available:
        others = (standing_cache or StandingCache()).others(session, game.username, game.id)
        summary = insights(moves, boards, analyzed, game.color, accuracy.user, others)
    add_badges(moves, boards, summary.highlights if summary else [])
    return GameDetail(
        game=item.model_copy(update={"accuracy": accuracy}),
        engine=engine,
        thresholds=Thresholds(**THRESHOLDS),
        class_rules=ClassRulesOut(order=list(CLASS_ORDER), **vars(rules)),
        review=review,
        moves=moves,
        insights=summary,
    )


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


def is_forced(board: chess.Board) -> bool:
    return len(list(islice(board.legal_moves, 2))) == 1


def build_moves(
    game: Game, analyzed: dict[int, Move], version: int = 1, rules: ClassRules = ClassRules(),
    boards: list[chess.Board] | None = None,
) -> list[GameMove]:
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
        if boards is not None:
            boards.append(board.copy(stack=False))
        reviewed = version >= 2 and ply in analyzed and (analyzed[ply].sacrifice_value or 0) >= SACRIFICE_MIN_VALUE
        legal_moves = board.legal_moves.count() if reviewed else None
        king_move = reviewed and board.piece_type_at(move.from_square) == chess.KING
        forced = version >= 2 and ply in analyzed and is_forced(board)
        obvious = is_obvious_capture(board, move, previous_capture)
        previous_capture = move.to_square if board.is_capture(move) else None
        board.push(move)
        item = GameMove(
            ply=ply,
            color=mover,
            by_user=mover == game.color,
            uci=move.uci(),
            fen_after=board.fen(),
            forced=forced,
            **before,
        )
        if row := analyzed.get(ply):
            add_evaluation(item, row)
            if version >= 2:
                add_review(item, row, rules, obvious, previous_loss, legal_moves, king_move)
            previous_loss = item.win_chance_loss if item.move_class == "brilliant" else row.win_chance_loss
        else:
            previous_loss = None
        result.append(item)
    return result


def add_review(
    item: GameMove, row: Move, rules: ClassRules, obvious_capture: bool, opponent_loss: float | None,
    legal_moves: int | None = None, king_move: bool = False,
) -> None:
    """Classe do lance (as nove), calculada dos fatos gravados e dos cortes de agora."""
    before = Evaluation(row.eval_before_cp, row.eval_before_mate)
    after = Evaluation(row.eval_after_cp, row.eval_after_mate)
    margin = None
    second = None
    if row.eval_second_cp is not None or row.eval_second_mate is not None:
        second = Evaluation(row.eval_second_cp, row.eval_second_mate)
        margin = second_margin(before, second, row.color)
        item.eval_second = EvaluationOut(cp=second.cp, mate=second.mate)
        item.second_margin = round(margin, 1)
        item.only_move = margin >= rules.great_margin
    item.sacrifice_value = row.sacrifice_value
    item.sacrifice_loss = None if row.sacrifice_loss is None else round(row.sacrifice_loss, 1)
    item.sacrifice_depth = row.sacrifice_depth
    facts = MoveFacts(
        loss=row.win_chance_loss,
        chance_before=win_chance(before, row.color),
        chance_after=win_chance(after, row.color),
        played_best=row.uci == row.best_uci,
        second_margin=margin,
        sacrifice_value=row.sacrifice_value,
        obvious_capture=obvious_capture,
        opponent_loss=opponent_loss,
        legal_moves=legal_moves,
        king_move=king_move,
        sacrifice_loss=row.sacrifice_loss,
        sacrifice_depth=row.sacrifice_depth,
        forced_mate=row.uci == row.best_uci and has_unique_forced_mate(before, second, row.color),
    )
    item.is_sacrifice = is_sacrifice(facts, rules)
    item.move_class = classify_move(facts, rules)
    if item.move_class == "brilliant":
        item.win_chance_loss = item.sacrifice_loss
        item.classification = None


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
