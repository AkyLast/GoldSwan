"""Formatos de resposta da API. Espelham docs/API.md."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Color = Literal["white", "black"]
TimeClass = Literal["bullet", "blitz", "rapid", "daily"]
GroupBy = Literal["family", "variation"]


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


class Summary(ColorSummary):
    by_color: ByColor


class OpeningRow(BaseModel):
    name: str
    eco: str | None
    color: Color
    games: int
    wins: int
    draws: int
    losses: int
    score: float


class OpeningList(BaseModel):
    openings: list[OpeningRow]


# --- Etapa 2: análise e erros ---

Phase = Literal["opening", "middlegame", "endgame"]
Classification = Literal["inaccuracy", "mistake", "blunder"]


class AnalysisParams(BaseModel):
    limit: int
    time_class: TimeClass | None
    retry_failed: bool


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
    analysis_status: AnalysisState
    errors: UserErrors | None


class GameList(BaseModel):
    total: int
    limit: int
    offset: int
    games: list[GameItem]


class EngineUsed(BaseModel):
    version: str
    depth: int


class EvaluationOut(BaseModel):
    cp: int | None
    mate: int | None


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


class GameDetail(BaseModel):
    game: GameItem
    engine: EngineUsed | None
    thresholds: Thresholds
    moves: list[GameMove]


class GameAnalysisRequest(BaseModel):
    game_id: int
    analysis_status: Literal["queued", "analyzing", "done"]
    analysis: AnalysisStatus
