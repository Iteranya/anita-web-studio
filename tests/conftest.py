# tests/conftest.py
import os

# Must be set BEFORE importing main / data.database:
# the engine reads DATABASE_URL at import, AuthService reads JWT_SECRET on use.
# Assigned (not setdefault) so a developer's exported DATABASE_URL never leaks into tests.
os.environ["JWT_SECRET"] = "test-secret-not-for-production"
os.environ["DATABASE_URL"] = "sqlite://"  # in-memory; lifespan create_all never touches disk

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from data.database import Base, get_db


@pytest.fixture(scope="function")
def db_session():
    """
    Creates a fresh in-memory SQLite database session for a test.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        # Drop tables after test
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture(scope="function")
def client(db_session):
    """
    The TestClient that uses the db_session created above.
    """
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
