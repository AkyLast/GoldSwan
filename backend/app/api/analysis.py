from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import OptionalUsernameDep, UsernameDep
from app.api.errors import ApiError
from app.schemas import AnalysisStatus, TimeClass
from app.services.fila_analise import ERROR_MESSAGES, AnalysisInProgress, AnalysisManager
from app.services.stockfish import EngineNotFound

router = APIRouter(prefix="/analysis")


def get_analysis_manager(request: Request) -> AnalysisManager:
    return request.app.state.analysis_manager


ManagerDep = Annotated[AnalysisManager, Depends(get_analysis_manager)]


@router.post("", status_code=202)
def start_analysis(
    username: UsernameDep,
    manager: ManagerDep,
    limit: Annotated[int, Query(ge=1, le=10000)] = 100,
    time_class: TimeClass | None = None,
    retry_failed: bool = False,
) -> AnalysisStatus:
    try:
        return manager.start(username, limit, time_class, retry_failed)
    except AnalysisInProgress:
        raise ApiError(409, "analysis_in_progress", "Já existe uma análise em andamento.") from None
    except EngineNotFound:
        raise ApiError(503, "engine_not_found", ERROR_MESSAGES["engine_not_found"]) from None


@router.post("/stop")
def stop_analysis(username: OptionalUsernameDep, manager: ManagerDep) -> AnalysisStatus:
    return manager.stop(username)


@router.get("")
def analysis_status(username: OptionalUsernameDep, manager: ManagerDep) -> AnalysisStatus:
    return manager.status(username)
