from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.core.database import get_db
from backend.app.main import create_app
from backend.app.models import School, User


def test_empty_database_auto_seeds_demo_login_on_startup():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    application = create_app(test_engine)

    def override_get_db():
        with session_factory() as session:
            yield session

    application.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(application) as client:
            login = client.post(
                "/api/v1/auth/demo-login",
                json={"role": "PRINCIPAL"},
            )
            assert login.status_code == 200, login.text
            assert login.json()["user"]["email"] == "principal@campuspulse.pk"

        with session_factory() as db:
            assert db.scalar(select(func.count()).select_from(School)) == 1
            school = db.scalar(select(School))
            assert school is not None
            assert school.name == "Horizon International Academy"
            assert db.scalar(
                select(func.count()).select_from(User).where(User.school_id == school.id)
            ) >= 20
    finally:
        application.dependency_overrides.clear()
        test_engine.dispose()
