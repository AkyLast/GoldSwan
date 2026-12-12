from dataclasses import replace

import chess
from fastapi import APIRouter, Request, Response

from app.api.engine import NO_STORE, line_json
from app.api.errors import ApiError
from app.schemas import DeepAnalysisActive, DeepAnalysisFinished, DeepError, DeepLine, DeepRequest
from app.services.analise_profunda import (
    ACTIVE, DeepAnalysisService, DeepClosed, DeepNotFound, DeepQueueFull, DeepRateLimited, DeepView,
)
from app.services.classificador import win_chance
from app.services.fila_analise import ERROR_MESSAGES
from app.services.motor_interativo import EngineFailed, InvalidPosition
from app.services.stockfish import EngineNotFound

router = APIRouter(prefix="/analysis/deep")

PV_PLIES = 12
RETRY_AFTER_MS = 1000
CLOSING_MESSAGE = "O motor está desligando. Tente de novo em instantes."
FAILURE_MESSAGES = {
    "engine_not_found": ERROR_MESSAGES["engine_not_found"],
    "engine_failed": "O Stockfish caiu durante esta avaliação. Tente de novo em alguns segundos.",
}


def not_found() -> ApiError:
    return ApiError(404, "analysis_not_found", "Análise não encontrada. Peça de novo.")


def lines_json(view: DeepView, board: chess.Board) -> list[DeepLine]:
    mover = "white" if board.turn else "black"
    best = win_chance(view.lines[0].evaluation, mover) if view.lines else 0.0
    return [
        DeepLine(
            **line_json(view.epd, replace(line, pv=line.pv[:PV_PLIES])).model_dump(),
            loss=round(max(0.0, best - win_chance(line.evaluation, mover)), 1),
        )
        for line in view.lines[: view.requested_multipv]
    ]


def view_json(view: DeepView, time_limit: float) -> DeepAnalysisActive | DeepAnalysisFinished:
    board = chess.Board(view.epd + " 0 1")
    fields = dict(
        id=view.id, status=view.status,
        partial=bool(view.lines) and view.depth < view.requested_depth,
        fen=board.fen(), epd=view.epd, turn="white" if board.turn else "black",
        requested_depth=view.requested_depth, requested_multipv=view.requested_multipv,
        depth=view.depth, source=view.source, engine=view.engine_version, terminal=view.terminal,
        queue_position=view.queue_position, elapsed_ms=round(view.elapsed * 1000),
        time_limit_ms=round(time_limit * 1000), lines=lines_json(view, board),
        error=DeepError(code=view.error, message=FAILURE_MESSAGES[view.error]) if view.error else None,
    )
    if view.status in ACTIVE:
        return DeepAnalysisActive(**fields, retry_after_ms=RETRY_AFTER_MS)
    return DeepAnalysisFinished(**fields)


@router.post("")
def start(body: DeepRequest, request: Request, response: Response) -> DeepAnalysisActive | DeepAnalysisFinished:
    response.headers.update(NO_STORE)
    service: DeepAnalysisService = request.app.state.deep_service
    try:
        view = service.request(body.fen, body.depth, body.multipv)
    except InvalidPosition as error:
        raise ApiError(422, "invalid_fen", str(error)) from None
    except DeepQueueFull:
        raise ApiError(
            429, "deep_queue_full", "Já há análises profundas na fila. Cancele uma ou espere terminar."
        ) from None
    except DeepRateLimited as error:
        raise ApiError(
            429, "deep_rate_limited", "Muitos pedidos de análise. Espere um pouco.",
            headers={"Retry-After": str(error.retry_after)},
        ) from None
    except EngineNotFound:
        raise ApiError(503, "engine_not_found", FAILURE_MESSAGES["engine_not_found"]) from None
    except (DeepClosed, EngineFailed):
        raise ApiError(503, "engine_failed", CLOSING_MESSAGE) from None
    return view_json(view, service.time_limit)


@router.get("/{analysis_id}")
def state(analysis_id: str, request: Request, response: Response) -> DeepAnalysisActive | DeepAnalysisFinished:
    response.headers.update(NO_STORE)
    service: DeepAnalysisService = request.app.state.deep_service
    try:
        view = service.get(analysis_id)
    except DeepNotFound:
        raise not_found() from None
    return view_json(view, service.time_limit)


@router.delete("/{analysis_id}", status_code=204, response_class=Response)
def cancel(analysis_id: str, request: Request) -> Response:
    try:
        request.app.state.deep_service.cancel(analysis_id)
    except DeepNotFound:
        raise not_found() from None
    return Response(status_code=204, headers=NO_STORE)
