import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.core.database import get_db
from backend.app.main import create_app
from backend.app.models import Base
from scripts.seed_demo import seed_database


@pytest.fixture
def client():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    application = create_app(test_engine)

    def override_get_db():
        with TestingSessionLocal() as session:
            yield session

    application.dependency_overrides[get_db] = override_get_db
    with TestClient(application) as test_client:
        with TestingSessionLocal() as session:
            seed_database(session)
        yield test_client
    application.dependency_overrides.clear()
    test_engine.dispose()


@pytest.fixture
def seeded_session():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)
    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    with TestingSessionLocal() as session:
        seed_database(session)
        yield session
    test_engine.dispose()
