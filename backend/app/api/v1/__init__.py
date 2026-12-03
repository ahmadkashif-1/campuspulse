from fastapi import APIRouter

from backend.app.api.v1.attendance import router as attendance_router
from backend.app.api.v1.campaigns import router as campaigns_router
from backend.app.api.v1.actions import router as actions_router
from backend.app.api.v1.dashboard import router as dashboard_router
from backend.app.api.v1.demo import router as demo_router
from backend.app.api.v1.imports import router as imports_router
from backend.app.api.v1.proxies import router as proxies_router
from backend.app.api.v1.settings import router as settings_router
from backend.app.api.v1.workspaces import router as workspaces_router

router = APIRouter()
router.include_router(actions_router)
router.include_router(dashboard_router)
router.include_router(demo_router)
router.include_router(settings_router)
router.include_router(imports_router)
router.include_router(proxies_router)
router.include_router(attendance_router)
router.include_router(campaigns_router)
router.include_router(workspaces_router)
