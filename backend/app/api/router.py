from fastapi import APIRouter

from backend.app.api.auth import router as auth_router
from backend.app.api.principal import router as principal_router
from backend.app.api.v1 import router as workflows_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth_router)
api_router.include_router(principal_router)
api_router.include_router(workflows_router)
