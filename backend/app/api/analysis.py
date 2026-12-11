from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import AnalysisManagerDep, OptionalUsernameDep, UsernameDep
from app.api.errors import ApiError
from app.schemas import AnalysisMode, AnalysisStatus, TimeClass
from app.services.fila_analise import ERROR_MESSAGES, AnalysisInProgress
from app.services.stockfish import EngineNotFound

router = APIRouter(prefix="/analysis")


def in_progress_error() -> ApiError:
    return ApiError(409, "analysis_in_progress", "Já existe uma análise em andamento.")


def queue_stopping_error() -> ApiError:
    # Mesmo code de in_progress_error (o front trata igual); só o texto muda, porque
    # quem pede UMA partida só é recusado quando a fila está parando.
    return ApiError(
        409, "analysis_in_progress", "A análise está parando; tente de novo em instantes."
    )


def engine_not_found_error() -> ApiError:
    return ApiError(503, "engine_not_found", ERROR_MESSAGES["engine_not_found"])


@router.post("", status_code=202)
def start_analysis(
    username: UsernameDep,
    manager: AnalysisManagerDep,
    limit: Annotated[int, Query(ge=1, le=10000)] = 100,
    time_class: TimeClass | None = None,
    retry_failed: bool = False,
    mode: AnalysisMode | None = None,
) -> AnalysisStatus:
    try:
        return manager.start(username, limit, time_class, retry_failed, mode)
    except AnalysisInProgress:
        raise in_progress_error() from None
    except EngineNotFound:
        raise engine_not_found_error() from None


@router.post("/complete", status_code=202)
def complete_analysis(
    username: UsernameDep,
    manager: AnalysisManagerDep,
    limit: Annotated[int, Query(ge=1, le=10000)] = 100,
    time_class: TimeClass | None = None,
) -> AnalysisStatus:
    try:
        return manager.start_completion(username, limit, time_class)
    except AnalysisInProgress:
        raise in_progress_error() from None
    except EngineNotFound:
        raise engine_not_found_error() from None


@router.post("/stop")
def stop_analysis(username: OptionalUsernameDep, manager: AnalysisManagerDep) -> AnalysisStatus:
    return manager.stop(username)


@router.get("")
def analysis_status(username: OptionalUsernameDep, manager: AnalysisManagerDep) -> AnalysisStatus:
    return manager.status(username)
