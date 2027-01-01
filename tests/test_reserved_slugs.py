# tests/test_reserved_slugs.py
"""Reserved slug guard: page slugs must never shadow an app/router path segment."""

import pytest

from services.pages import RESERVED_SLUGS
from tests.helpers import add_admin, add_page, login

EXPECTED = {
    "api", "static", "blog", "anita", "media", "file",
    "page", "pb", "pb-public", "users", "agent", "css", "js",
}

# Explicitly NOT reserved: legacy words / 2-segment-only prefixes.
NOT_RESERVED = ("admin", "login", "auth", "editor", "config", "quiz")


def _admin(client, db):
    add_admin(db, "admin1")
    login(client, "admin1")


def test_reserved_slug_set_covers_all_system_prefixes():
    assert set(RESERVED_SLUGS) == EXPECTED


@pytest.mark.parametrize("slug", sorted(EXPECTED))
def test_create_page_rejects_reserved_slug(client, db_session, slug):
    _admin(client, db_session)
    r = client.post("/page/", json={"title": slug.title(), "slug": slug, "type": "html"})
    assert r.status_code == 400, f"{slug}: {r.status_code} {r.text}"
    assert "reserved" in r.json()["detail"].lower()


def test_create_page_allows_normal_slug(client, db_session):
    _admin(client, db_session)
    r = client.post("/page/", json={"title": "About Us", "slug": "about-us", "type": "html"})
    assert r.status_code == 201, r.text


@pytest.mark.parametrize("slug", NOT_RESERVED)
def test_non_reserved_slugs_are_allowed(client, db_session, slug):
    _admin(client, db_session)
    r = client.post("/page/", json={"title": slug.title(), "slug": slug, "type": "html"})
    assert r.status_code == 201, f"{slug}: {r.status_code} {r.text}"


def test_existing_reserved_page_does_not_break_serving(client, db_session):
    """A page already created with a reserved slug simply sits behind the normal
    label gate at /{slug}; the router's own path wins for everything else."""
    add_page(db_session, "css", title="CSS", type="html", html="<p>hi</p>",
             labels=["any:read", "sys:head"])
    # the HTML page is reachable at /css via catch-all (no asset route for one segment)
    r = client.get("/css")
    assert r.status_code == 200 and "<p>hi</p>" in r.text
    # asset route stays separate: /css/{slug} where slug="css" is type html -> 404
    assert client.get("/css/css").status_code == 404
