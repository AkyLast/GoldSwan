"""Formatos de resposta da API. Espelham docs/API.md."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictBool, StrictInt

from app.services.lichess_temas import CATALOG_THEMES

Color = Literal["white", "black"]
TimeClass = Literal["bullet", "blitz", "rapid", "daily"]
GroupBy = Literal["family", "variation"]
Granularity = Literal["auto", "day", "week", "month"]
DeltaState = Literal["ok", "short_history", "few_games", "no_recent"]


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    username: str | None


class SyncProgress(BaseModel):
    months_total: int | None = None
    months_done: int = 0
    current_month: str | None = None
    games_added: int = 0
    games_ignored: int = 0


class SyncError(BaseModel):
    code: Literal["user_not_found", "rate_limited", "chesscom_unavailable", "internal_error"]
    message: str


class SyncStatus(BaseModel):
    state: Literal["idle", "running", "completed", "failed"] = "idle"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    progress: SyncProgress | None = None
    error: SyncError | None = None
    last_success_at: datetime | None = None


class Record(BaseModel):
    total: int
    wins: int
    draws: int
    losses: int
    score: float | None


class OpeningCount(BaseModel):
    name: str
    games: int


class ColorSummary(Record):
    most_played_opening: OpeningCount | None


class ByColor(BaseModel):
    white: ColorSummary
    black: ColorSummary


class TimeClassRecord(Record):
    time_class: str


class AccuracySummary(BaseModel):
    average: float | None
    games: int
    recent: float | None
    recent_games: int
    previous: float | None
    previous_games: int
    delta: float | None
    delta_state: DeltaState


class Summary(ColorSummary):
    by_color: ByColor
    first_game_at: datetime | None
    last_game_at: datetime | None
    by_time_class: list[TimeClassRecord]
    accuracy: AccuracySummary


class TimelinePoint(BaseModel):
    start: date
    end: date
    games: int
    score: float | None
    analyzed_games: int
    accuracy: float | None
    partial: bool


class Timeline(BaseModel):
    granularity: Literal["day", "week", "month"] | None
    date_from: date | None = Field(serialization_alias="from")
    date_to: date | None = Field(serialization_alias="to")
    games: int
    points: list[TimelinePoint]
    weeks: list[TimelinePoint]


class BasedOn(BaseModel):
    games: int
    analyzed: int
    date_from: date | None = Field(serialization_alias="from")
    date_to: date | None = Field(serialization_alias="to")


class DiagnosisTarget(BaseModel):
    theme: str | None = None
    phase: str | None = None
    family: str | None = None
    color: str | None = None
    game_id: int | None = None
    ply: int | None = None


class DiagnosisAction(BaseModel):
    type: Literal["puzzles", "opening", "game"]
    target: DiagnosisTarget


class DiagnosisPractice(BaseModel):
    label: str
    done: int | None
    goal: int | None


class DiagnosisItem(BaseModel):
    id: Literal["hanging", "missed_fork", "endgame", "low_time", "left_theory", "conversion"]
    category: Literal["opening", "middlegame", "endgame", "time"]
    priority: Literal["high", "medium", "low"]
    severity: float
    occurrences: int
    out_of: int
    value: float | None
    previous: float | None
    move_from: int | None
    move_to: int | None
    opening_family: str | None
    color: str | None
    title: str
    summary: str
    what: str
    why: str
    do: str
    action: DiagnosisAction
    practice: DiagnosisPractice


class MissedTheme(BaseModel):
    theme: str
    missed: int
    allowed: int


class Diagnosis(BaseModel):
    based_on: BasedOn
    items: list[DiagnosisItem]
    missed_themes: list[MissedTheme]


class OpeningRow(BaseModel):
    name: str
    eco: str | None
    color: Color
    games: int
    wins: int
    draws: int
    losses: int
    score: float
    accuracy: float | None
    theory_until_move: int | None


class OpeningList(BaseModel):
    openings: list[OpeningRow]


# --- Etapa 2: análise e erros ---

Phase = Literal["opening", "middlegame", "endgame"]
Classification = Literal["inaccuracy", "mistake", "blunder"]


AnalysisMode = Literal["full", "fast"]
MoveClass = Literal[
    "brilliant", "great", "best", "excellent", "good", "inaccuracy", "missed_opportunity", "mistake", "blunder"
]


class AnalysisParams(BaseModel):
    limit: int
    time_class: TimeClass | None
    retry_failed: bool
    mode: AnalysisMode = "full"
    kind: Literal["new", "complete"] = "new"


class AnalysisProgress(BaseModel):
    games_total: int
    games_done: int = 0
    games_failed: int = 0


class AnalysisError(BaseModel):
    code: Literal["engine_not_found", "engine_failed", "internal_error"]
    message: str


class EngineInfo(BaseModel):
    available: bool
    version: str | None
    depth: int


class AnalysisStatus(BaseModel):
    state: Literal["idle", "running", "stopping", "stopped", "completed", "failed"] = "idle"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    params: AnalysisParams | None = None
    progress: AnalysisProgress | None = None
    error: AnalysisError | None = None
    engine: EngineInfo
    pending_games: int = 0
    pending_review: int = 0  # partidas analisadas na versão 1: as que "completar" atenderia
    pending_sacrifice: int = 0


class Thresholds(BaseModel):
    inaccuracy: float
    mistake: float
    blunder: float


class ErrorCount(BaseModel):
    count: int
    per_game: float | None


class ErrorCounts(BaseModel):
    user_moves: int
    inaccuracies: ErrorCount
    mistakes: ErrorCount
    blunders: ErrorCount


class ColorErrorCounts(ErrorCounts):
    analyzed_games: int


class ErrorsByPhase(BaseModel):
    opening: ErrorCounts
    middlegame: ErrorCounts
    endgame: ErrorCounts


class ErrorsByColor(BaseModel):
    white: ColorErrorCounts
    black: ColorErrorCounts


class ErrorSummary(BaseModel):
    total_games: int
    analyzed_games: int
    failed_games: int
    thresholds: Thresholds
    overall: ErrorCounts
    by_phase: ErrorsByPhase
    by_color: ErrorsByColor


class GameRef(BaseModel):
    id: int
    url: str
    end_time: datetime
    color: Color
    opponent: str
    result: Literal["win", "draw", "loss"]
    time_class: str
    opening_name: str


class MoveRef(BaseModel):
    san: str
    uci: str


class WorstMove(BaseModel):
    game: GameRef
    ply: int
    move_number: int
    phase: Phase
    classification: Classification
    fen_before: str
    played: MoveRef
    best: MoveRef | None
    win_chance_before: float
    win_chance_after: float
    win_chance_loss: float


class WorstMoveList(BaseModel):
    thresholds: Thresholds
    moves: list[WorstMove]


# --- Etapa 3: partidas e tabuleiro ---

AnalysisState = Literal["pending", "queued", "analyzing", "done", "failed"]
Result = Literal["win", "draw", "loss"]


class UserErrors(BaseModel):
    inaccuracies: int
    mistakes: int
    blunders: int


class Accuracy(BaseModel):
    user: float | None
    opponent: float | None


class ClassCounts(BaseModel):
    """As nove classes por lado, as mesmas chaves e números de `review.counts` do detalhe."""

    user: dict[MoveClass, int]
    opponent: dict[MoveClass, int]


class GameItem(BaseModel):
    id: int
    url: str
    end_time: datetime
    color: Color
    opponent: str
    user_rating: int | None
    opponent_rating: int | None
    result: Result
    time_class: str
    time_control: str
    rated: bool
    eco: str | None
    opening_name: str
    opening_family: str
    move_count: int
    analysis_status: AnalysisState
    errors: UserErrors | None
    analysis_version: int | None = None
    reanalysis: Literal["queued", "analyzing"] | None = None
    classes: ClassCounts | None = None  # as nove classes dos dois lados (etapa 10); None: ainda sem contagem
    accuracy: Accuracy | None = None


class ClassesIndex(BaseModel):
    state: Literal["running", "idle", "failed"]
    pending_games: int


class GameList(BaseModel):
    total: int
    limit: int
    offset: int
    games: list[GameItem]
    classes_index: ClassesIndex


class EngineUsed(BaseModel):
    version: str
    depth: int


class EvaluationOut(BaseModel):
    cp: int | None
    mate: int | None


HighlightKind = Literal["mate", "fork", "skewer", "pin", "hanging", "rook_seventh", "queen_sacrifice"]
BadgeKind = Literal[MoveClass, "book", HighlightKind]
BadgeFallback = Literal[MoveClass, "book"]


class MoveBadge(BaseModel):
    kind: BadgeKind
    square: str
    fallback: BadgeFallback | None


class MoveEffect(BaseModel):
    kind: Literal["capture", "mate", "fork"]
    from_square: str = Field(serialization_alias="from")
    to_square: str = Field(serialization_alias="to")


class GameMove(BaseModel):
    ply: int
    move_number: int
    color: Color
    by_user: bool
    san: str
    uci: str
    fen_before: str
    fen_after: str
    phase: Phase
    # Daqui para baixo: nulo enquanto a partida não for analisada.
    eval_before: EvaluationOut | None = None
    eval_after: EvaluationOut | None = None
    best: MoveRef | None = None
    win_chance_before: float | None = None
    win_chance_after: float | None = None
    win_chance_loss: float | None = None
    classification: Classification | None = None
    user_win_chance_after: float | None = None
    move_class: MoveClass | None = None
    is_sacrifice: bool | None = None
    sacrifice_value: int | None = None
    sacrifice_loss: float | None = None
    sacrifice_depth: int | None = None
    eval_second: EvaluationOut | None = None
    second_margin: float | None = None
    only_move: bool | None = None
    forced: bool = False
    in_book: bool = False
    comment: str | None = None
    effects: list[MoveEffect] = Field(default_factory=list)
    badge: MoveBadge | None = None


class ClassRulesOut(BaseModel):
    order: list[MoveClass]
    excellent_loss: float
    great_margin: float
    brilliant_band: float
    brilliant_min_sacrifice: int
    brilliant_min_after: float
    missed_opponent_loss: float
    missed_min_chance: float
    brilliant_min_legal: int
    brilliant_max_before: float
    brilliant_max_loss: float
    sacrifice_depth: int


class ReviewCounts(BaseModel):
    user: dict[MoveClass, int]
    opponent: dict[MoveClass, int]


class BookCounts(BaseModel):
    user: int
    opponent: int


class Review(BaseModel):
    available: bool
    counts: ReviewCounts | None
    book: BookCounts
    counts_off_book: ReviewCounts | None


class Highlight(BaseModel):
    ply: int
    san: str
    uci: str
    fen_before: str
    kind: HighlightKind


class PhaseGrades(BaseModel):
    opening: MoveClass | None
    tactics: MoveClass | None
    strategy: MoveClass | None
    endgame: MoveClass | None


class SideGrades(BaseModel):
    user: PhaseGrades
    opponent: PhaseGrades


class StandingValue(BaseModel):
    better_than: int | None


class StandingItems(BaseModel):
    accuracy: StandingValue
    opening: StandingValue
    middlegame: StandingValue
    endgame: StandingValue
    blunders: StandingValue


class Standing(BaseModel):
    games: int
    items: StandingItems


class Insights(BaseModel):
    headline: str
    highlights: list[Highlight]
    phase_grades: SideGrades
    standing: Standing


class GameDetail(BaseModel):
    game: GameItem
    engine: EngineUsed | None
    thresholds: Thresholds
    class_rules: ClassRulesOut
    review: Review
    moves: list[GameMove]
    insights: Insights | None


class GameAnalysisRequest(BaseModel):
    game_id: int
    analysis_status: Literal["queued", "analyzing", "done"]
    analysis: AnalysisStatus


class GameAnalysisPlies(BaseModel):
    plies_done: int
    plies_total: int


class GameAnalysisFailure(BaseModel):
    code: Literal["invalid_game", "engine_failed", "analysis_failed"]
    message: str


class GameAnalysisState(BaseModel):
    game_id: int
    analysis_status: AnalysisState
    reanalysis: Literal["queued", "analyzing"] | None
    review_available: bool
    queue_position: int | None
    progress: GameAnalysisPlies | None
    eta_ms: int | None
    error: GameAnalysisFailure | None


# --- Etapa 4: árvore de aberturas e repertório ---


class IndexStatus(BaseModel):
    state: Literal["running", "idle", "failed"]
    total_games: int
    pending_games: int


class IndexResponse(BaseModel):
    index: IndexStatus


class OpeningInfo(BaseModel):
    eco: str
    name: str
    family: str


class FamilyRepertoire(BaseModel):
    """Progresso do repertório numa família, por PARTIDA (etapa 10): seguidas + desviadas + não alcançadas = games."""

    marked_positions: int
    followed: int
    deviated: int
    not_reached: int


class RankedOpening(BaseModel):
    family: str
    eco: str | None
    games: int
    wins: int
    draws: int
    losses: int
    score: float
    line: list[MoveRef]
    fen: str  # a posição depois de `line`, para a miniatura
    repertoire: FamilyRepertoire | None  # None: nenhuma marca nesta cor
    accuracy: float | None
    theory_until_move: int | None


class RankingTheory(BaseModel):
    games: int
    avg_moves: float | None
    left_before_move_6: int


class Ranking(IndexResponse):
    color: Color
    openings: list[RankedOpening]
    theory: RankingTheory


class PositionStats(BaseModel):
    games: int
    wins: int
    draws: int
    losses: int
    score: float | None
    ended_here: int


class TreeMove(BaseModel):
    uci: str
    san: str
    games: int
    wins: int
    draws: int
    losses: int
    score: float | None
    avg_win_chance: float | None
    analyzed_games: int
    in_theory: bool
    in_repertoire: bool
    opening: OpeningInfo | None


class TheoryExit(BaseModel):
    ply: int
    move_number: int
    by_user: bool
    uci: str
    san: str


class TheoryExitExample(BaseModel):
    game_id: int
    ply: int


class TheoryExitRow(TheoryExit):
    line: list[MoveRef]  # caminho, na partida de exemplo, até a posição de onde saiu
    games: int
    score: float
    example: TheoryExitExample


class TheoryExits(BaseModel):
    by_user: int
    by_opponent: int
    none: int
    top: list[TheoryExitRow]


# --- Etapa 10: avaliação do motor na árvore (tudo do ponto de vista do usuário) ---


class EvalRules(BaseModel):
    best_loss: float
    notable_loss: float


class EvalJob(BaseModel):
    state: Literal["queued", "running"]
    queue_position: int | None


class EvalBestMove(BaseModel):
    rank: int
    uci: str
    san: str
    cp: int | None
    mate: int | None  # contado a partir da posição DEPOIS do lance
    win_pct: float
    loss: float
    best: bool


class EvalReady(BaseModel):
    status: Literal["ready"] = "ready"
    pov: Color
    cp: int | None
    mate: int | None
    win_pct: float
    depth: int
    truncated: bool
    source: Literal["cache", "engine", "rules"]
    terminal: Literal["checkmate", "stalemate"] | None
    best_moves: list[EvalBestMove]
    rules: EvalRules


class EvalPending(BaseModel):
    status: Literal["pending"] = "pending"
    pov: Color
    job: EvalJob
    retry_after_ms: int
    rules: EvalRules


class EvalUnavailable(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    pov: Color
    reason: Literal["engine_not_found", "engine_failed"]
    message: str


class ChildEvalReady(BaseModel):
    status: Literal["ready"] = "ready"
    pov: Color
    cp: int | None
    mate: int | None
    win_pct: float
    depth: int
    truncated: bool
    source: Literal["cache", "engine", "rules", "parent_lines"]
    terminal: Literal["checkmate", "stalemate"] | None
    loss: float | None
    best: bool | None


class ChildEvalPending(BaseModel):
    status: Literal["pending"] = "pending"
    pov: Color
    job: EvalJob | None  # None: o filho ainda não foi enfileirado (a posição não está pronta)
    retry_after_ms: int


PositionEval = Annotated[EvalReady | EvalPending | EvalUnavailable, Field(discriminator="status")]
ChildEval = Annotated[ChildEvalReady | ChildEvalPending | EvalUnavailable, Field(discriminator="status")]


class EvalMove(BaseModel):
    uci: str
    san: str
    by_user: bool
    eval: ChildEval


class PositionEvals(BaseModel):
    color: Color
    line: list[MoveRef]
    position: PositionEval
    moves: list[EvalMove]
    complete: bool
    retry_after_ms: int | None = None  # ausente quando `complete`


class PositionDetail(IndexResponse):
    color: Color
    line: list[MoveRef]
    fen: str
    user_to_move: bool
    in_theory: bool
    opening: OpeningInfo | None
    stats: PositionStats
    repertoire_move: MoveRef | None
    moves: list[TreeMove]
    theory_exits: TheoryExits
    eval: PositionEval | None = None  # ausente com ?eval=off (a rota tira o campo)


class PositionGame(BaseModel):
    id: int
    end_time: datetime
    opponent: str
    opponent_rating: int | None
    result: Result
    time_class: str
    opening_name: str
    ply: int
    move: MoveRef | None
    theory_exit: TheoryExit | None


class PositionGameList(IndexResponse):
    total: int
    limit: int
    offset: int
    games: list[PositionGame]


class RepertoireRequest(BaseModel):
    color: Color
    line: list[str] = Field(max_length=39)
    move: str


class RepertoireSaved(BaseModel):
    color: Color
    line: list[MoveRef]
    fen: str
    move: MoveRef
    updated_at: datetime


class RepertoireEntry(BaseModel):
    line: list[MoveRef]
    fen: str
    move: MoveRef
    opening: OpeningInfo | None
    followed: int
    deviated: int
    updated_at: datetime


class Repertoire(IndexResponse):
    color: Color
    entries: list[RepertoireEntry]


class RepertoireRemoved(BaseModel):
    removed: bool


class DeviationGame(BaseModel):
    id: int
    end_time: datetime
    opponent: str
    result: Result
    time_class: str


class Deviation(BaseModel):
    game: DeviationGame
    ply: int
    move_number: int
    line: list[MoveRef]
    played: MoveRef
    expected: MoveRef


class DeviationList(IndexResponse):
    color: Color
    marked_positions: int
    games_reached: int
    total: int
    limit: int
    offset: int
    deviations: list[Deviation]


# --- Etapa 5: puzzles e treino ---

Phase = Literal["opening", "middlegame", "endgame"]
Theme = Literal["mate", "fork", "skewer", "pin", "hanging", "other"]
Difficulty = Literal["easy", "medium", "hard"]
PuzzleKind = Literal["own_mistake", "lichess"]
OwnPuzzleKind = Literal["own_mistake"]
Day = date  # apelido: um campo chamado "date" não pode ter o tipo "date" na mesma classe
PuzzleState = Literal["new", "learning", "reviewing", "mastered"]


class PuzzleGeneration(BaseModel):
    state: Literal["running", "idle", "failed"]
    total: int
    pending: int
    error: Literal["engine_not_found", "engine_crashed", "games_skipped", "internal_error"] | None = None
    skipped: int = 0


class PuzzleProgress(BaseModel):
    state: Literal["learning", "reviewing", "mastered"]
    box: int
    due_on: date
    attempts: int
    hits: int
    last_on: date


class PuzzleOpening(BaseModel):
    eco: str | None
    name: str
    family: str
    in_theory: bool
    line: str


class PuzzleItem(BaseModel):
    id: int
    kind: PuzzleKind
    game_id: int | None
    ply: int | None
    move_number: int
    fen: str
    epd: str
    color: Color
    last_move: MoveRef | None
    phase: Phase
    theme: Theme
    loss: float | None
    classification: Literal["inaccuracy", "mistake", "blunder"] | None
    opening: PuzzleOpening | None
    locked: bool
    progress: PuzzleProgress | None
    difficulty: Difficulty
    rating: int
    tags: list[str] | None


class PuzzleList(BaseModel):
    generation: PuzzleGeneration
    today: date
    thresholds: Thresholds
    total: int
    items: list[PuzzleItem]


class PuzzleGame(BaseModel):
    id: int
    url: str
    end_time: datetime
    opponent: str
    result: Literal["win", "draw", "loss"]
    time_class: TimeClass
    user_rating: int | None
    opponent_rating: int | None
    time_control: str


class PuzzleRating(BaseModel):
    current: int | None
    gain: int | None
    loss: int | None


class PuzzleHint(BaseModel):
    puzzle_id: int
    square: str


class PuzzleDetail(BaseModel):
    generation: PuzzleGeneration
    today: date
    thresholds: Thresholds
    puzzle: PuzzleItem
    game: PuzzleGame | None
    engine: EngineUsed | None
    rating: PuzzleRating


class AttemptRequest(BaseModel):
    move: str | None = Field(default=None, max_length=10)
    moves: list[Annotated[str, Field(max_length=10)]] | None = Field(default=None, min_length=1, max_length=20)
    give_up: StrictBool = False  # só o JSON true/false: "yes", "on", 1 e "true" (texto) são 422
    today: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    hinted: StrictBool = False
    duration_ms: StrictInt | None = Field(default=None, ge=0, le=3_600_000)


class PuzzleAttemptResult(BaseModel):
    puzzle_id: int
    correct: bool
    gave_up: bool
    counted: bool
    move: MoveRef | None
    solution: MoveRef | None
    line: list[MoveRef] | None
    mistake: MoveRef | None
    progress: PuzzleProgress | None
    today: date
    finished: bool
    reply: MoveRef | None


class QueueCounts(BaseModel):
    due: int
    new_available: int
    new_today: int
    new_per_day: int


class Queue(BaseModel):
    generation: PuzzleGeneration
    today: date
    counts: QueueCounts
    items: list[PuzzleItem]


class TrailStates(BaseModel):
    new: int
    learning: int
    reviewing: int
    mastered: int


class Trail(BaseModel):
    phase: Phase
    theme: Theme
    errors: int
    avg_loss: float | None
    total: int
    unlocked: int
    solved: int
    states: TrailStates
    due: int
    status: Literal["done", "open"]
    order: int


class MapTotals(TrailStates):
    puzzles: int
    due: int


class MapCoverage(BaseModel):
    errors: int
    puzzles: int
    discarded: int


class UnlockRule(BaseModel):
    initial: int
    step: int
    per_solved: int
    new_per_day: int


class TrainingMap(BaseModel):
    generation: PuzzleGeneration
    today: date
    totals: MapTotals
    coverage: MapCoverage
    unlock: UnlockRule
    trails: list[Trail]


class JourneyNode(BaseModel):
    position: int
    puzzle_id: int | None
    state: Literal["done", "current", "open", "locked"]
    theme: Theme | None


class DailyPuzzle(BaseModel):
    puzzle_id: int | None
    theme: Theme | None
    phase: Phase | None
    difficulty: Difficulty | None
    done: bool


class GoalProgress(BaseModel):
    done: int
    target: int


RunMode = Literal["storm", "streak"]


class TrainingRunRequest(BaseModel):
    mode: RunMode
    score: StrictInt = Field(ge=0, le=10_000)
    today: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class TrainingRunResult(BaseModel):
    mode: RunMode
    score: int
    best: int
    is_record: bool


class TrainingRecords(BaseModel):
    storm: int | None
    streak: int | None


class Journey(BaseModel):
    level: int
    total: int
    nodes: list[JourneyNode]
    daily: DailyPuzzle
    goal: GoalProgress
    week_challenge: GoalProgress
    records: TrainingRecords


class DayStats(BaseModel):
    date: Day
    reviewed: int
    correct: int


class ThemeStats(BaseModel):
    theme: Theme
    reviewed: int
    correct: int
    accuracy: float | None


class RatingPoint(BaseModel):
    date: Day
    rating: int | None


class TrainingRating(BaseModel):
    current: int | None
    delta: int | None
    weekly: list[RatingPoint]


class ThemePhaseStats(BaseModel):
    theme: Theme
    phase: Phase
    reviewed: int
    correct: int
    accuracy: float | None
    rating: int | None


class PhaseStats(BaseModel):
    phase: Phase
    reviewed: int
    correct: int
    accuracy: float | None
    rating: int | None


class BoxStats(BaseModel):
    box: int
    reviewed: int
    correct: int
    accuracy: float | None


class ThemeOverview(BaseModel):
    theme: Theme
    total: int
    solved: int
    accuracy: float | None
    rating: int | None
    missed_recent: int
    allowed_recent: int


class TrainingThemes(BaseModel):
    recent_games: int
    themes: list[ThemeOverview]


class ErrorReason(BaseModel):
    reason: Literal["too_fast", "ignored_threat", "short_calc"]
    count: int
    share: float


class TrainingStats(BaseModel):
    generation: PuzzleGeneration
    today: date
    reviewed: int
    correct: int
    accuracy: float | None
    streak_days: int
    best_streak_days: int
    by_day: list[DayStats]
    by_theme: list[ThemeStats]
    solved_total: int
    previous_accuracy: float | None
    rating: TrainingRating
    by_theme_phase: list[ThemePhaseStats]
    by_phase: list[PhaseStats]
    by_box: list[BoxStats]
    avg_duration_ms: int | None
    avg_correct_ms: int | None
    avg_wrong_ms: int | None
    error_reasons: list[ErrorReason]


# --- etapa 6: dicas com LLM ---

TipsErrorCode = Literal[
    "provider_unreachable", "provider_timeout", "provider_auth", "provider_error",
    "provider_truncated", "provider_refused", "invalid_response", "no_valid_tips", "internal_error",
]


class TipsGeneration(BaseModel):
    state: Literal["idle", "running", "failed"] = "idle"
    step: Literal["waiting_provider", "retrying", "saving"] | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: TipsErrorCode | None = None
    message: str | None = None
    # False: a conexão nem abriu, nada saiu da máquina. True: o resumo pode ter chegado ao provedor (inclui o erro
    # interno, em que não dá para saber: supõe-se o pior). null: sem erro.
    data_may_have_been_sent: bool | None = None
    # {batch, tips, retried, discarded: [{reason, title}]}; `batch` é null (e `tips` 0, `outcome` "no_tips")
    # quando o modelo respondeu bem, mas os dados não sustentam dicas.
    result: dict | None = None


class Destination(BaseModel):
    host: str | None
    local: bool
    via_proxy: bool  # o proxy do ambiente (HTTP(S)_PROXY) carregaria a chamada; nunca é local


class TipsLimits(BaseModel):
    max_tips: int
    key_positions: int
    timeout_seconds: int


class TipsStatus(BaseModel):
    configured: bool
    problem: str | None
    problem_message: str | None
    provider: str
    model: str | None
    api_key_set: bool
    destination: Destination | None
    limits: TipsLimits
    prompt_version: int
    generation: TipsGeneration


class SummaryDestination(Destination):
    provider: str
    model: str


class SummaryPrompt(BaseModel):
    version: int
    system: str
    user_prefix: str
    max_tips: int


class TipsSummary(BaseModel):
    hash: str
    estimated_tokens: int
    empty: bool
    reason: str | None
    summary: dict
    prompt: SummaryPrompt
    destination: SummaryDestination | None


class GenerateRequest(BaseModel):
    # StrictBool: só o JSON `true` autoriza o envio. "yes", "on", "true" (texto) e 1 são 422, não "sim".
    confirm_send: StrictBool = False
    summary_hash: str | None = None
    time_class: TimeClass | None = None
    force: StrictBool = False


class GenerateResponse(BaseModel):
    reused: bool
    batch: int | None
    generation: TipsGeneration


class TipSource(BaseModel):
    key: str
    stat: dict  # retrato do item do resumo na hora da geração


class TipAction(BaseModel):
    type: Literal["open_trail", "open_opening", "open_position"]
    label: str
    target: dict


class TipItem(BaseModel):
    id: int
    position: int
    title: str
    explanation: str
    priority: Literal["high", "medium", "low"]
    feedback: Literal["useful", "dismissed"] | None
    sources: list[TipSource]
    action: TipAction | None


class BatchInfo(BaseModel):
    id: int
    created_at: datetime
    provider: str
    model: str
    prompt_version: int
    summary_hash: str
    time_class: TimeClass | None


class TipBatchSummary(BatchInfo):
    tips: int
    useful: int
    dismissed: int


class TipBatch(BatchInfo):
    outdated: bool  # o resumo de hoje é outro: há partidas ou análises novas


class TipList(BaseModel):
    batch: TipBatch | None
    tips: list[TipItem]
    generation: TipsGeneration


class TipBatchList(BaseModel):
    batches: list[TipBatchSummary]


class FeedbackRequest(BaseModel):
    feedback: Literal["useful", "dismissed"] | None  # obrigatório; null limpa


# --- Etapa 8: motor interativo e cache de avaliações ---


class EngineMove(BaseModel):
    uci: str
    san: str


class EngineEvaluation(BaseModel):
    cp: int | None
    mate: int | None


class EngineLine(BaseModel):
    rank: int
    eval: EngineEvaluation  # das brancas
    white_win_chance: float
    move: EngineMove
    pv: list[EngineMove]


class EngineEvalLine(EngineLine):
    depth: int | None


class EngineEvalReady(BaseModel):
    status: Literal["ready"] = "ready"
    fen: str
    epd: str
    turn: Color
    requested_depth: int
    requested_multipv: int
    depth: int
    truncated: bool
    source: Literal["cache", "engine", "rules"]
    engine: str | None
    terminal: Literal["checkmate", "stalemate"] | None
    lines: list[EngineEvalLine]
    complete: Literal[True] = True


class EngineJobInfo(BaseModel):
    state: Literal["queued", "running"]
    queue_position: int | None
    waited_ms: int


class EngineEvalPending(BaseModel):
    status: Literal["pending"] = "pending"
    fen: str
    epd: str
    turn: Color
    requested_depth: int
    requested_multipv: int
    job: EngineJobInfo
    retry_after_ms: int = 500
    depth: int | None = None
    lines: list[EngineEvalLine] = Field(default_factory=list)
    complete: Literal[False] = False


class EngineLastError(BaseModel):
    code: Literal["engine_not_found", "engine_failed", "internal_error"]
    message: str
    at: datetime


class EngineInteractiveStatus(BaseModel):
    available: bool
    version: str | None
    state: Literal["idle", "busy", "unavailable"]
    workers: int
    engines_running: int
    busy: int
    queued: int
    queue_limit: int
    threads: int
    hash_mb: int
    time_limit: int
    searches_run: int
    restarts: int
    last_error: EngineLastError | None


class EngineCacheStatus(BaseModel):
    rows: int
    max_rows: int
    hits: int
    misses: int


class EngineBatchStatus(BaseModel):
    analysis: str
    analysis_workers: int
    puzzle_generation: str
    nice: int


class EngineStatusResponse(BaseModel):
    interactive: EngineInteractiveStatus
    cache: EngineCacheStatus
    batch: EngineBatchStatus
    cpu_count: int


class DeepRequest(BaseModel):
    fen: str = Field(max_length=100)
    depth: Annotated[int, Field(strict=True, ge=20, le=24)] | None = None
    multipv: Annotated[int, Field(strict=True, ge=3, le=5)] | None = None


class DeepLine(EngineLine):
    loss: float


class DeepError(BaseModel):
    code: str
    message: str


class DeepAnalysis(BaseModel):
    id: str
    partial: bool
    fen: str
    epd: str
    turn: Color
    requested_depth: int
    requested_multipv: int
    depth: int
    source: Literal["cache", "engine", "rules"]
    engine: str | None
    terminal: Literal["checkmate", "stalemate"] | None
    queue_position: int | None
    elapsed_ms: int
    time_limit_ms: int
    lines: list[DeepLine]
    error: DeepError | None


class DeepAnalysisActive(DeepAnalysis):
    status: Literal["queued", "running"]
    retry_after_ms: int


class DeepAnalysisFinished(DeepAnalysis):
    status: Literal["done", "cancelled", "failed"]


class BotMoveRequest(BaseModel):
    start_fen: str | None = Field(default=None, max_length=100)
    moves: list[Annotated[str, Field(max_length=5)]] = Field(max_length=1000)
    level: StrictInt | str
    color: Literal["white", "black"]
    seed: int | None = None


class BotMove(BaseModel):
    uci: str
    thinking_ms: int


class EngineCacheRemoved(BaseModel):
    removed: int


CatalogTheme = Literal[CATALOG_THEMES]
CatalogGroup = Literal["tactics", "mates", "middlegame", "endgames"]


class CatalogThemeItem(BaseModel):
    theme: CatalogTheme
    group: CatalogGroup
    total: int
    solved: int
    missed_recent: int


class CatalogStats(BaseModel):
    rating: int | None
    attempts: int
    solved: int
    accuracy: float | None


class Catalog(BaseModel):
    available: bool
    imported_at: datetime | None
    stats: CatalogStats
    themes: list[CatalogThemeItem]


class CatalogPuzzleRequest(BaseModel):
    today: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class OpeningCatalogItem(BaseModel):
    family: str
    total: int
    solved: int
    games: int


class OpeningCatalog(BaseModel):
    available: bool
    imported_at: datetime | None
    openings: list[OpeningCatalogItem]


class OpeningPuzzleRequest(CatalogPuzzleRequest):
    family: str = Field(min_length=1, max_length=100)


class RunPuzzle(BaseModel):
    lichess_id: str
    fen: str
    moves: list[str]
    rating: int


class RunPuzzles(BaseModel):
    mode: RunMode
    puzzles: list[RunPuzzle]


class SettingsAccount(BaseModel):
    configured: bool
    source: Literal["env"] = "env"


class SettingsEngine(BaseModel):
    version: str | None
    analysis_depth: int
    analysis_workers: int
    analysis_mode: AnalysisMode
    deep_depth: int
    interactive_threads: int
    interactive_hash_mb: int


class SettingsData(BaseModel):
    db_size_bytes: int | None


class AppSettings(BaseModel):
    account: SettingsAccount
    engine: SettingsEngine
    data: SettingsData
