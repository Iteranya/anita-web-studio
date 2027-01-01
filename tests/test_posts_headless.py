# tests/test_posts_headless.py
"""Phase B1 — PocketBase-backed posts: reserved collection, markdown renderer, headless API."""

import re

import pytest

from routes import posts_route
from services import pb_schema, posts as posts_service
from services.pocketbase import (
    PocketBaseError,
    PocketBaseNotConfigured,
    PocketBaseUnreachable,
)
from src.permissions import PERMISSIONS
from tests.helpers import add_admin, add_role, add_user, login, login_as

REC_PUBLISHED = {
    "id": "p1", "title": "Hello", "slug": "hello", "excerpt": "Short",
    "body": "# Hi\n\n**bold** <script>alert(1)</script>",
    "cover": "/media/cover.webp", "status": "published",
    "published_at": "2027-01-01 10:00:00.000Z", "author": "artes",
    "tags": ["news", "web"], "created": "2027-01-01 09:00:00.000Z",
    "updated": "2027-01-01 10:00:00.000Z",
}
REC_DRAFT = {
    "id": "p2", "title": "Secret", "slug": "secret", "excerpt": "",
    "body": "draft body", "cover": "", "status": "draft",
    "published_at": "", "author": "artes", "tags": [],
    "created": "2027-01-01 09:00:00.000Z", "updated": "2027-01-01 09:00:00.000Z",
}


class FakeClient:
    def __init__(self):
        self.calls = []
        self.error = None
        self.records = [dict(REC_PUBLISHED), dict(REC_DRAFT)]
        self.collections = []

    def _maybe_raise(self):
        if self.error is not None:
            raise self.error

    async def list_collections(self):
        self.calls.append(("list_collections",))
        self._maybe_raise()
        return [dict(c) for c in self.collections]

    async def create_collection(self, payload):
        self.calls.append(("create_collection", payload))
        self._maybe_raise()
        return {"id": "pbc_posts", **payload}

    async def update_collection(self, ref, payload):
        self.calls.append(("update_collection", ref, payload))
        self._maybe_raise()
        return {"id": ref, **payload}

    async def list_records(self, name, **kw):
        self.calls.append(("list_records", name, kw))
        self._maybe_raise()
        items = list(self.records)
        flt = kw.get("filter") or ""
        if 'status = "published"' in flt:
            items = [i for i in items if i.get("status") == "published"]
        m = re.search(r'slug = "((?:[^"\\]|\\.)*)"', flt)
        if m:
            slug = m.group(1).replace('\\"', '"').replace("\\\\", "\\")
            items = [i for i in items if i.get("slug") == slug]
        return {"items": items[: kw.get("per_page", 20)], "page": kw.get("page", 1),
                "perPage": kw.get("per_page", 20), "totalItems": len(items),
                "totalPages": 1 if items else 0}


@pytest.fixture
def fake_client(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(posts_route, "get_client_for_settings", lambda settings: fake)
    return fake


# ═══ registry & reserved name ═══

def test_post_permissions_registered():
    for p in ("post:read", "post:create", "post:update", "post:delete"):
        assert p in PERMISSIONS


def test_posts_is_a_reserved_collection_name():
    with pytest.raises(pb_schema.SchemaError):
        pb_schema.build_create_payload({"name": "posts", "type": "base", "fields": []}, [])
    assert "posts" in pb_schema.RESERVED_COLLECTION_NAMES


def test_default_editor_role_includes_post_permissions(db_session):
    from services.users import DEFAULT_ROLES
    assert {"post:read", "post:create", "post:update", "post:delete"} <= set(DEFAULT_ROLES["editor"])


# ═══ markdown renderer ═══

def test_render_markdown_formats_and_sanitizes():
    html = posts_service.render_markdown(
        "# Title\n\n**bold** *em* [link](https://example.com) `code`\n\n"
        "<script>alert(1)</script>\n\n"
        "[xss](javascript:alert(1))\n\n"
        "<img src=x onerror=alert(1)>\n\n"
        "<p onclick=\"evil()\">para</p>"
    )
    assert "<h1>Title</h1>" in html
    assert "<strong>bold</strong>" in html
    assert "<em>em</em>" in html
    assert '<a href="https://example.com"' in html
    assert "<code>code</code>" in html
    low = html.lower()
    assert "<script" not in low and "alert(1)" not in low.replace("alert(1)","")  # script gone
    assert "onerror" not in low and "onclick" not in low
    assert "javascript:" not in low


def test_render_markdown_empty():
    assert posts_service.render_markdown("") == ""
    assert posts_service.render_markdown(None) == ""


# ═══ ensure_posts_collection ═══

def test_ensure_posts_collection_creates_with_rules_and_index():
    import asyncio
    fake = FakeClient()
    result = asyncio.run(posts_service.ensure_posts_collection(fake))
    assert result["created"] is True
    payload = [c for c in fake.calls if c[0] == "create_collection"][0][1]
    assert payload["name"] == "posts" and payload["type"] == "base"
    assert payload["listRule"] == 'status = "published"'
    assert payload["viewRule"] == 'status = "published"'
    assert payload["createRule"] is None and payload["updateRule"] is None and payload["deleteRule"] is None
    names = [f["name"] for f in payload["fields"]]
    for n in ("title", "slug", "excerpt", "body", "cover", "status", "published_at", "author", "tags", "created", "updated"):
        assert n in names
    assert any("UNIQUE INDEX" in i and "slug" in i for i in payload["indexes"])


def test_ensure_posts_collection_repairs_additively():
    import asyncio
    fake = FakeClient()
    fake.collections = [{
        "id": "pbc_posts", "name": "posts", "type": "base",
        "fields": [{"name": "title", "type": "text", "id": "t1"}, {"name": "custom_col", "type": "text", "id": "c1"}],
        "indexes": [], "listRule": 'status = "published"',
    }]
    result = asyncio.run(posts_service.ensure_posts_collection(fake))
    assert result["created"] is False
    upd = [c for c in fake.calls if c[0] == "update_collection"][0]
    ref, payload = upd[1], upd[2]
    assert ref == "pbc_posts"
    by_name = {f["name"]: f for f in payload["fields"]}
    assert by_name["title"]["id"] == "t1"           # preserved
    assert "custom_col" in by_name                  # external field kept
    assert "body" in by_name and "created" in by_name
    assert any("UNIQUE INDEX" in i for i in payload["indexes"])
    assert "listRule" not in payload                # rules untouched on repair


def test_ensure_posts_collection_noop_when_complete():
    import asyncio
    fake = FakeClient()
    fake.collections = [{
        "id": "pbc_posts", "name": "posts", "type": "base",
        "fields": [dict(f) for f in posts_service.POSTS_COLLECTION_FIELDS],
        "indexes": list(posts_service.POSTS_COLLECTION_INDEXES),
    }]
    result = asyncio.run(posts_service.ensure_posts_collection(fake))
    assert result["created"] is False and result["added_fields"] == []
    assert len(fake.calls) == 1  # only list_collections


# ═══ headless API ═══

def test_list_posts_returns_only_published_without_body(raw_client, db_session, fake_client):
    r = raw_client.get("/api/posts?page=2&perPage=5")
    assert r.status_code == 200, r.text
    data = r.json()
    assert [i["slug"] for i in data["items"]] == ["hello"]
    assert "body" not in data["items"][0] and "html" not in data["items"][0]
    assert data["items"][0]["tags"] == ["news", "web"]
    _, name, kw = [c for c in fake_client.calls if c[0] == "list_records"][0]
    assert name == "posts"
    assert kw["page"] == 2 and kw["per_page"] == 5
    assert kw["filter"] == 'status = "published"'
    assert kw["sort"] == "-published_at,-created"


def test_get_post_returns_markdown_and_sanitized_html(raw_client, db_session, fake_client):
    r = raw_client.get("/api/posts/hello")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["title"] == "Hello"
    assert data["body"].startswith("# Hi")
    assert "<h1>Hi</h1>" in data["html"]
    assert "<strong>bold</strong>" in data["html"]
    assert "<script" not in data["html"].lower()
    assert data["html"].count("alert(1)") == 0


def test_get_post_hides_drafts_and_missing(raw_client, db_session, fake_client):
    assert raw_client.get("/api/posts/secret").status_code == 404
    assert raw_client.get("/api/posts/nope").status_code == 404


def test_posts_api_maps_pocketbase_errors(raw_client, db_session, fake_client):
    fake_client.error = PocketBaseUnreachable("down")
    assert raw_client.get("/api/posts").status_code == 503
    fake_client.error = PocketBaseError("boom", status=400)
    assert raw_client.get("/api/posts").status_code == 502


def test_posts_api_503_when_unconfigured(raw_client, db_session, monkeypatch):
    def boom(settings):
        raise PocketBaseNotConfigured("missing")
    monkeypatch.setattr(posts_route, "get_client_for_settings", boom)
    assert raw_client.get("/api/posts").status_code == 503
    assert raw_client.get("/api/posts/hello").status_code == 503


# ═══ markdown preview ═══

def test_markdown_preview_requires_auth(client):
    assert client.post("/api/markdown/preview", json={"markdown": "# x"}).status_code == 401


def test_markdown_preview_requires_post_permission(client, db_session):
    add_role(db_session, "viewer", [])
    add_user(db_session, "v1", role="viewer")
    login_as(client, "v1", "viewer")
    r = client.post("/api/markdown/preview", json={"markdown": "# x"})
    assert r.status_code == 403


def test_markdown_preview_renders_for_editor(client, db_session):
    add_role(db_session, "editor", ["post:create", "post:update"])
    add_user(db_session, "ed1", role="editor")
    login_as(client, "ed1", "editor")
    r = client.post("/api/markdown/preview", json={"markdown": "# Hello\n\n<script>x</script>**b**"})
    assert r.status_code == 200, r.text
    html = r.json()["html"]
    assert "<h1>Hello</h1>" in html and "<strong>b</strong>" in html
    assert "<script" not in html.lower()


def test_markdown_preview_validation(client, db_session):
    add_admin(db_session, "admin1")
    login(client, "admin1")
    assert client.post("/api/markdown/preview", content=b"nope",
                       headers={"Content-Type": "application/json"}).status_code == 400
    assert client.post("/api/markdown/preview", json={"markdown": 123}).status_code == 400
    big = "a" * (posts_route.MAX_PREVIEW_CHARS + 1)
    assert client.post("/api/markdown/preview", json={"markdown": big}).status_code == 413
