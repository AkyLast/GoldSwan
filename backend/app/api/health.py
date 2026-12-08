from fastapi import APIRouter

from app.api.deps import OptionalUsernameDep
from app.schemas import Health

router = APIRouter()


@router.get("/health")
def health(username: OptionalUsernameDep) -> Health:
    return Health(username=username)
