"""Dependências compartilhadas pelas rotas."""

from collections.abc import Iterator
from datetime import date
from typing import Annotated

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.services.fila_analise import AnalysisManager
from app.services.sincronizacao import SyncManager


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def get_sync_manager(request: Request) -> SyncManager:
    return request.app.state.sync_manager


def get_analysis_manager(request: Request) -> AnalysisManager:
    return request.app.state.analysis_manager


def get_username(request: Request) -> str | None:
    return request.app.state.settings.username


def require_username(request: Request) -> str:
    username = get_username(request)
    if not username:
        raise ApiError(
            409,
            "user_not_configured",
            "Defina CHESSCOM_USERNAME no arquivo .env e reinicie o servidor.",
        )
    return username


SessionDep = Annotated[Session, Depends(get_session)]
SyncManagerDep = Annotated[SyncManager, Depends(get_sync_manager)]
AnalysisManagerDep = Annotated[AnalysisManager, Depends(get_analysis_manager)]
OptionalUsernameDep = Annotated[str | None, Depends(get_username)]
UsernameDep = Annotated[str, Depends(require_username)]


def period(
    date_from: Annotated[date | None, Query(alias="from")] = None,  # "from" é palavra do Python
    date_to: Annotated[date | None, Query(alias="to")] = None,
) -> tuple[date | None, date | None]:
    if date_from and date_to and date_from > date_to:
        raise ApiError(422, "invalid_parameter", "Parâmetro inválido: from é depois de to.")
    return date_from, date_to


PeriodDep = Annotated[tuple[date | None, date | None], Depends(period)]
