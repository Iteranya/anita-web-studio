# tests/test_reserved_slugs.py
"""Reserved slug guard: with the /anita (back office) + /api (JSON) split, the
root belongs to pages and only the few root-level names are off-limits."""

import pytest

from services.pages import RESERVED_SLUGS
from tests.helpers import add_admin, add_page, login

EXPECTED = {"api", "anita", "static"}

# Everything that used to be reserved is now a normal page slug.
NOW_ALLOWED = (
    "admin", "login", "blog", "auth", "editor", "media", "file",
    "page", "pb", "pb-public", "config", "users", "agent", "quiz", "css", "js",
)


def _admin(client, db):
    add_admin(db, "admin1")
    login(client, "admin1")


def test_reserved_slugs_are_only_root_namespace_owners():
    assert set(RESERVED_SLUGS) == EXPECTED


@pytest.mark.parametrize("slug", sorted(EXPECTED))
def test_create_page_rejects_reserved_slug(client, db_session, slug):
    _admin(client, db_session)
    r = client.post("/api/pages/", json={"title": slug.title(), "slug": slug, "type": "html"})
    assert r.status_code == 400, f"{slug}: {r.status_code} {r.text}"
    assert "reserved" in r.json()["detail"].lower()


@pytest.mark.parametrize("slug", NOW_ALLOWED)
def test_create_page_allows_former_reserved_slugs(client, db_session, slug):
    _admin(client, db_session)
    r = client.post("/api/pages/", json={"title": slug.title(), "slug": slug, "type": "html"})
    assert r.status_code == 201, f"{slug}: {r.status_code} {r.text}"


def test_create_page_allows_normal_slug(client, db_session):
    _admin(client, db_session)
    r = client.post("/api/pages/", json={"title": "About Us", "slug": "about-us", "type": "html"})
    assert r.status_code == 201, r.text


def test_page_named_css_coexists_with_asset_route(client, db_session):
    """A page slug 'css' serves at /css via catch-all; /css/{slug} stays for assets."""
    add_page(db_session, "css", title="CSS", type="html", html="<p>hi</p>",
             labels=["any:read", "sys:head"])
    r = client.get("/css")
    assert r.status_code == 200 and "<p>hi</p>" in r.text
    assert client.get("/css/css").status_code == 404


def test_page_named_media_coexists_with_media_serving(client, db_session):
    """Slug 'media' serves the page at /media; /media/{filename} still serves files."""
    add_page(db_session, "media", title="Media page", type="html", html="<p>MEDIA PAGE</p>",
             labels=["any:read", "sys:head"])
    r = client.get("/media")
    assert r.status_code == 200 and "MEDIA PAGE" in r.text
    # two-segment /media/<filename> stays the media-serving route
    img = client.get("/media/anita.jpg")
    assert img.status_code == 200 and img.headers["content-type"].startswith("image/")
    assert client.get("/media/missing.webp").status_code == 404
    # the management API lives under /api/media, so it is untouched
    assert client.get("/api/media/").status_code in (401, 403)
