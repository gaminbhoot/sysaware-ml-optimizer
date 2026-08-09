from fastapi import APIRouter
from ..services import health as health_svc
from sysaware.infrastructure.store import get_db_diagnostics

router = APIRouter(prefix="/api")

@router.get("/health")
async def health():
    return health_svc.check_health()

@router.get("/health/db")
async def health_db():
    return get_db_diagnostics()
