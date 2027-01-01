# tests/test_posts_studio.py
"""Phase B2 — Studio Posts view + markdown editor + post:* management API."""

from pathlib import Path

import pytest

from routes import posts_route
from services.pocketbase import PocketBaseError, PocketBaseNotFound
from tests.helpers import add_admin, add_role, add_user, login, login_as

REPO = Path(__file__).resolve().parent.parent
ANITA = REPO / "static" / "anita"


class FakePB:
    def __init__(self):
        self.calls = []
        self.error = None
        self.records = {
            "p1": {
                "id": "p1", "title": "Hello", "slug": "hello", "excerpt": "ex",
                "body": "# Hi\n\n**bold**", "cover": "", "status": "published",
                "published_at": "2027-01-01 10:00:00.000Z", "author": "artes",
                "tags": ["news"], "created": "2027-01-01 09:00:00.000Z",
                "updated": "2027-01-01 10:00:00.000Z",
            },
            "p2": {
                "id": "p2", "title": "WIP", "slug": "wip", "excerpt": "",
                "body": "draft body", "cover": "", "status": "draft",
                "published_at": "", "author": "artes", "tags": [],
                "created": "2027-01-02 09:00:00.000Z", "updated": "2027-01-02 09:00:00.000Z",
            },
        }

    def _maybe_raise(self):
        if self.error is not None:
            raise self.error

    async def list_records(self, name, **kw):
        self.calls.append(("list_records", name, kw))
        self._maybe_raise()
        items = list(self.records.values())
        flt = kw.get("filter") or ""
        if 'status = "draft"' in flt:
            items = [i for i in items if i["status"] == "draft"]
        elif 'status = "published"' in flt:
            items = [i for i in items if i["status"] == "published"]
        return {"items": items, "page": kw.get("page", 1), "perPage": kw.get("per_page", 50),
                "totalItems": len(items), "totalPages": 1 if items else 0}

    async def get_record(self, name, rid):
        self.calls.append(("get_record", name, rid))
        self._maybe_raise()
        if rid not in self.records:
            raise PocketBaseNotFound("Missing.", status=404)
        return dict(self.records[rid])

    async def create_record(self, name, data):
        self.calls.append(("create_record", name, dict(data)))
        self._maybe_raise()
        rec = {"id": "new1", **data, "created": "2027-01-03 09:00:00.000Z", "updated": "2027-01-03 09:00:00.000Z"}
        self.records["new1"] = rec
        return dict(rec)

    async def update_record(self, name, rid, data):
        self.calls.append(("update_record", name, rid, dict(data)))
        self._maybe_raise()
        if rid not in self.records:
            raise PocketBaseNotFound("Missing.", status=404)
        self.records[rid].update(data)
        return dict(self.records[rid])

    async def delete_record(self, name, rid):
        self.calls.append(("delete_record", name, rid))
        self._maybe_raise()
        if rid not in self.records:
            raise PocketBaseNotFound("Missing.", status=404)
        self.records.pop(rid, None)
        return {}


@pytest.fixture
def fake_pb(monkeypatch):
    fake = FakePB()
    monkeypatch.setattr(posts_route, "get_client_for_settings", lambda settings: fake)
    return fake


def _admin(client, db):
    add_admin(db, "admin1")
    login(client, "admin1")


def _role(client, db, role, perms, username="u1"):
    add_role(db, role, perms)
    add_user(db, username, role=role)
    login_as(client, username, role)


# ═══ view + static contract ═══

def test_posts_view_renders_for_admin(client, db_session):
    _admin(client, db_session)
    r = client.get("/anita/posts")
    assert r.status_code == 200
    html = r.text
    assert 'data-view="posts"' in html
    for marker in ('id="posts-body"', 'id="post-editor"', 'id="post-body"',
                   'id="post-preview"', 'id="post-publish"', 'data-md="bold"'):
        assert marker in html, marker


def test_posts_view_requires_login(client):
    r = client.get("/anita/posts", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/anita/auth"


def test_posts_view_static_contract():
    shell = (ANITA / "index.html").read_text(encoding="utf-8")
    assert 'data-nav="posts"' in shell and 'href="/anita/posts"' in shell
    js = (ANITA / "js" / "posts.js").read_text(encoding="utf-8")
    assert "import { $, $$, api, esc, toast, confirmDialog, debounce, fmtDate, on } from '../core.js';" in js
    for needle in ("/api/posts/manage", "/api/markdown/preview", "data-md", "debouncedPreview", "post-preview"):
        assert needle in js, needle
    css = (ANITA / "anita.css").read_text(encoding="utf-8")
    assert ".md-split" in css and ".md-preview-body" in css


# ═══ management API permissions ═══

def test_manage_list_requires_post_read(client, db_session, fake_pb):
    add_role(db_session, "viewer", [])
    add_user(db_session, "v1", role="viewer")
    login_as(client, "v1", "viewer")
    assert client.get("/api/posts/manage").status_code == 403


def test_post_read_only_can_list_but_not_create(client, db_session, fake_pb):
    _role(client, db_session, "reader", ["post:read"])
    assert client.get("/api/posts/manage").status_code == 200
    assert client.post("/api/posts/manage", json={"title": "X", "slug": "x"}).status_code == 403
    assert client.patch("/api/posts/manage/p2", json={"title": "Y"}).status_code == 403
    assert client.delete("/api/posts/manage/p2").status_code == 403


def test_post_update_only_cannot_delete(client, db_session, fake_pb):
    _role(client, db_session, "updater", ["post:read", "post:update"])
    assert client.patch("/api/posts/manage/p2", json={"excerpt": "e"}).status_code == 200
    assert client.delete("/api/posts/manage/p2").status_code == 403


# ═══ management API behaviour ═══

def test_manage_list_includes_drafts_and_status_filter(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.get("/api/posts/manage")
    assert r.status_code == 200
    data = r.json()
    ids = {i["id"] for i in data["items"]}
    assert ids == {"p1", "p2"}
    assert all("body" not in i for i in data["items"])  # list is summary-only
    _, name, kw = [c for c in fake_pb.calls if c[0] == "list_records"][-1]
    assert name == "posts" and kw["filter"] is None and kw["sort"] == "-updated"

    r = client.get("/api/posts/manage?status=draft")
    assert [i["id"] for i in r.json()["items"]] == ["p2"]
    _, _, kw = [c for c in fake_pb.calls if c[0] == "list_records"][-1]
    assert kw["filter"] == 'status = "draft"'


def test_create_post_defaults_to_draft_and_returns_html(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/posts/manage", json={
        "title": " My Post ", "slug": "my-post", "body": "# Hi\n\n<script>x</script>**b**",
        "tags": [" a ", "b", "", "a"],
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "draft" and body["published_at"] == ""
    assert body["tags"] == ["a", "b"]
    assert "<h1>Hi</h1>" in body["html"] and "<script" not in body["html"].lower()
    payload = [c for c in fake_pb.calls if c[0] == "create_record"][0][2]
    assert payload["title"] == "My Post"
    assert payload["status"] == "draft"
    assert "published_at" not in payload


def test_create_published_sets_published_at(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/posts/manage", json={"title": "Live", "slug": "live", "status": "published"})
    assert r.status_code == 200, r.text
    assert r.json()["published_at"]
    payload = [c for c in fake_pb.calls if c[0] == "create_record"][0][2]
    assert payload["status"] == "published" and payload["published_at"]


@pytest.mark.parametrize("body,needle", [
    ({"slug": "x"}, "title is required"),
    ({"title": "X"}, "slug is required"),
    ({"title": "X", "slug": "Bad Slug"}, "lowercase"),
    ({"title": "X", "slug": "x", "status": "archived"}, "draft"),
    ({"title": "X", "slug": "x", "tags": "news"}, "tags"),
    ({"title": "X", "slug": "x", "title": 123}, "string"),
])
def test_create_post_validation(client, db_session, fake_pb, body, needle):
    _admin(client, db_session)
    r = client.post("/api/posts/manage", json=body)
    assert r.status_code == 400, r.text
    assert needle in str(r.json()["detail"]).lower()
    assert not [c for c in fake_pb.calls if c[0] == "create_record"]


def test_create_post_invalid_json(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/posts/manage", content=b"nope", headers={"Content-Type": "application/json"})
    assert r.status_code == 400


def test_get_manage_post_returns_full_post_and_404(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.get("/api/posts/manage/p2")
    assert r.status_code == 200
    data = r.json()
    assert data["body"] == "draft body" and data["html"] == "<p>draft body</p>"
    assert client.get("/api/posts/manage/missing").status_code == 404


def test_patch_post_whitelists_fields_and_autosets_published_at(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.patch("/api/posts/manage/p2", json={
        "title": "WIP 2", "status": "published", "id": "hacked", "created": "x", "junk": 1,
    })
    assert r.status_code == 200, r.text
    payload = [c for c in fake_pb.calls if c[0] == "update_record"][0][3]
    assert set(payload) == {"title", "status", "published_at"}
    assert payload["status"] == "published" and payload["published_at"]
    assert r.json()["html"] == "<p>draft body</p>"


def test_patch_post_empty_and_invalid(client, db_session, fake_pb):
    _admin(client, db_session)
    assert client.patch("/api/posts/manage/p2", json={}).status_code == 400
    assert client.patch("/api/posts/manage/p2", json={"title": "  "}).status_code == 400
    assert client.patch("/api/posts/manage/p2", json={"status": "nope"}).status_code == 400
    assert client.patch("/api/posts/manage/missing", json={"title": "X"}).status_code == 404


def test_delete_post_204_and_missing_404(client, db_session, fake_pb):
    _admin(client, db_session)
    assert client.delete("/api/posts/manage/p2").status_code == 204
    assert ("delete_record", "posts", "p2") in fake_pb.calls
    assert client.delete("/api/posts/manage/missing").status_code == 404


def test_manage_api_maps_pb_errors(client, db_session, fake_pb):
    _admin(client, db_session)
    fake_pb.error = PocketBaseError("Broken", status=500)
    assert client.get("/api/posts/manage").status_code == 502
