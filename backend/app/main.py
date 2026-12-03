from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from backend.app.api.router import api_router
from backend.app.core.database import create_schema, engine
from backend.app.models import School

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = PROJECT_ROOT / "frontend"


def create_app(database_engine: Engine = engine) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        create_schema(database_engine)
        session_factory = sessionmaker(
            bind=database_engine,
            autoflush=False,
            expire_on_commit=False,
        )
        with session_factory() as db:
            school_count = db.scalar(select(func.count()).select_from(School))
            if school_count == 0:
                from scripts.seed_demo import seed_database

                seed_database(db)
        yield

    application = FastAPI(
        title="CampusPulse School Edition",
        description="School operations and authentication API",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.include_router(api_router)
    application.mount("/static", StaticFiles(directory=FRONTEND_DIR / "static"), name="static")

    @application.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")

    @application.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
