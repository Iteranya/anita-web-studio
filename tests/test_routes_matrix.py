# tests/test_routes_matrix.py
"""
HTTP-level permission matrix — the locked-in security contract.

actors: anon, viewer, author (viewer who owns a page), editor, admin
pages:  public (any:read), private (no labels), role-labeled (editor:read),
        sys-home (sys:home + any:read), owned (author1, no labels)
"""

import pytest

from tests.helpers import add_page, add_role, add_user, login_as

EDITOR_PERMS = [
    "page:create", "page:read", "page:update", "page:delete",
    "html:create", "html:read", "html:update", "html:delete",
]

ACTORS = ["anon", "viewer", "author", "editor", "admin"]
PAGE_SLUGS = ["public", "private", "role-labeled", "sys-home", "owned"]


def _setup(db):
    add_role(db, "viewer", [])
    add_role(db, "editor", EDITOR_PERMS)
    add_role(db, "admin", ["*"])
    add_user(db, "viewer1", role="viewer")
    add_user(db, "author1", role="viewer")
    add_user(db, "editor1", role="editor")
    add_user(db, "admin1", role="admin")

    add_page(db, "public", labels=["any:read"])
    add_page(db, "private")
    add_page(db, "role-labeled", labels=["editor:read"])
    add_page(db, "sys-home", labels=["sys:home", "any:read"])
    add_page(db, "owned", author="author1")


def _login(client, actor):
    if actor == "viewer":
        login_as(client, "viewer1", "viewer")
    elif actor == "author":
        login_as(client, "author1", "viewer")
    elif actor == "editor":
        login_as(client, "editor1", "editor")
    elif actor == "admin":
        login_as(client, "admin1", "admin")


# ------------------------------------------------------------------
# GET /page/{slug}
# ------------------------------------------------------------------

GET_EXPECTED = {
    "public":       {"anon": 200, "viewer": 200, "author": 200, "editor": 200, "admin": 200},
    "private":      {"anon": 401, "viewer": 404, "author": 404, "editor": 200, "admin": 200},
    "role-labeled": {"anon": 401, "viewer": 404, "author": 404, "editor": 200, "admin": 200},
    "sys-home":     {"anon": 200, "viewer": 200, "author": 200, "editor": 200, "admin": 200},
    "owned":        {"anon": 401, "viewer": 404, "author": 200, "editor": 200, "admin": 200},
}


@pytest.mark.parametrize("actor", ACTORS)
@pytest.mark.parametrize("slug", PAGE_SLUGS)
def test_get_page_matrix(client, db_session, actor, slug):
    _setup(db_session)
    _login(client, actor)
    assert client.get(f"/api/pages/{slug}").status_code == GET_EXPECTED[slug][actor]


# ------------------------------------------------------------------
# GET /page/list
# ------------------------------------------------------------------

LIST_EXPECTED = {
    "anon":    {"public", "sys-home"},
    "viewer":  {"public", "sys-home"},
    "author":  {"public", "sys-home", "owned"},
    "editor":  {"public", "private", "role-labeled", "sys-home", "owned"},
    "admin":   {"public", "private", "role-labeled", "sys-home", "owned"},
}


@pytest.mark.parametrize("actor", ACTORS)
def test_list_pages_matrix(client, db_session, actor):
    _setup(db_session)
    _login(client, actor)
    slugs = {p["slug"] for p in client.get("/api/pages/list").json()}
    assert slugs == LIST_EXPECTED[actor]


# ------------------------------------------------------------------
# GET /anita/preview/{slug}
# ------------------------------------------------------------------

PREVIEW_EXPECTED = {
    "public":       {"viewer": 200, "author": 200, "editor": 200, "admin": 200},
    "private":      {"viewer": 404, "author": 404, "editor": 200, "admin": 200},
    "role-labeled": {"viewer": 404, "author": 404, "editor": 200, "admin": 200},
    "sys-home":     {"viewer": 200, "author": 200, "editor": 200, "admin": 200},
    "owned":        {"viewer": 404, "author": 200, "editor": 200, "admin": 200},
}


@pytest.mark.parametrize("actor", ACTORS)
@pytest.mark.parametrize("slug", PAGE_SLUGS)
def test_preview_matrix(client, db_session, actor, slug):
    _setup(db_session)
    _login(client, actor)
    r = client.get(f"/anita/preview/{slug}", follow_redirects=False)
    if actor == "anon":
        assert r.status_code == 302
    else:
        assert r.status_code == PREVIEW_EXPECTED[slug][actor]


# ------------------------------------------------------------------
# PUT /page/{slug}
# ------------------------------------------------------------------

PUT_EXPECTED = {
    "anon":   401,
    "viewer": 403,
    "author": 403,   # owns one page but has no html:update capability
    "editor": 200,
    "admin":  200,
}


@pytest.mark.parametrize("actor", ACTORS)
@pytest.mark.parametrize("slug", PAGE_SLUGS)
def test_update_page_matrix(client, db_session, actor, slug):
    _setup(db_session)
    _login(client, actor)
    r = client.put(f"/api/pages/{slug}", json={"title": "Updated"})
    assert r.status_code == PUT_EXPECTED[actor], (slug, r.status_code, r.text)


# ------------------------------------------------------------------
# DELETE /page/{slug}
# ------------------------------------------------------------------

DELETE_EXPECTED = {
    "public": {
        "anon": 401, "viewer": 403, "author": 403, "editor": 204, "admin": 204,
    },
    "private": {
        "anon": 401, "viewer": 403, "author": 403, "editor": 204, "admin": 204,
    },
    "role-labeled": {
        "anon": 401, "viewer": 403, "author": 403, "editor": 204, "admin": 204,
    },
    "sys-home": {
        "anon": 401, "viewer": 403, "author": 403, "editor": 403, "admin": 204,
    },
    "owned": {
        "anon": 401, "viewer": 403, "author": 403, "editor": 204, "admin": 204,
    },
}


@pytest.mark.parametrize("actor", ACTORS)
@pytest.mark.parametrize("slug", PAGE_SLUGS)
def test_delete_page_matrix(client, db_session, actor, slug):
    _setup(db_session)
    _login(client, actor)
    r = client.delete(f"/api/pages/{slug}")
    assert r.status_code == DELETE_EXPECTED[slug][actor], (slug, r.status_code, r.text)
