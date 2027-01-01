# tests/conftest.py
import os

# Must be set BEFORE importing main / data.database:
# the engine reads DATABASE_URL at import, AuthService reads JWT_SECRET on use.
# Assigned (not setdefault) so a developer's exported DATABASE_URL never leaks into tests.
os.environ["JWT_SECRET"] = "test-secret-not-for-production"
os.environ["DATABASE_URL"] = "sqlite://"  # in-memory; lifespan create_all never touches disk
os.environ["ANITA_DISABLE_PB_RUNTIME"] = "1"  # never spawn a real PocketBase from tests

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from data.database import Base, get_db


class CSRFTestClient(TestClient):
    """TestClient that echoes the csrftoken cookie into X-CSRFToken on unsafe methods."""

    def request(self, method, url, *args, **kwargs):
        if str(method).upper() not in ("GET", "HEAD", "OPTIONS"):
            token = self.cookies.get("csrftoken")
            if token:
                headers = dict(kwargs.get("headers") or {})
                headers.setdefault("X-CSRFToken", token)
                kwargs["headers"] = headers
        return super().request(method, url, *args, **kwargs)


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
    CSRF-aware TestClient wired to the per-test database.
    Primes the csrftoken cookie so mutating calls work without extra ceremony.
    """
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with CSRFTestClient(app) as c:
        c.get("/anita/auth/login")  # primes the csrftoken cookie
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(scope="function")
def raw_client(db_session):
    """
    Plain TestClient (no automatic CSRF header) for negative CSRF tests.
    """
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
