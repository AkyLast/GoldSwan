"""Dependências compartilhadas pelas rotas."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.services.sincronizacao import SyncManager


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def get_sync_manager(request: Request) -> SyncManager:
    return request.app.state.sync_manager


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
OptionalUsernameDep = Annotated[str | None, Depends(get_username)]
UsernameDep = Annotated[str, Depends(require_username)]
