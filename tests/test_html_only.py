# tests/test_html_only.py

from tests.helpers import add_admin, add_page, add_role, add_user, login_as

EDITOR_PERMS = [
    "page:create", "page:read", "page:update", "page:delete",
    "html:create", "html:read", "html:update", "html:delete",
]


def _editor(db):
    add_role(db, "editor", EDITOR_PERMS)
    add_user(db, "editor1", role="editor")


def test_creating_markdown_page_is_rejected(client, db_session):
    _editor(db_session)
    login_as(client, "editor1", "editor")
    r = client.post("/api/pages/", json={"slug": "md-page", "title": "MD", "type": "markdown"})
    assert r.status_code == 422


def test_creating_page_defaults_to_html_without_default_page(client, db_session):
    """create_page used to 404 when the default-page template was missing."""
    _editor(db_session)
    login_as(client, "editor1", "editor")
    r = client.post("/api/pages/", json={"slug": "fresh", "title": "Fresh"})
    assert r.status_code == 201, r.text
    assert r.json()["type"] == "html"


def test_changing_type_to_markdown_is_rejected(client, db_session):
    _editor(db_session)
    add_page(db_session, "page-one")
    login_as(client, "editor1", "editor")
    r = client.put("/api/pages/page-one", json={"type": "markdown"})
    assert r.status_code == 422


def test_markdown_endpoints_are_gone(client, db_session):
    add_page(db_session, "md-old", type="markdown", markdown="hello", labels=["any:read", "sys:head"])
    assert client.get("/api/pages/list/markdown").status_code == 404
    r = client.put("/api/pages/md-old/markdown", json={"markdown": "x"})
    assert r.status_code in (404, 405)


def test_legacy_markdown_page_is_not_served_or_previewed(client, db_session):
    add_admin(db_session, "admin1")
    add_page(db_session, "md-old", type="markdown", markdown="hello", labels=["any:read", "sys:head"])

    # anonymous public serving -> 404 (HTML-only)
    assert client.get("/md-old").status_code == 404

    # even an admin cannot preview it
    login_as(client, "admin1", "admin")
    assert client.get("/anita/preview/md-old").status_code == 404
    assert client.get("/md-old").status_code == 404


def test_html_page_still_serves_publicly(client, db_session):
    add_page(db_session, "pub-html", html="<h1>Hi</h1>", labels=["sys:head", "any:read"])
    r = client.get("/pub-html")
    assert r.status_code == 200
    assert "<h1>Hi</h1>" in r.text


def test_page_response_schema_has_no_markdown_field(client, db_session):
    add_admin(db_session, "admin1")
    add_page(db_session, "pub-html", html="<p>x</p>", labels=["any:read"])
    login_as(client, "admin1", "admin")
    body = client.get("/api/pages/pub-html").json()
    assert "markdown" not in body
    assert body["type"] == "html"


def test_editor_route_requires_edit_permission(client, db_session):
    _editor(db_session)
    add_role(db_session, "viewer", [])
    add_user(db_session, "viewer1", role="viewer")
    add_page(db_session, "editorial", html="<p>x</p>")

    # viewer cannot open the editor shell for someone else's page
    login_as(client, "viewer1", "viewer")
    assert client.get("/anita/editor/editorial").status_code == 403

    # editor can
    login_as(client, "editor1", "editor")
    assert client.get("/anita/editor/editorial").status_code == 200
