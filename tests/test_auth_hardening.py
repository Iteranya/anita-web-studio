# tests/test_auth_hardening.py

import src.ratelimit as ratelimit
from data import models
from tests.helpers import add_admin, add_page, add_role, add_setting, add_template, add_user, login


def test_register_disabled_by_default(client, db_session):
    add_role(db_session, "viewer", [])
    r = client.post("/auth/register", data={
        "username": "newbie",
        "password": "password123",
        "confirm_password": "password123",
    })
    assert r.status_code == 403
    assert "disabled" in r.json()["detail"].lower()


def test_register_enabled_creates_viewer(client, db_session):
    add_role(db_session, "viewer", [])
    add_setting(db_session, "allow_registration", True)
    r = client.post("/auth/register", data={
        "username": "newbie",
        "password": "password123",
        "confirm_password": "password123",
    })
    assert r.status_code == 201, r.text
    user = db_session.query(models.User).filter_by(username="newbie").first()
    assert user.role == "viewer"


def test_viewer_cannot_see_unlabeled_pages(client, db_session):
    add_role(db_session, "viewer", [])
    add_user(db_session, "viewer1", role="viewer")
    add_page(db_session, "secret-draft")                     # no labels -> private
    add_page(db_session, "public-page", labels=["any:read"])
    add_template(db_session)
    login(client, "viewer1")

    r = client.get("/page/list")
    assert r.status_code == 200
    slugs = [p["slug"] for p in r.json()]
    assert "public-page" in slugs
    assert "secret-draft" not in slugs

    assert client.get("/page/public-page").status_code == 200
    assert client.get("/page/secret-draft").status_code == 404

    # preview must obey the same rule
    assert client.get("/anita/preview/secret-draft").status_code == 404
    assert client.get("/anita/preview/public-page").status_code == 200


def test_page_read_permission_still_reads_all(client, db_session):
    add_role(db_session, "editor", ["page:read"])
    add_user(db_session, "editor1", role="editor")
    add_page(db_session, "secret-draft")
    login(client, "editor1")
    assert client.get("/page/secret-draft").status_code == 200


def test_author_can_read_own_unlabeled_page(client, db_session):
    add_role(db_session, "viewer", [])
    add_user(db_session, "writer1", role="viewer")
    add_page(db_session, "my-draft", author="writer1")
    add_template(db_session)
    login(client, "writer1")
    assert client.get("/page/my-draft").status_code == 200
    assert client.get("/anita/preview/my-draft").status_code == 200


def test_admin_can_preview_any_page(client, db_session):
    add_admin(db_session, "admin1")
    add_page(db_session, "secret-draft")
    add_template(db_session)
    login(client, "admin1")
    assert client.get("/anita/preview/secret-draft").status_code == 200


def test_anonymous_preview_redirects_to_auth(client, db_session):
    add_page(db_session, "public-page", labels=["any:read"])
    r = client.get("/anita/preview/public-page", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/auth"


def test_login_rate_limit(client, db_session, monkeypatch):
    monkeypatch.setattr(ratelimit, "MAX_FAILURES", 3)
    add_admin(db_session, "ratelimit-user")

    for _ in range(3):
        r = client.post("/auth/login", data={"username": "ratelimit-user", "password": "wrong"})
        assert r.status_code == 401

    r = client.post("/auth/login", data={"username": "ratelimit-user", "password": "wrong"})
    assert r.status_code == 429
    assert "Retry-After" in r.headers

    # even the correct password is blocked while the key is limited
    r = client.post("/auth/login", data={"username": "ratelimit-user", "password": "password123"})
    assert r.status_code == 429


def test_login_success_resets_rate_limit(client, db_session, monkeypatch):
    monkeypatch.setattr(ratelimit, "MAX_FAILURES", 3)
    add_admin(db_session, "ratelimit-user-2")

    for _ in range(2):
        assert client.post("/auth/login", data={"username": "ratelimit-user-2", "password": "wrong"}).status_code == 401

    assert client.post("/auth/login", data={"username": "ratelimit-user-2", "password": "password123"}).status_code == 200

    # counter was reset -> can fail twice again without hitting the limit
    for _ in range(2):
        assert client.post("/auth/login", data={"username": "ratelimit-user-2", "password": "wrong"}).status_code == 401
    assert client.post("/auth/login", data={"username": "ratelimit-user-2", "password": "password123"}).status_code == 200
