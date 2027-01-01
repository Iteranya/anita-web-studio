# tests/test_auth_shell.py
"""Auth flow: server-rendered shell injection, plain HTML forms + vanilla JS (no HTMX, no Alpine)."""

from pathlib import Path

from tests.helpers import add_admin

REPO = Path(__file__).resolve().parent.parent
AUTH = REPO / "static" / "auth"


def test_auth_setup_page_is_server_rendered_full_page(client):
    r = client.get("/anita/auth/setup", follow_redirects=False)
    assert r.status_code == 200
    html = r.text
    # the view partial is injected server-side into the shell
    assert 'data-auth-view="setup"' in html
    assert 'id="auth-form"' in html
    assert "Create your" in html and "Admin Account" in html
    assert "<!-- AUTH_VIEW -->" not in html
    # no HTMX, no Alpine
    low = html.lower()
    assert "htmx" not in low and "x-data" not in low and "alpine" not in low
    # csrf cookie issued (already present on the client after the initial prime)
    assert client.cookies.get("csrftoken")


def test_auth_login_page_is_server_rendered_full_page(client, db_session):
    add_admin(db_session, "admin1")
    r = client.get("/anita/auth/login", follow_redirects=False)
    assert r.status_code == 200
    html = r.text
    assert 'data-auth-view="login"' in html
    assert 'id="auth-form"' in html
    assert 'name="username"' in html and 'name="password"' in html
    assert "htmx" not in html.lower() and "x-data" not in html.lower()


def test_auth_register_page_is_server_rendered_full_page(client):
    r = client.get("/anita/auth/register", follow_redirects=False)
    assert r.status_code == 200
    html = r.text
    assert 'data-auth-view="register"' in html
    assert "htmx" not in html.lower() and "x-data" not in html.lower()


def test_auth_unknown_slug_404(client):
    assert client.get("/anita/auth/whatever").status_code == 404


def test_redirect_chain_from_admin_when_logged_out(client):
    r = client.get("/anita", follow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"] == "/anita/dashboard"
    r = client.get("/anita/dashboard", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/anita/auth"
    r = client.get("/anita/auth", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/anita/auth/setup"


def test_redirect_chain_after_init(client, db_session):
    add_admin(db_session, "admin1")
    r = client.get("/anita/auth", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/anita/auth/login"



def test_legacy_auth_paths_redirect_to_anita(client):
    r = client.get("/auth", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/anita/auth"
    for slug in ("login", "setup", "register"):
        r = client.get(f"/auth/{slug}", follow_redirects=False)
        assert r.status_code == 301 and r.headers["location"] == f"/anita/auth/{slug}"
    assert client.get("/auth/whatever").status_code == 404

def test_auth_tree_is_plain_html_and_vanilla_js():
    """No HTMX, no Alpine, no component framework anywhere in the auth tree."""
    assert not (AUTH / "alpine").exists()
    assert not (AUTH / "alpine" / "authShell.js").exists()
    assert not (AUTH / "alpine" / "authManager.js").exists()
    for path in [AUTH / "index.html", AUTH / "main.js", AUTH / "api.js",
                 AUTH / "views" / "login.html", AUTH / "views" / "setup.html", AUTH / "views" / "register.html"]:
        text = path.read_text(encoding="utf-8").lower()
        assert "htmx" not in text and "hx-" not in text, path
        # comments mention "no alpine" — only forbidding directives/imports
        assert "x-data" not in text and "x-show" not in text and "x-init" not in text, path
        assert "@submit" not in text, path
        assert "vendor/alpine" not in text, path
    shell = (AUTH / "index.html").read_text(encoding="utf-8")
    assert "<!-- AUTH_VIEW -->" in shell
    assert "<script type=\"module\" src=\"/static/auth/main.js\">" in shell
    main_js = (AUTH / "main.js").read_text(encoding="utf-8")
    assert "import { authApi } from './api.js';" in main_js
    for slug in ("setup", "login", "register"):
        view = (AUTH / "views" / f"{slug}.html").read_text(encoding="utf-8")
        assert f'data-auth-view="{slug}"' in view
        assert '<form id="auth-form"' in view


def test_first_run_setup_works_on_fresh_db_without_roles(client, db_session):
    """Fresh DB (create_all only, empty roles table) must allow first-run setup."""
    from services.users import ensure_default_roles
    from data import models

    ensure_default_roles(db_session)
    roles = {r.role_name for r in db_session.query(models.Role).all()}
    assert {"admin", "editor", "viewer"} <= roles

    tok = client.cookies.get("csrftoken")
    r = client.post("/anita/auth/setup", data={
        "username": "root", "password": "s3curepass!", "confirm_password": "s3curepass!",
    }, headers={"X-CSRFToken": tok})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "success"
    assert client.get("/anita/auth/check-setup").json()["initialized"] is True


def test_setup_endpoint_seeds_roles_by_itself(client, db_session):
    """Even without startup seeding, /auth/setup must not fail on a missing admin role."""
    tok = client.cookies.get("csrftoken")
    r = client.post("/anita/auth/setup", data={
        "username": "root", "password": "s3curepass!", "confirm_password": "s3curepass!",
    }, headers={"X-CSRFToken": tok})
    assert r.status_code == 200, r.text
    assert client.get("/anita/auth/check-setup").json()["initialized"] is True
