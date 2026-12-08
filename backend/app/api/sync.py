from fastapi import APIRouter

from app.api.deps import OptionalUsernameDep, SyncManagerDep, UsernameDep
from app.api.errors import ApiError
from app.schemas import SyncStatus
from app.services.sincronizacao import SyncInProgress

router = APIRouter()


@router.post("/sync", status_code=202)
def start_sync(username: UsernameDep, manager: SyncManagerDep) -> SyncStatus:
    try:
        return manager.start(username)
    except SyncInProgress:
        raise ApiError(409, "sync_in_progress", "Já existe uma sincronização em andamento.") from None


@router.get("/sync")
def sync_status(username: OptionalUsernameDep, manager: SyncManagerDep) -> SyncStatus:
    return manager.status(username)
