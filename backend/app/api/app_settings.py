import contextlib
from pathlib import Path

from fastapi import APIRouter, Request
from sqlalchemy.engine import URL

from app.api.deps import OptionalUsernameDep, SessionDep
from app.schemas import AppSettings, SettingsAccount, SettingsData, SettingsEngine

router = APIRouter(prefix="/settings")


def database_size(url: URL) -> int | None:
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return None
    path = Path(url.database)
    if not path.is_file():
        return None
    total = 0
    for part in (path, path.with_name(path.name + "-wal")):
        with contextlib.suppress(FileNotFoundError):
            total += part.stat().st_size
    return total


@router.get("")
def app_settings(request: Request, username: OptionalUsernameDep, session: SessionDep) -> AppSettings:
    settings = request.app.state.settings
    return AppSettings(
        account=SettingsAccount(configured=username is not None),
        engine=SettingsEngine(
            version=request.app.state.engine_service.status().version,
            analysis_depth=settings.analysis_depth,
            analysis_workers=settings.analysis_workers,
            analysis_mode=settings.analysis_mode,
            deep_depth=settings.engine_deep_depth,
            interactive_threads=settings.engine_interactive_threads,
            interactive_hash_mb=settings.engine_interactive_hash_mb,
        ),
        data=SettingsData(db_size_bytes=database_size(session.get_bind().url)),
    )
