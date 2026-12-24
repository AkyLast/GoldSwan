from typing import Literal

from pydantic import BaseModel

Publication = Literal["off", "label", "full"]
AnchorMode = Literal["recorded", "before_reconstructed"]
ItemReason = Literal[
    "not_found", "not_analyzed", "analysis_failed", "incomplete_evaluations", "curve_invalid", "publication_off",
]
SideReason = Literal["no_rating", "rating_out_of_grid", "daily_not_in_sample", "short_game", "invalid_accuracy"]
Bound = Literal["lower", "upper"]
Status = Literal["ok", "unavailable"]


class RatingBand(BaseModel):
    low: int
    high: int


class GameRatingSide(BaseModel):
    status: Status
    reason: SideReason | None
    anchor_rating: int | None
    recorded_rating: int | None
    accuracy: float | None
    expected_accuracy: float | None
    diff_pp: float | None
    estimate: int | None
    bound: Bound | None
    floor_applied: bool
    band: RatingBand | None
    curve_platform: str
    curve_depth: int | None
    analysis_depth: int | None
    warnings: list[str]


class GameRatingItem(BaseModel):
    game_id: int
    status: Status
    reason: ItemReason | None
    user: GameRatingSide | None
    opponent: GameRatingSide | None


class GameRatings(BaseModel):
    version: str
    publication: Publication
    publication_configured: Publication
    anchor: AnchorMode
    median_adjust: float
    mate_zero_compat_colab: bool
    items: list[GameRatingItem]
