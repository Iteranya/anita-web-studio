"""Favicon setting: config field, validation, /favicon.ico, shell <link rel=icon> injection."""

from tests.helpers import add_admin, add_page, login


def _admin(client, db_session):
    add_admin(db_session, "admin1")
    login(client, "admin1")


def test_favicon_default_is_builtin(client):
    r = client.get("/favicon.ico", follow_redirects=False)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/x-icon")
    assert len(r.content) > 100


def test_favicon_setting_redirects_and_public_config(client, db_session):
    _admin(client, db_session)
    r = client.post("/api/config/", json={"favicon": "/media/abc123.webp"})
    assert r.status_code == 200, r.text
    assert r.json()["favicon"] == "/media/abc123.webp"

    r = client.get("/favicon.ico", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/media/abc123.webp"

    pub = client.get("/api/config/public").json()
    assert pub["favicon"] == "/media/abc123.webp"


def test_favicon_setting_accepts_http_url_and_rejects_bad_values(client, db_session):
    _admin(client, db_session)
    r = client.post("/api/config/", json={"favicon": "https://cdn.example.com/icon.png"})
    assert r.status_code == 200, r.text
    assert client.get("/favicon.ico", follow_redirects=False).headers["location"] == "https://cdn.example.com/icon.png"

    for bad in ["javascript:alert(1)", "//evil.example/x.png", "data:text/html,<script>", "not a url"]:
        r = client.post("/api/config/", json={"favicon": bad})
        assert r.status_code == 422, bad


def test_favicon_cleared_falls_back_to_default(client, db_session):
    _admin(client, db_session)
    client.post("/api/config/", json={"favicon": "/media/x.webp"})
    r = client.post("/api/config/", json={"favicon": ""})
    assert r.status_code == 200
    r = client.get("/favicon.ico", follow_redirects=False)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/x-icon")


def test_favicon_link_injected_into_studio_auth_and_editor_shells(client, db_session):
    _admin(client, db_session)
    add_page(db_session, "sample", title="Sample", type="html", labels=["any:read", "sys:head"], html="<p>x</p>")
    client.post("/api/config/", json={"favicon": "/media/x.webp"})
    link = '<link rel="icon" href="/media/x.webp">'

    studio = client.get("/anita/dashboard").text
    assert link in studio
    assert "<!-- FAVICON_LINK -->" not in studio

    auth = client.get("/anita/auth/login").text
    assert link in auth

    editor = client.get("/anita/editor/sample").text
    assert link in editor


def test_favicon_shells_use_builtin_fallback_when_unset(client, db_session):
    _admin(client, db_session)
    studio = client.get("/anita/dashboard").text
    assert '<link rel="icon" href="/favicon.ico">' in studio
