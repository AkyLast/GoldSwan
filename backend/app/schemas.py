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
