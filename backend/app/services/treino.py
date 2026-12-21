"""Treino: tentativas, caixas de Leitner, fila do dia, trilhas e estatísticas.

As regras estão em docs/API.md, "Repetição espaçada", "Data" e "Trilhas e desbloqueio".
Tudo que depende de "hoje" recebe a data de fora (`today`): o servidor nunca lê o relógio aqui.

Para a lista, a fila e o mapa, `load_overview` traz UMA linha leve por puzzle (sem o texto pesado,
por Core, sem objetos do ORM) e o resto é feito em Python, deixando as regras (desbloqueio, ordem da
fila) escritas em um lugar só. Medido com 10 mil puzzles: cerca de 0,2 s por rota de lista (o SQL cru já
gasta ~0,09 s só para trazer as linhas; o ORM custava quase o dobro). Passar disso pede paginar no SQL.
O detalhe de UM puzzle não carrega os 10 mil: `load_single` pergunta ao banco só a posição dele na trilha.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from statistics import median

import chess
from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.db.models import Game, GameAnalysis, Move, Puzzle, PuzzleAttempt, TrainingProgress
from app.schemas import (
    DayStats,
    ErrorReason,
    MapCoverage,
    MapTotals,
    MoveRef,
    PuzzleAttemptResult,
    PuzzleGame,
    PuzzleItem,
    PuzzleOpening,
    PuzzleProgress,
    PuzzleRating,
    Trail,
    TrailStates,
    TrainingMap,
    TrainingStats,
    ThemeStats,
    BoxStats,
    DailyPuzzle,
    GoalProgress,
    Journey,
    JourneyNode,
    PhaseStats,
    ThemeOverview,
    ThemePhaseStats,
    TrainingRating,
    TrainingThemes,
    UnlockRule,
)
from app.services.aberturas import Theory
from app.services.ameaca import ignores_threat
from app.services.classificador import PHASES, classify
from app.services.rating import (
    BASE_RATING,
    CATALOG_KIND,
    MAX_BOX,
    Attempt,
    current_rating,
    difficulty_of,
    load_attempts,
    load_catalog_attempts,
    points_of,
    preview,
    rating_summary,
    ratings_by,
)
from app.services.recordes import records_of
from app.services.temas import THEMES

# Dias até a próxima revisão, por caixa.
INTERVALS = {1: 1, 2: 3, 3: 7, 4: 14, 5: 30}
NEW_PER_DAY = 5
UNLOCK_INITIAL = 5  # puzzles liberados numa trilha nova
UNLOCK_STEP = 5  # quantos a mais a cada...
UNLOCK_PER_SOLVED = 3  # ...3 puzzles resolvidos

DAILY_GOAL = 8
WEEK_CHALLENGE = 20
NODES_DONE = 5
NODES_AHEAD = 10

ERROR_REASONS = ("too_fast", "ignored_threat", "short_calc")
MIN_CORRECT_FOR_FAST = 5

STATE_OF_BOX = {1: "learning", 2: "reviewing", 3: "reviewing", 4: "reviewing", 5: "mastered"}


class IllegalMove(Exception):
    pass


class MalformedMove(Exception):
    pass


@dataclass(frozen=True, slots=True)
class PuzzleRow:
    """O mínimo de um puzzle para filtrar, ordenar e aplicar as regras do treino."""

    id: int
    kind: str
    game_id: int | None
    phase: str
    theme: str
    loss: float | None
    epd: str
    family: str | None
    end_time: datetime | None
    box: int | None  # None: novo
    due_on: date | None
    attempts: int
    hits: int
    first_seen_on: date | None
    last_on: date | None  # último dia com tentativa contada
    difficulty: str
    rating: int

    @property
    def state(self) -> str:
        return "new" if self.box is None else STATE_OF_BOX[self.box]

    def is_due(self, today: date) -> bool:
        return self.due_on is not None and self.due_on <= today


@dataclass
class TrailInfo:
    phase: str
    theme: str
    rows: list[PuzzleRow]  # na ordem de desbloqueio: maior perda primeiro, depois id
    solved: int = 0
    unlocked: int = 0


@dataclass
class Overview:
    rows: list[PuzzleRow]
    trails: dict[tuple[str, str], TrailInfo] = field(default_factory=dict)
    locked: set[int] = field(default_factory=set)
    theme_rank: dict[str, int] = field(default_factory=dict)


def unlocked_count(total: int, solved: int) -> int:
    return min(total, UNLOCK_INITIAL + UNLOCK_STEP * (solved // UNLOCK_PER_SOLVED))


def trail_order(row: PuzzleRow) -> tuple:
    return (row.loss is None, -(row.loss or 0.0), row.id)


def ready_rows_query(username: str):
    """Linhas leves dos puzzles `ready` do usuário, de partidas com análise `done`.

    Puzzle de partida cuja análise deixou de ser `done` (reanálise que falhou) some daqui, e volta
    sozinho quando a análise voltar.
    """
    return (
        select(
            Puzzle.id, Puzzle.kind, Puzzle.game_id, Puzzle.phase, Puzzle.theme, Puzzle.loss, Puzzle.epd,
            Game.opening_family, Game.end_time,
            TrainingProgress.box, TrainingProgress.due_on, TrainingProgress.attempts,
            TrainingProgress.hits, TrainingProgress.first_seen_on, TrainingProgress.last_counted_on,
            Puzzle.color, Puzzle.eval_best_mate, Game.user_rating,
        )
        .select_from(Puzzle)
        .join(Game, Game.id == Puzzle.game_id)
        .join(GameAnalysis, and_(GameAnalysis.game_id == Game.id, GameAnalysis.status == "done"))
        .outerjoin(TrainingProgress, TrainingProgress.puzzle_id == Puzzle.id)
        .where(Game.username == username.lower(), Puzzle.status == "ready")
    )


def to_row(values) -> PuzzleRow:
    difficulty = difficulty_of(values[4], values[15], values[16])
    return PuzzleRow(
        *values[:11], values[11] or 0, values[12] or 0, *values[13:15], difficulty, points_of(values[17], difficulty)
    )


def load_overview(session: Session, username: str) -> Overview:
    # Core (session.connection()), não session.execute: pula a camada de objetos do ORM, que
    # custava quase metade do tempo com 10 mil linhas.
    rows = [to_row(values) for values in session.connection().execute(ready_rows_query(username))]

    overview = Overview(rows)
    for row in rows:
        trail = overview.trails.setdefault((row.phase, row.theme), TrailInfo(row.phase, row.theme, []))
        trail.rows.append(row)
    for trail in overview.trails.values():
        trail.rows.sort(key=trail_order)
        trail.solved = sum(1 for row in trail.rows if row.hits > 0)
        trail.unlocked = unlocked_count(len(trail.rows), trail.solved)
        overview.locked.update(row.id for row in trail.rows[trail.unlocked:])

    # Tema em que mais erra = o que tem mais puzzles (cada um é um erro real). "Outro" por último.
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.theme] = counts.get(row.theme, 0) + 1
    ordered = sorted(counts, key=lambda theme: (theme == "other", -counts[theme], theme))
    overview.theme_rank = {theme: position for position, theme in enumerate(ordered)}
    return overview


def load_single(session: Session, username: str, puzzle_id: int) -> tuple[PuzzleRow, bool] | None:
    """Um puzzle e se está trancado, sem carregar os outros: conta só a trilha dele no banco."""
    values = session.connection().execute(ready_rows_query(username).where(Puzzle.id == puzzle_id)).first()
    if values is None:
        return None
    row = to_row(values)
    if row.loss is None:  # sem perda ordena depois de todos que têm
        before = or_(Puzzle.loss.is_not(None), and_(Puzzle.loss.is_(None), Puzzle.id < row.id))
    else:  # mesma ordem de `trail_order`: maior perda primeiro, depois id
        before = or_(Puzzle.loss > row.loss, and_(Puzzle.loss == row.loss, Puzzle.id < row.id))
    total, solved, position = session.connection().execute(
        select(
            func.count(),
            func.coalesce(func.sum(case((TrainingProgress.hits > 0, 1), else_=0)), 0),
            func.coalesce(func.sum(case((before, 1), else_=0)), 0),
        )
        .select_from(Puzzle)
        .join(Game, Game.id == Puzzle.game_id)
        .join(GameAnalysis, and_(GameAnalysis.game_id == Game.id, GameAnalysis.status == "done"))
        .outerjoin(TrainingProgress, TrainingProgress.puzzle_id == Puzzle.id)
        .where(
            Game.username == username.lower(), Puzzle.status == "ready",
            Puzzle.phase == row.phase, Puzzle.theme == row.theme,
        )
    ).one()
    return row, position >= unlocked_count(total, solved)


# --- listas ---


@dataclass(frozen=True)
class ListFilters:
    phase: str | None = None
    theme: str | None = None
    state: str | None = None
    due: bool | None = None
    locked: bool | None = None
    game_id: int | None = None
    kind: str | None = None
    family: str | None = None
    epd: str | None = None
    difficulty: str | None = None


def filter_rows(overview: Overview, filters: ListFilters, today: date) -> list[PuzzleRow]:
    def keep(row: PuzzleRow) -> bool:
        return (
            (filters.phase is None or row.phase == filters.phase)
            and (filters.theme is None or row.theme == filters.theme)
            and (filters.state is None or row.state == filters.state)
            and (not filters.due or row.is_due(today))
            and (filters.locked is None or (row.id in overview.locked) == filters.locked)
            and (filters.game_id is None or row.game_id == filters.game_id)
            and (filters.kind is None or row.kind == filters.kind)
            and (filters.family is None or row.family == filters.family)
            and (filters.epd is None or row.epd == filters.epd)
            and (filters.difficulty is None or row.difficulty == filters.difficulty)
        )

    return [row for row in overview.rows if keep(row)]


def sort_rows(rows: list[PuzzleRow], sort: str) -> list[PuzzleRow]:
    if sort == "recent":
        return sorted(rows, key=lambda row: (-(row.end_time.timestamp() if row.end_time else 0), row.id))
    if sort == "due":
        return sorted(rows, key=lambda row: (row.due_on is None, row.due_on or date.max, row.id))
    return sorted(rows, key=trail_order)  # "loss": maior perda primeiro


def build_queue(
    overview: Overview, today: date, limit: int, reviews: list[PuzzleRow]
) -> tuple[dict, list[PuzzleRow]]:
    """Vencidos primeiro, depois novos desbloqueados até a cota do dia."""
    rank = overview.theme_rank
    due = sorted(
        (row for row in [*overview.rows, *reviews] if row.is_due(today)),
        key=lambda row: (rank.get(row.theme, len(rank)), row.due_on, row.box, row.id),
    )
    new_today = sum(1 for row in overview.rows if row.first_seen_on == today)
    new = sorted(
        (row for row in overview.rows if row.box is None and row.id not in overview.locked),
        key=lambda row: (rank[row.theme], *trail_order(row)),
    )
    quota = max(0, NEW_PER_DAY - new_today)
    new = new[:quota]
    counts = {
        "due": len(due),
        "new_available": len(new),
        "new_today": new_today,
        "new_per_day": NEW_PER_DAY,
    }
    return counts, (due + new)[:limit]


# --- itens ---


def progress_of(row: PuzzleRow) -> PuzzleProgress | None:
    if row.box is None:
        return None
    return PuzzleProgress(
        state=STATE_OF_BOX[row.box],
        box=row.box,
        due_on=row.due_on,
        attempts=row.attempts,
        hits=row.hits,
        last_on=row.last_on,
    )


def build_items(
    session: Session, rows: list[PuzzleRow], locked: set[int], theory: Theory
) -> list[PuzzleItem]:
    """Itens completos (na ordem de `rows`): busca só o que falta sobre os puzzles da página.

    `locked`: ids trancados (basta conter os da página)."""
    ids = [row.id for row in rows]
    puzzles = {p.id: p for p in session.scalars(select(Puzzle).where(Puzzle.id.in_(ids)))}
    game_ids = {p.game_id for p in puzzles.values() if p.game_id is not None}
    games = {g.id: g for g in session.scalars(select(Game).where(Game.id.in_(game_ids)))}
    items = []
    for row in rows:
        puzzle = puzzles[row.id]
        game = games.get(puzzle.game_id)
        items.append(
            PuzzleItem(
                id=puzzle.id,
                kind=puzzle.kind,
                game_id=puzzle.game_id,
                ply=puzzle.ply,
                move_number=int(puzzle.fen.split()[-1]),
                fen=puzzle.fen,
                epd=puzzle.epd,
                color=puzzle.color,
                last_move=(
                    MoveRef(san=puzzle.last_move_san, uci=puzzle.last_move_uci)
                    if puzzle.last_move_uci
                    else None
                ),
                phase=puzzle.phase,
                theme=puzzle.theme,
                loss=None if puzzle.loss is None else round(puzzle.loss, 1),
                classification=None if puzzle.loss is None else classify(puzzle.loss),
                opening=(
                    PuzzleOpening(
                        eco=game.eco,
                        name=game.opening_name,
                        family=game.opening_family,
                        in_theory=puzzle.epd in theory.positions,
                        line=puzzle.opening_line,
                    )
                    if game is not None and puzzle.opening_line is not None
                    else None
                ),
                locked=row.id in locked,
                progress=progress_of(row),
                difficulty=row.difficulty,
                rating=row.rating,
                tags=puzzle.tags.split() if puzzle.tags else None,
            )
        )
    return items


def puzzle_game(game: Game) -> PuzzleGame:
    return PuzzleGame(
        id=game.id,
        url=game.url,
        end_time=game.end_time,
        opponent=game.opponent,
        result=game.result,
        time_class=game.time_class,
        user_rating=game.user_rating,
        opponent_rating=game.opponent_rating,
        time_control=game.time_control,
    )


def puzzle_rating(session: Session, username: str, row: PuzzleRow, game: Game | None, today: date) -> PuzzleRating:
    attempts = load_attempts(session, username)
    if row.last_on is not None and row.last_on >= today:
        return PuzzleRating(current=current_rating(attempts), gain=None, loss=None)
    start = (game.user_rating if game else None) or BASE_RATING
    gain, loss = preview(attempts, row.rating, start)
    return PuzzleRating(current=current_rating(attempts), gain=gain, loss=loss)


# --- tentativas ---


@dataclass(frozen=True)
class Judged:
    board: chess.Board
    move: chess.Move
    correct: bool
    finished: bool
    reply: str | None = None


def read_moves(texts: list[str]) -> list[chess.Move]:
    moves = []
    for text in texts:
        try:
            moves.append(chess.Move.from_uci(text.strip().lower()))
        except ValueError:
            raise MalformedMove(text) from None
    return moves


def judge(puzzle: Puzzle, texts: list[str]) -> Judged:
    moves = read_moves(texts)
    board = chess.Board(puzzle.fen)
    line = puzzle.line_uci.split() if puzzle.kind == CATALOG_KIND else [puzzle.solution_uci]
    expected = line[::2]
    for step, move in enumerate(moves):
        if move not in board.legal_moves:
            raise IllegalMove(move.uci())
        if not accepts(puzzle, board, move, expected[step]):
            return Judged(board, move, correct=False, finished=True)
        if step == len(expected) - 1:
            if step < len(moves) - 1:
                raise MalformedMove("lances além da solução")
            return Judged(board, move, correct=True, finished=True)
        if step == len(moves) - 1:
            return Judged(board, move, correct=True, finished=False, reply=line[2 * step + 1])
        board.push(move)
        board.push(chess.Move.from_uci(line[2 * step + 1]))
    raise MalformedMove("sem lances")


def gives_mate(board: chess.Board, move: chess.Move) -> bool:
    after = board.copy(stack=False)
    after.push(move)
    return after.is_checkmate()


def accepts(puzzle: Puzzle, board: chess.Board, move: chess.Move, expected: str) -> bool:
    if move.uci() == expected:
        return True
    return (
        puzzle.kind == CATALOG_KIND
        and gives_mate(board, move)
        and gives_mate(board, chess.Move.from_uci(expected))
    )


def san_line(fen: str, ucis: list[str]) -> list[MoveRef]:
    board = chess.Board(fen)
    line = []
    for uci in ucis:
        move = chess.Move.from_uci(uci)
        line.append(MoveRef(san=board.san(move), uci=uci))
        board.push(move)
    return line


def register_attempt(
    session: Session,
    puzzle: Puzzle,
    judged: Judged | None,
    today: date,
    now: datetime,
    hinted: bool = False,
    duration_ms: int | None = None,
) -> PuzzleAttemptResult:
    """Grava a tentativa e, se for a primeira do dia deste puzzle, move a caixa.

    `judged` None = "ver solução" (conta como erro). Acerto parcial não grava nada. Quem chama faz o commit.
    """
    board = chess.Board(puzzle.fen) if judged is None else judged.board
    move = None if judged is None else judged.move
    correct = judged is not None and judged.correct
    if judged is not None and not judged.finished:
        return partial_result(session, puzzle, judged, today)
    result = "gave_up" if move is None else "wrong" if not correct else "hinted" if hinted else "correct"
    hit = result == "correct"

    current = session.execute(
        select(TrainingProgress.box, TrainingProgress.last_counted_on).where(
            TrainingProgress.puzzle_id == puzzle.id
        )
    ).first()
    # Um puzzle novo conta como caixa 1: acertar de primeira leva à 2.
    previous_box = current.box if current else 1
    box = min(previous_box + 1, MAX_BOX) if hit else previous_box if result == "hinted" else 1
    due_on = today + timedelta(days=INTERVALS[box])

    # Só a primeira tentativa do dia conta, e a gravação é atômica: com duas abas mandando ao mesmo tempo,
    # uma só vence. A que perde vê 0 linhas mexidas e vira tentativa não contada.
    if current is None:
        written = session.execute(
            insert(TrainingProgress)
            .values(
                puzzle_id=puzzle.id, box=box, due_on=due_on, attempts=1, hits=1 if hit else 0,
                first_seen_on=today, last_counted_on=today, updated_at=now,
            )
            .on_conflict_do_nothing()
        ).rowcount
    elif today > current.last_counted_on:  # um "hoje" que volta no tempo nunca conta
        written = session.execute(
            update(TrainingProgress)
            .where(
                TrainingProgress.puzzle_id == puzzle.id,
                TrainingProgress.last_counted_on == current.last_counted_on,  # ninguém contou no meio tempo
            )
            .values(
                box=box, due_on=due_on, attempts=TrainingProgress.attempts + 1,
                hits=TrainingProgress.hits + (1 if hit else 0), last_counted_on=today, updated_at=now,
            )
        ).rowcount
    else:
        written = 0
    counted = written == 1
    threat_ignored = ignores_threat(board, move) if result == "wrong" and counted else None

    session.add(
        PuzzleAttempt(
            puzzle_id=puzzle.id, attempted_at=now, attempted_on=today,
            move_uci=None if move is None else move.uci(), result=result, counted=counted,
            duration_ms=duration_ms, threat_ignored=threat_ignored,
        )
    )
    progress = current_progress(session, puzzle.id)

    reveal = correct or move is None  # errar não revela: dá para tentar de novo
    return PuzzleAttemptResult(
        puzzle_id=puzzle.id,
        correct=correct,
        gave_up=move is None,
        counted=counted,
        move=None if move is None else MoveRef(san=board.san(move), uci=move.uci()),
        solution=san_line(puzzle.fen, [puzzle.solution_uci])[0] if reveal else None,
        line=san_line(puzzle.fen, puzzle.line_uci.split()) if reveal else None,
        mistake=(
            MoveRef(san=puzzle.mistake_san, uci=puzzle.mistake_uci)
            if reveal and puzzle.mistake_uci
            else None
        ),
        progress=progress,
        today=today,
        finished=True,
        reply=None,
    )


def current_progress(session: Session, puzzle_id: int) -> PuzzleProgress | None:
    progress = session.execute(
        select(
            TrainingProgress.box, TrainingProgress.due_on, TrainingProgress.attempts,
            TrainingProgress.hits, TrainingProgress.last_counted_on,
        ).where(TrainingProgress.puzzle_id == puzzle_id)
    ).first()
    if progress is None:
        return None
    return PuzzleProgress(
        state=STATE_OF_BOX[progress.box],
        box=progress.box,
        due_on=progress.due_on,
        attempts=progress.attempts,
        hits=progress.hits,
        last_on=progress.last_counted_on,
    )


def partial_result(session: Session, puzzle: Puzzle, judged: Judged, today: date) -> PuzzleAttemptResult:
    after = judged.board.copy(stack=False)
    after.push(judged.move)
    return PuzzleAttemptResult(
        puzzle_id=puzzle.id,
        correct=True,
        gave_up=False,
        counted=False,
        move=MoveRef(san=judged.board.san(judged.move), uci=judged.move.uci()),
        solution=None,
        line=None,
        mistake=None,
        progress=current_progress(session, puzzle.id),
        today=today,
        finished=False,
        reply=MoveRef(san=after.san(chess.Move.from_uci(judged.reply)), uci=judged.reply),
    )


# --- mapa ---


def build_map(overview: Overview, today: date, coverage: MapCoverage, generation) -> TrainingMap:
    trails = []
    totals = {"new": 0, "learning": 0, "reviewing": 0, "mastered": 0}
    for trail in overview.trails.values():
        states = {"new": 0, "learning": 0, "reviewing": 0, "mastered": 0}
        for row in trail.rows:
            states[row.state] += 1
            totals[row.state] += 1
        losses = [row.loss for row in trail.rows if row.loss is not None]
        trails.append(
            Trail(
                phase=trail.phase,
                theme=trail.theme,
                errors=len(trail.rows),
                avg_loss=round(sum(losses) / len(losses), 1) if losses else None,
                total=len(trail.rows),
                unlocked=trail.unlocked,
                solved=trail.solved,
                states=TrailStates(**states),
                due=sum(1 for row in trail.rows if row.is_due(today)),
                status="done" if trail.solved == len(trail.rows) else "open",
                order=0,
            )
        )
    for phase in PHASES:
        same_phase = sorted(
            (t for t in trails if t.phase == phase), key=lambda t: (t.theme == "other", -t.total, t.theme)
        )
        for position, trail in enumerate(same_phase, start=1):
            trail.order = position
    trails.sort(key=lambda t: (-t.errors, -(t.avg_loss or 0), t.phase, t.theme))
    return TrainingMap(
        generation=generation,
        today=today,
        totals=MapTotals(
            puzzles=len(overview.rows),
            due=sum(1 for row in overview.rows if row.is_due(today)),
            **totals,
        ),
        coverage=coverage,
        unlock=UnlockRule(
            initial=UNLOCK_INITIAL, step=UNLOCK_STEP, per_solved=UNLOCK_PER_SOLVED, new_per_day=NEW_PER_DAY
        ),
        trails=trails,
    )


def coverage_of(session: Session, username: str, min_loss: float, puzzles: int) -> MapCoverage:
    """Quantos erros do usuário atendem ao critério e quantos candidatos foram descartados."""
    user = username.lower()
    errors = session.scalar(
        select(func.count())
        .select_from(Move)
        .join(Game, Game.id == Move.game_id)
        .where(Game.username == user, Move.color == Game.color, Move.win_chance_loss >= min_loss)
    )
    discarded = session.scalar(
        select(func.count())
        .select_from(Puzzle)
        .join(Game, Game.id == Puzzle.game_id)
        .where(
            Game.username == user,
            Puzzle.status == "discarded",
            Puzzle.discard_reason != "no_longer_candidate",
        )
    )
    return MapCoverage(errors=errors, puzzles=puzzles, discarded=discarded)


def journey_order(overview: Overview, today: date) -> list[PuzzleRow]:
    rank = overview.theme_rank
    solved = sorted((r for r in overview.rows if r.hits > 0), key=lambda r: (r.first_seen_on or date.max, r.id))
    pending = [r for r in overview.rows if r.hits == 0]

    def ahead(row: PuzzleRow) -> tuple:
        if row.id in overview.locked:
            return (3, rank[row.theme], *trail_order(row))
        if row.is_due(today):
            return (0, rank[row.theme], row.due_on, row.box, row.id)
        return (1 if row.box is None else 2, rank[row.theme], *trail_order(row))

    return solved + sorted(pending, key=ahead)


def daily_puzzle(session: Session, username: str, today: date) -> DailyPuzzle:
    query = ready_rows_query(username).where(Puzzle.generated_at < datetime.combine(today, time.min))
    rows = [to_row(values) for values in session.connection().execute(query)]
    if not rows:
        return DailyPuzzle(puzzle_id=None, theme=None, phase=None, difficulty=None, done=False)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.theme] = counts.get(row.theme, 0) + 1
    theme = min(counts, key=lambda name: (name == "other", -counts[name], name))
    pool = sorted((row for row in rows if row.theme == theme), key=lambda row: row.id)
    return daily_of(session, pool[today.toordinal() % len(pool)], today)


def daily_of(session: Session, chosen: PuzzleRow, today: date) -> DailyPuzzle:
    done = session.scalar(
        select(func.count())
        .select_from(PuzzleAttempt)
        .where(
            PuzzleAttempt.puzzle_id == chosen.id, PuzzleAttempt.attempted_on == today,
            PuzzleAttempt.result == "correct",
        )
    )
    return DailyPuzzle(
        puzzle_id=chosen.id, theme=chosen.theme, phase=chosen.phase, difficulty=chosen.difficulty, done=done > 0
    )


def build_journey(session: Session, username: str, today: date) -> Journey:
    overview = load_overview(session, username)
    ordered = journey_order(overview, today)
    solved = sum(1 for row in overview.rows if row.hits > 0)
    start = max(0, solved - NODES_DONE)
    nodes = []
    for index, row in enumerate(ordered[start : solved + 1 + NODES_AHEAD], start=start):
        if index < solved:
            state = "done"
        elif index == solved:
            state = "current"
        else:
            state = "locked" if row.id in overview.locked else "open"
        theme = None if state == "current" else row.theme
        nodes.append(JourneyNode(position=index + 1, puzzle_id=row.id, state=state, theme=theme))
    days = [a.day for a in load_attempts(session, username) + load_catalog_attempts(session, username)]
    monday = today - timedelta(days=today.weekday())
    return Journey(
        level=solved + 1,
        total=len(overview.rows),
        nodes=nodes,
        daily=daily_puzzle(session, username, today),
        goal=GoalProgress(done=days.count(today), target=DAILY_GOAL),
        week_challenge=GoalProgress(done=sum(monday <= day <= today for day in days), target=WEEK_CHALLENGE),
        records=records_of(session, username),
    )


# --- estatísticas ---


def build_stats(session: Session, username: str, today: date, days: int, generation) -> TrainingStats:
    user = username.lower()
    counted = (
        select(PuzzleAttempt.attempted_on, PuzzleAttempt.result, Puzzle.theme)
        .join(Puzzle, Puzzle.id == PuzzleAttempt.puzzle_id)
        .join(Game, Game.id == Puzzle.game_id)
        # Sem filtro de status: tentativa de puzzle descartado depois continua no histórico.
        .where(Game.username == user, PuzzleAttempt.counted.is_(True))
    )
    first_day = today - timedelta(days=days - 1)
    per_day: dict[date, list[int]] = {first_day + timedelta(days=n): [0, 0] for n in range(days)}
    per_theme: dict[str, list[int]] = {}
    practiced: set[date] = set()
    for attempted_on, result, theme in session.execute(counted):
        practiced.add(attempted_on)
        if attempted_on not in per_day:
            continue  # fora da janela: só conta para a sequência
        right = 1 if result == "correct" else 0
        per_day[attempted_on][0] += 1
        per_day[attempted_on][1] += right
        theme_counts = per_theme.setdefault(theme, [0, 0])
        theme_counts[0] += 1
        theme_counts[1] += right

    reviewed = sum(day[0] for day in per_day.values())
    correct = sum(day[1] for day in per_day.values())

    practiced.update(attempt.day for attempt in load_catalog_attempts(session, username))

    # Sequência: dias seguidos com treino, terminando hoje (ou ontem, se hoje ainda não treinou).
    cursor = today if today in practiced else today - timedelta(days=1)
    streak = 0
    while cursor in practiced:
        streak += 1
        cursor -= timedelta(days=1)

    best_streak = run = 0
    previous = None
    for day in sorted(practiced):
        run = run + 1 if previous == day - timedelta(days=1) else 1
        best_streak = max(best_streak, run)
        previous = day

    attempts = load_attempts(session, username)
    window = [a for a in attempts if first_day <= a.day <= today]
    previous_first = first_day - timedelta(days=days)
    previous_window = [a for a in attempts if previous_first <= a.day < first_day]

    return TrainingStats(
        generation=generation,
        today=today,
        reviewed=reviewed,
        correct=correct,
        accuracy=round(correct / reviewed, 4) if reviewed else None,
        streak_days=streak,
        best_streak_days=best_streak,
        by_day=[DayStats(date=day, reviewed=v[0], correct=v[1]) for day, v in sorted(per_day.items())],
        by_theme=[
            ThemeStats(theme=theme, reviewed=v[0], correct=v[1], accuracy=round(v[1] / v[0], 4))
            for theme, v in sorted(per_theme.items(), key=lambda item: (-item[1][0], item[0]))
        ],
        solved_total=len({a.puzzle_id for a in attempts if a.hit}),
        previous_accuracy=tally(previous_window)["accuracy"],
        rating=TrainingRating(**rating_summary(attempts, today, first_day)),
        by_theme_phase=theme_phase_stats(attempts, window),
        by_phase=phase_stats(attempts, window),
        by_box=[
            BoxStats(box=box, **tally([a for a in window if a.box == box])) for box in range(1, MAX_BOX + 1)
        ],
        avg_duration_ms=average_duration(window, ("correct", "wrong")),
        avg_correct_ms=average_duration(window, ("correct",)),
        avg_wrong_ms=average_duration(window, ("wrong",)),
        error_reasons=error_reasons(window),
    )


def tally(attempts: list[Attempt]) -> dict:
    reviewed = len(attempts)
    correct = sum(a.hit for a in attempts)
    return {"reviewed": reviewed, "correct": correct, "accuracy": round(correct / reviewed, 4) if reviewed else None}


def average_duration(attempts: list[Attempt], results: tuple[str, ...]) -> int | None:
    durations = [a.duration_ms for a in attempts if a.result in results and a.duration_ms is not None]
    if not durations:
        return None
    return (2 * sum(durations) + len(durations)) // (2 * len(durations))


def error_reasons(window: list[Attempt]) -> list[ErrorReason]:
    right = [a.duration_ms for a in window if a.result == "correct" and a.duration_ms is not None]
    fast_below = median(right) / 2 if len(right) >= MIN_CORRECT_FOR_FAST else None
    counts = Counter(error_reason(a, fast_below) for a in window if a.result == "wrong" and a.duration_ms is not None)
    total = counts.total()
    return [
        ErrorReason(reason=reason, count=counts[reason], share=(20_000 * counts[reason] + total) // (2 * total) / 10_000)
        for reason in sorted(ERROR_REASONS, key=lambda reason: -counts[reason])
        if counts[reason]
    ]


def error_reason(attempt: Attempt, fast_below: float | None) -> str:
    if fast_below is not None and attempt.duration_ms < fast_below:
        return "too_fast"
    return "ignored_threat" if attempt.threat_ignored else "short_calc"


def theme_phase_stats(attempts: list[Attempt], window: list[Attempt]) -> list[ThemePhaseStats]:
    ratings = ratings_by(attempts, lambda a: (a.theme, a.phase))
    cells = sorted(
        {(a.theme, a.phase) for a in window}, key=lambda cell: (THEMES.index(cell[0]), PHASES.index(cell[1]))
    )
    return [
        ThemePhaseStats(
            theme=theme, phase=phase, rating=ratings.get((theme, phase)),
            **tally([a for a in window if (a.theme, a.phase) == (theme, phase)]),
        )
        for theme, phase in cells
    ]


def phase_stats(attempts: list[Attempt], window: list[Attempt]) -> list[PhaseStats]:
    ratings = ratings_by(attempts, lambda a: a.phase)
    return [
        PhaseStats(phase=phase, rating=ratings.get(phase), **tally([a for a in window if a.phase == phase]))
        for phase in PHASES
        if any(a.phase == phase for a in window)
    ]


def build_themes(
    session: Session, username: str, overview: Overview, recent: list, recent_games: int
) -> TrainingThemes:
    attempts = load_attempts(session, username)
    ratings = ratings_by(attempts, lambda a: a.theme)
    missed = {item.theme: item for item in recent}
    themes = []
    for theme in THEMES:
        rows = [row for row in overview.rows if row.theme == theme]
        found = missed.get(theme)
        themes.append(ThemeOverview(
            theme=theme, total=len(rows), solved=sum(row.hits > 0 for row in rows),
            accuracy=tally([a for a in attempts if a.theme == theme])["accuracy"], rating=ratings.get(theme),
            missed_recent=found.missed if found else 0, allowed_recent=found.allowed if found else 0,
        ))
    return TrainingThemes(recent_games=recent_games, themes=themes)
