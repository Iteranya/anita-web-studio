# tests/test_auth_shell.py
"""Auth flow: server-rendered shell injection (no HTMX), setup/login workflow."""

from pathlib import Path

from tests.helpers import add_admin, add_role, add_user, login, login_as

REPO = Path(__file__).resolve().parent.parent
AUTH = REPO / "static" / "auth"


def test_auth_setup_page_is_server_rendered_full_page(client):
    r = client.get("/auth/setup", follow_redirects=False)
    assert r.status_code == 200
    html = r.text
    # the view partial is injected server-side into the shell
    assert 'x-data="authManager"' in html
    assert "Create your" in html and "Admin Account" in html
    assert "<!-- AUTH_VIEW -->" not in html
    # no HTMX anywhere in the auth flow
    assert "htmx" not in html.lower()
    assert "hx-" not in html
    assert "authShell" not in html
    # csrf cookie issued (already present on the client after the initial prime)
    assert client.cookies.get("csrftoken")


def test_auth_login_page_is_server_rendered_full_page(client, db_session):
    add_admin(db_session, "admin1")
    r = client.get("/auth/login", follow_redirects=False)
    assert r.status_code == 200
    html = r.text
    assert 'x-data="authManager"' in html
    assert 'mode=\'login\'' in html
    assert "htmx" not in html.lower()


def test_auth_register_page_is_server_rendered_full_page(client):
    r = client.get("/auth/register", follow_redirects=False)
    assert r.status_code == 200
    html = r.text
    assert 'x-data="authManager"' in html
    assert "htmx" not in html.lower()


def test_auth_unknown_slug_404(client):
    assert client.get("/auth/whatever").status_code == 404


def test_redirect_chain_from_admin_when_logged_out(client):
    r = client.get("/anita", follow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"] == "/anita/dashboard"
    r = client.get("/anita/dashboard", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/auth"
    r = client.get("/auth", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/auth/setup"


def test_redirect_chain_after_init(client, db_session):
    add_admin(db_session, "admin1")
    r = client.get("/auth", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/auth/login"


def test_htmx_removed_from_auth_assets():
    assert not (AUTH / "alpine" / "authShell.js").exists()
    for path in [AUTH / "index.html", AUTH / "main.js", AUTH / "alpine" / "authManager.js",
                 AUTH / "views" / "login.html", AUTH / "views" / "setup.html", AUTH / "views" / "register.html"]:
        text = path.read_text(encoding="utf-8").lower()
        assert "htmx" not in text and "hx-" not in text, path
    shell = (AUTH / "index.html").read_text(encoding="utf-8")
    assert "<!-- AUTH_VIEW -->" in shell


def test_first_run_setup_works_on_fresh_db_without_roles(client, db_session):
    """Fresh DB (create_all only, empty roles table) must allow first-run setup."""
    from services.users import ensure_default_roles

    ensure_default_roles(db_session)
    from data import models
    roles = {r.role_name for r in db_session.query(models.Role).all()}
    assert {"admin", "editor", "viewer"} <= roles

    tok = client.cookies.get("csrftoken")
    r = client.post("/auth/setup", data={
        "username": "root", "password": "s3curepass!", "confirm_password": "s3curepass!",
    }, headers={"X-CSRFToken": tok})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "success"
    assert client.get("/auth/check-setup").json()["initialized"] is True


def test_setup_endpoint_seeds_roles_by_itself(client, db_session):
    """Even without startup seeding, /auth/setup must not fail on a missing admin role."""
    tok = client.cookies.get("csrftoken")
    r = client.post("/auth/setup", data={
        "username": "root", "password": "s3curepass!", "confirm_password": "s3curepass!",
    }, headers={"X-CSRFToken": tok})
    assert r.status_code == 200, r.text
    assert client.get("/auth/check-setup").json()["initialized"] is True
