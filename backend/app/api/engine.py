"""Rotas do motor interativo (etapa 8): estado e avaliação de uma posição. Contrato: docs/API.md, "Etapa 8"."""

import logging
import os
import time
from typing import Annotated, Literal

import chess
from fastapi import APIRouter, Query, Request, Response

from app.api.errors import ApiError
from app.schemas import (
    EngineBatchStatus, EngineCacheRemoved, EngineCacheStatus, EngineEvalLine, EngineEvalPending, EngineEvalReady,
    EngineEvaluation, EngineInteractiveStatus, EngineJobInfo, EngineLastError, EngineLine, EngineMove,
    EngineStatusResponse,
)
from app.services.avaliacoes import EvalLine, EvalResult
from app.services.classificador import win_chance
from app.services.fila_analise import ERROR_MESSAGES
from app.services.motor_interativo import (
    EngineFailed, EngineService, InvalidPosition, Pending, Priority, QueueFull, parse_position,
)
from app.services.stockfish import EngineNotFound

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/engine")

NO_STORE = {"Cache-Control": "no-store"}  # nada daqui deve ficar guardado pelo navegador (a posição é privada)
RETRY_AFTER_MS = 500
LIVE_RETRY_AFTER_MS = 250
PANEL_PATTERN = r"^[A-Za-z0-9_-]{1,32}$"
PRIORITIES = {"normal": Priority.NORMAL, "low": Priority.LOW}


def get_engine_service(request: Request) -> EngineService:
    return request.app.state.engine_service


def move_json(board: chess.Board, move: chess.Move) -> EngineMove:
    return EngineMove(uci=move.uci(), san=board.san(move))


def line_json(epd: str, line: EvalLine) -> EngineLine:
    board = chess.Board(epd + " 0 1")
    pv: list[EngineMove] = []
    for move in line.pv:
        if move not in board.legal_moves:  # linha adulterada no banco: corta aqui, nunca dá 500
            break
        pv.append(move_json(board, move))
        board.push(move)
    return EngineLine(
        rank=line.rank,
        eval=EngineEvaluation(cp=line.evaluation.cp, mate=line.evaluation.mate),
        white_win_chance=round(win_chance(line.evaluation, "white"), 1),
        move=pv[0],
        pv=pv,
    )


def eval_line_json(epd: str, line: EvalLine, depth: int | None) -> EngineEvalLine:
    return EngineEvalLine(**line_json(epd, line).model_dump(), depth=depth)


def ready_json(board: chess.Board, result: EvalResult) -> EngineEvalReady:
    lines = [eval_line_json(result.epd, line, result.depth) for line in result.lines if line.pv]
    return EngineEvalReady(
        fen=board.fen(), epd=result.epd, turn="white" if board.turn else "black",
        requested_depth=result.requested_depth, requested_multipv=result.requested_multipv,
        depth=result.depth, truncated=result.truncated, source=result.source, engine=result.engine_version,
        terminal=result.terminal, lines=lines,
    )


def failure(error: Exception) -> ApiError:
    if isinstance(error, EngineNotFound):
        return ApiError(503, "engine_not_found", ERROR_MESSAGES["engine_not_found"])
    if isinstance(error, QueueFull):
        return ApiError(503, "engine_failed", "O motor está ocupado. Tente de novo em instantes.")
    return ApiError(503, "engine_failed", "O Stockfish caiu durante esta avaliação. Tente de novo em alguns segundos.")


@router.get("/status")
def engine_status(request: Request, response: Response) -> EngineStatusResponse:
    response.headers.update(NO_STORE)
    app = request.app
    status = app.state.engine_service.status()
    settings = app.state.settings
    error = status.last_error
    return EngineStatusResponse(
        interactive=EngineInteractiveStatus(
            available=status.available, version=status.version, state=status.state,
            workers=status.workers, engines_running=status.engines_running, busy=status.busy,
            queued=status.queued, queue_limit=status.queue_limit,
            threads=settings.engine_interactive_threads, hash_mb=settings.engine_interactive_hash_mb,
            time_limit=int(status.time_limit), searches_run=status.searches_run, restarts=status.restarts,
            last_error=EngineLastError(**error) if error else None,
        ),
        cache=EngineCacheStatus(
            rows=status.cache_rows, max_rows=status.cache_max_rows, hits=status.cache_hits, misses=status.cache_misses
        ),
        batch=EngineBatchStatus(
            analysis=app.state.analysis_manager.state(), analysis_workers=settings.analysis_workers,
            puzzle_generation=app.state.puzzle_manager.state(), nice=settings.engine_batch_nice,
        ),
        cpu_count=os.cpu_count() or 1,
    )


@router.delete("/cache")
def clear_cache(request: Request) -> EngineCacheRemoved:
    return EngineCacheRemoved(removed=request.app.state.eval_cache.clear())


@router.get("/eval")
def engine_eval(
    request: Request,
    response: Response,
    fen: Annotated[str, Query(max_length=100)],
    depth: Annotated[int, Query(ge=1, le=22)] = 14,
    multipv: Annotated[int, Query(ge=1, le=5)] = 1,
    wait_ms: Annotated[int, Query(ge=0, le=5000)] = 1500,
    priority: Literal["normal", "low"] = "normal",
    prefetch: bool = False,
    panel: Annotated[str | None, Query(pattern=PANEL_PATTERN)] = None,
) -> EngineEvalReady | EngineEvalPending:
    response.headers.update(NO_STORE)
    if prefetch and priority != "low":
        raise ApiError(422, "invalid_parameter", "prefetch só vale com priority=low.")
    if prefetch and panel is not None:
        raise ApiError(422, "invalid_parameter", "panel não vale com prefetch.")
    service: EngineService = request.app.state.engine_service
    try:
        board = parse_position(fen)
    except InvalidPosition as error:
        raise ApiError(422, "invalid_fen", str(error)) from None
    started = time.monotonic()
    try:
        outcome = service.evaluate(
            board, depth, multipv, wait=wait_ms / 1000, priority=PRIORITIES[priority],
            time_limit=None, prefetch=prefetch, panel=panel,
        )
    except (EngineNotFound, EngineFailed, QueueFull) as error:
        raise failure(error) from None
    waited_ms = round((time.monotonic() - started) * 1000)  # o que esta chamada realmente esperou
    # Nunca a FEN no log (a posição é privada): só o que ajuda a medir.
    logger.info(
        "avaliação: depth=%s multipv=%s resultado=%s duração=%d ms",
        depth, multipv, "pending" if isinstance(outcome, Pending) else outcome.source, waited_ms,
    )
    if isinstance(outcome, Pending):
        partial_depth, partial_lines = outcome.partial or (None, ())
        lines = [
            eval_line_json(board.epd(), EvalLine(rank, line.evaluation, line.pv[:16]), line.depth)
            for rank, line in enumerate(partial_lines, start=1)
        ]
        return EngineEvalPending(
            fen=board.fen(), epd=board.epd(), turn="white" if board.turn else "black",
            requested_depth=depth, requested_multipv=multipv,
            job=EngineJobInfo(state=outcome.state, queue_position=outcome.queue_position, waited_ms=waited_ms),
            retry_after_ms=LIVE_RETRY_AFTER_MS if lines or panel is not None else RETRY_AFTER_MS,
            depth=partial_depth, lines=lines,
        )
    return ready_json(board, outcome)
