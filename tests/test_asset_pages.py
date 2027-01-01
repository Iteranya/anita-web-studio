# tests/test_asset_pages.py
"""Phase 3.5 — code asset pages: css / js page types served at /css/{slug} & /js/{slug}."""

from tests.helpers import add_admin, add_page, add_role, add_user, login, login_as

CSS_BODY = "body { color: rebeccapurple; }"
JS_BODY = "console.log('hi from anita');"


def _admin(client, db):
    add_admin(db, "admin1")
    login(client, "admin1")


# ═══ authoring / permissions ═══

def test_creating_css_page_requires_css_permission(client, db_session):
    add_role(db_session, "editor", ["page:create", "html:create"])
    add_user(db_session, "ed1", role="editor")
    login_as(client, "ed1", "editor")

    r = client.post("/api/pages/", json={"slug": "theme", "title": "Theme", "type": "css"})
    assert r.status_code == 403

    add_role(db_session, "csser", ["page:create", "css:create"])
    add_user(db_session, "c1", role="csser")
    login_as(client, "c1", "csser")
    r = client.post("/api/pages/", json={"slug": "theme", "title": "Theme", "type": "css"})
    assert r.status_code == 201, r.text
    assert r.json()["type"] == "css"


def test_markdown_type_still_rejected(client, db_session):
    _admin(client, db_session)
    r = client.post("/api/pages/", json={"slug": "md", "title": "MD", "type": "markdown"})
    assert r.status_code == 422


def test_source_endpoint_requires_type_permission(client, db_session):
    add_page(db_session, "theme", type="css", html=CSS_BODY, labels=["any:update", "any:read"])

    add_role(db_session, "editor", ["page:update", "html:update"])
    add_user(db_session, "ed1", role="editor")
    login_as(client, "ed1", "editor")
    r = client.put("/api/pages/theme/source", json={"html": "h1{}"})
    assert r.status_code == 403

    add_role(db_session, "csser", ["page:update", "css:update"])
    add_user(db_session, "c1", role="csser")
    login_as(client, "c1", "csser")
    r = client.put("/api/pages/theme/source", json={"html": "h1{}"})
    assert r.status_code == 200, r.text


def test_legacy_html_endpoint_is_alias_for_assets(client, db_session):
    add_page(db_session, "theme", type="css", html=CSS_BODY, labels=["any:read"])
    _admin(client, db_session)
    r = client.put("/api/pages/theme/html", json={"html": "p { color: blue; }"})
    assert r.status_code == 200, r.text


def test_type_change_requires_new_type_permission(client, db_session):
    add_page(db_session, "page-one", type="html", html="<h1>x</h1>", labels=["any:update", "any:read"])

    add_role(db_session, "editor", ["page:update", "html:update"])
    add_user(db_session, "ed1", role="editor")
    login_as(client, "ed1", "editor")
    r = client.put("/api/pages/page-one", json={"type": "css"})
    assert r.status_code == 403


# ═══ public serving ═══

def test_css_asset_served_with_content_type(client, db_session):
    add_page(db_session, "theme", type="css", html=CSS_BODY, labels=["any:read"])
    r = client.get("/css/theme")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/css")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "max-age=60" in r.headers["cache-control"]
    assert r.text == CSS_BODY


def test_js_asset_served_with_content_type(client, db_session):
    add_page(db_session, "app", type="js", html=JS_BODY, labels=["any:read"])
    r = client.get("/js/app")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/javascript")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.text == JS_BODY


def test_asset_requires_any_read_label(client, db_session):
    add_page(db_session, "private-css", type="css", html=CSS_BODY, labels=[])
    add_page(db_session, "head-only", type="js", html=JS_BODY, labels=["sys:head"])
    assert client.get("/css/private-css").status_code == 404
    assert client.get("/js/head-only").status_code == 404


def test_asset_kind_must_match_route(client, db_session):
    add_page(db_session, "theme", type="css", html=CSS_BODY, labels=["any:read"])
    assert client.get("/js/theme").status_code == 404
    assert client.get("/css/theme").status_code == 200


def test_html_routes_never_serve_asset_pages(client, db_session):
    add_page(db_session, "theme", type="css", html=CSS_BODY, labels=["any:read", "sys:head", "main:site"])
    assert client.get("/theme").status_code == 404
    assert client.get("/site/theme").status_code == 404
    # and the asset route works
    assert client.get("/css/theme").status_code == 200


def test_asset_etag_conditional_304(client, db_session):
    add_page(db_session, "theme", type="css", html=CSS_BODY, labels=["any:read"])
    r1 = client.get("/css/theme")
    etag = r1.headers["etag"]
    assert etag

    r2 = client.get("/css/theme", headers={"If-None-Match": etag})
    assert r2.status_code == 304
    assert r2.content == b""

    add_page(db_session, "theme2", type="css", html=CSS_BODY, labels=["any:read"])
    r3 = client.get("/css/theme2", headers={"If-None-Match": '"stale"'})
    assert r3.status_code == 200


def test_preview_rejects_asset_pages(client, db_session):
    _admin(client, db_session)
    add_page(db_session, "theme", type="css", html=CSS_BODY, labels=["any:read", "sys:head"])
    assert client.get("/anita/preview/theme").status_code == 404


# ═══ list by type ═══

def test_list_pages_by_type(client, db_session):
    _admin(client, db_session)
    add_page(db_session, "home", type="html", html="<h1>home</h1>", labels=["any:read"])
    add_page(db_session, "theme", type="css", html=CSS_BODY, labels=["any:read"])
    add_page(db_session, "app", type="js", html=JS_BODY, labels=["any:read"])

    assert {p["slug"] for p in client.get("/api/pages/list/css").json()} == {"theme"}
    assert {p["slug"] for p in client.get("/api/pages/list/js").json()} == {"app"}
    assert {p["slug"] for p in client.get("/api/pages/list/html").json()} == {"home"}
    assert client.get("/api/pages/list/markdown").status_code == 404


def test_full_asset_authoring_roundtrip(client, db_session):
    """Admin creates a js page, edits via /source, serves it publicly."""
    _admin(client, db_session)
    r = client.post("/api/pages/", json={"slug": "lib", "title": "Lib", "type": "js"})
    assert r.status_code == 201, r.text
    assert r.json()["type"] == "js"

    r = client.put("/api/pages/lib/source", json={"html": "export const x = 1;", "labels": ["any:read"]})
    assert r.status_code == 200, r.text

    r = client.get("/js/lib")
    assert r.status_code == 200
    assert r.text == "export const x = 1;"
    assert r.headers["content-type"].startswith("text/javascript")
