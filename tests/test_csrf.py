# tests/test_csrf.py

from src import security
from tests.helpers import add_admin


def test_safe_method_issues_cookie(raw_client):
    r = raw_client.get("/anita/auth/login")
    assert r.status_code == 200
    assert "csrftoken" in raw_client.cookies


def test_mutating_without_cookie_or_header_is_rejected(raw_client):
    r = raw_client.post("/anita/auth/login", data={"username": "x", "password": "y"})
    assert r.status_code == 403
    assert "CSRF" in r.json()["detail"]


def test_mutating_with_cookie_but_no_header_is_rejected(raw_client):
    raw_client.get("/anita/auth/login")  # prime cookie
    r = raw_client.post("/anita/auth/login", data={"username": "x", "password": "y"})
    assert r.status_code == 403
    assert "missing" in r.json()["detail"].lower()


def test_mutating_with_wrong_header_is_rejected(raw_client):
    raw_client.get("/anita/auth/login")
    r = raw_client.post(
        "/anita/auth/login",
        data={"username": "x", "password": "y"},
        headers={"X-CSRFToken": "not-the-token"},
    )
    assert r.status_code == 403


def test_mutating_with_matching_header_is_accepted(raw_client, db_session):
    add_admin(db_session, "admin1")
    raw_client.get("/anita/auth/login")
    token = raw_client.cookies.get("csrftoken")

    r = raw_client.post(
        "/anita/auth/login",
        data={"username": "admin1", "password": "password123"},
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 200, r.text


def test_expired_csrf_cookie_rejected(raw_client, monkeypatch):
    raw_client.get("/anita/auth/login")
    token = raw_client.cookies.get("csrftoken")
    monkeypatch.setattr(security, "CSRF_MAX_AGE", -1)

    r = raw_client.post(
        "/anita/auth/login",
        data={"username": "x", "password": "y"},
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 403
