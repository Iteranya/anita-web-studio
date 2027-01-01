# tests/test_studio_shell.py
"""Phase 4.0 — Studio shell: generic view routing, permissions registry endpoint, editor access."""

import re
from pathlib import Path

from tests.helpers import add_admin, add_page, add_role, add_user, login, login_as

REPO = Path(__file__).resolve().parent.parent
ANITA = REPO / "static" / "anita"
VIEWS = ["dashboard", "page", "posts", "structure", "media", "collections", "records", "users", "config"]


def _admin(client, db):
    add_admin(db, "admin1")
    login(client, "admin1")


# ═══ admin shell ═══

def test_every_view_renders_the_shell_for_admin(client, db_session):
    _admin(client, db_session)
    for view in VIEWS:
        r = client.get(f"/anita/{view}")
        assert r.status_code == 200, view
        html = r.text
        assert f'data-view="{view}"' in html
        assert "<!-- VIEW_CONTENT -->" not in html
        assert "<!-- ACTIVE_TAB -->" not in html
        assert "<!-- USER_NAME -->" not in html
        assert "admin1" in html  # user display name injected into the sidebar
        assert "/static/anita/app.js" in html


def test_dashboard_view_exists_and_renders(client, db_session):
    _admin(client, db_session)
    r = client.get("/anita/dashboard")
    assert r.status_code == 200
    assert "not found" not in r.text.lower()
    assert "dash-pages-body" in r.text


def test_unknown_view_is_404(client, db_session):
    _admin(client, db_session)
    assert client.get("/anita/nope").status_code == 404
    assert client.get("/anita/..%2Fconfig").status_code in (404, 200)
    assert client.get("/anita/Upper").status_code == 404


def test_admin_requires_login(client):
    r = client.get("/anita/dashboard", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"].startswith("/anita/auth")


# ═══ permissions registry endpoint ═══

def test_permissions_endpoint_returns_registry(client, db_session):
    _admin(client, db_session)
    r = client.get("/api/users/permissions")
    assert r.status_code == 200
    items = r.json()["items"]
    names = [i["name"] for i in items]
    assert names == sorted(names)
    for required in ("*", "page:create", "html:update", "css:create", "js:update", "media:read", "pb:access"):
        assert required in names
    assert all(isinstance(i["description"], str) and i["description"] for i in items)


def test_permissions_endpoint_requires_role_read(client, db_session):
    add_role(db_session, "viewer", [])
    add_user(db_session, "v1", role="viewer")
    login_as(client, "v1", "viewer")
    assert client.get("/api/users/permissions").status_code == 403


# ═══ editor access ═══

def test_editor_loads_page_with_update_only_access(client, db_session):
    """An editor whose only access comes from an update label can still open the page."""
    add_role(db_session, "editor", ["html:update"])
    add_user(db_session, "ed1", role="editor")
    add_page(db_session, "secret-page", type="html", html="<h1>hi</h1>", labels=["any:update"])
    login_as(client, "ed1", "editor")

    r = client.get("/api/pages/secret-page")
    assert r.status_code == 200, r.text
    assert r.json()["html"] == "<h1>hi</h1>"
    assert client.get("/anita/editor/secret-page").status_code == 200


def test_editor_page_route_denies_without_update_permission(client, db_session):
    add_role(db_session, "viewer", [])
    add_user(db_session, "v1", role="viewer")
    add_page(db_session, "secret-page", type="html", html="<h1>hi</h1>", labels=["any:update"])
    login_as(client, "v1", "viewer")
    assert client.get("/anita/editor/secret-page").status_code == 403


# ═══ static structure ═══

def test_every_nav_item_has_view_and_module():
    index = (ANITA / "index.html").read_text(encoding="utf-8")
    navs = re.findall(r'data-nav="([a-z0-9_-]+)"', index)
    assert navs == VIEWS
    for view in navs:
        assert (ANITA / "views" / f"{view}.html").is_file(), f"missing views/{view}.html"
        assert (ANITA / "js" / f"{view}.js").is_file(), f"missing js/{view}.js"


def test_index_has_no_inline_scripts_and_views_have_no_script_tags():
    index = (ANITA / "index.html").read_text(encoding="utf-8")
    assert "<script>" not in index
    assert len(re.findall(r"<script\s", index)) == 2  # csrf.js (classic) + app.js (module)
    for view in (ANITA / "views").glob("*.html"):
        assert "<script" not in view.read_text(encoding="utf-8"), view.name


def test_old_manager_files_are_gone():
    for old in ("main.js", "js/pageManager.js", "js/mediaManager.js", "js/configManager.js",
                "js/structureManager.js", "js/userManager.js"):
        assert not (ANITA / old).exists(), f"legacy file still present: {old}"
