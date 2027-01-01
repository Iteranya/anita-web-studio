# tests/test_records_browser.py
"""Phase 4.1c — Records browser: studio view contract + record CRUD through the data API."""

from pathlib import Path

import pytest

from routes import pb_route
from services.pocketbase import PocketBaseError
from tests.helpers import add_admin, add_role, add_user, login, login_as

REPO = Path(__file__).resolve().parent.parent
ANITA = REPO / "static" / "anita"

RECORDS_COLLECTION = {
    "id": "pbc_menu",
    "name": "menu_items",
    "type": "base",
    "fields": [
        {"name": "id", "type": "text", "system": True},
        {"name": "title", "type": "text", "required": True},
        {"name": "price", "type": "number"},
        {"name": "available", "type": "bool"},
        {"name": "tag", "type": "select", "values": ["drink", "food"], "maxSelect": 1},
        {"name": "created", "type": "autodate"},
        {"name": "updated", "type": "autodate"},
    ],
}
VIEW_COLLECTION = {
    "id": "pbc_view",
    "name": "v_menu",
    "type": "view",
    "viewQuery": "SELECT id, title FROM menu_items",
    "fields": [{"name": "id", "type": "text"}, {"name": "title", "type": "text"}],
}


class FakePB:
    def __init__(self):
        self.calls = []
        self.error = None
        self.items = [
            {"id": "r1", "title": "Espresso", "price": 20000, "available": True, "tag": "drink"},
        ]

    def _maybe_raise(self):
        if self.error is not None:
            raise self.error

    async def list_collections(self):
        self.calls.append(("list_collections",))
        self._maybe_raise()
        return [
            {"id": "pbc_users", "name": "_superusers", "type": "base", "fields": []},
            RECORDS_COLLECTION,
            VIEW_COLLECTION,
        ]

    async def list_records(self, name, **kw):
        self.calls.append(("list_records", name, kw))
        self._maybe_raise()
        return {"items": list(self.items), "page": kw.get("page", 1), "perPage": kw.get("per_page", 30),
                "totalItems": len(self.items), "totalPages": 1}

    async def conflict_delete(self, *a, **k):  # pragma: no cover
        raise AssertionError

    async def create_record(self, name, data):
        self.calls.append(("create_record", name, data))
        self._maybe_raise()
        return {"id": "new1", **data}

    async def update_record(self, name, rid, data):
        self.calls.append(("update_record", name, rid, data))
        self._maybe_raise()
        return {"id": rid, **data}

    async def delete_record(self, name, rid):
        self.calls.append(("delete_record", name, rid))
        self._maybe_raise()
        return {}


@pytest.fixture
def fake_pb(monkeypatch):
    fake = FakePB()
    monkeypatch.setattr(pb_route, "get_client_for_settings", lambda settings: fake)
    return fake


def _admin(client, db):
    add_admin(db, "admin1")
    login(client, "admin1")


# ═══ route shell + static contract ═══

def test_records_view_renders_for_admin(client, db_session):
    _admin(client, db_session)
    r = client.get("/anita/records")
    assert r.status_code == 200
    html = r.text
    assert 'data-view="records"' in html
    assert 'id="rec-collection"' in html
    assert 'id="rec-table"' in html
    assert 'id="rec-modal"' in html
    assert 'id="rec-new"' in html


def test_records_view_requires_login(client):
    r = client.get("/anita/records", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/anita/auth"


def test_records_view_is_in_nav_and_collections_links_to_it():
    shell = (ANITA / "index.html").read_text(encoding="utf-8")
    assert 'href="/anita/records"' in shell and 'data-nav="records"' in shell
    assert shell.count('data-nav="records"') == 1
    js = (ANITA / "js" / "collections.js").read_text(encoding="utf-8")
    assert '/anita/records?c=' in js
    rec_js = (ANITA / "js" / "records.js").read_text(encoding="utf-8")
    assert "import { $, $$, api, esc, toast, modal, confirmDialog, fmtDate, on } from '../core.js';" in rec_js
    assert "/api/pb/collections" in rec_js
    assert "data-sort" in rec_js and "rec-filter" in rec_js


# ═══ data API round-trip used by the view ═══

def test_list_collections_hides_system_collections(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.get("/api/pb/collections")
    assert r.status_code == 200
    names = [c["name"] for c in r.json()["items"]]
    assert names == ["menu_items", "v_menu"]
    assert all(not n.startswith("_") for n in names)


def test_list_records_passes_paging_sort_filter(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.get("/api/pb/collections/menu_items/records?page=2&perPage=10&sort=-price&filter=price%3E1000")
    assert r.status_code == 200
    assert r.json()["items"][0]["title"] == "Espresso"
    _, name, kw = [c for c in fake_pb.calls if c[0] == "list_records"][0]
    assert name == "menu_items"
    assert kw["page"] == 2 and kw["per_page"] == 10
    assert kw["sort"] == "-price"
    assert kw["filter"] == "price>1000"


def test_create_record_normalises_json_body(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/pb/collections/menu_items/records",
                    json={"title": "Latte", "price": 25000, "available": True, "tag": "drink"})
    assert r.status_code == 200, r.text
    assert r.json()["id"] == "new1"
    assert ("create_record", "menu_items", {"title": "Latte", "price": 25000, "available": True, "tag": "drink"}) in fake_pb.calls


def test_patch_and_delete_record(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.patch("/api/pb/collections/menu_items/records/r1", json={"price": 22000})
    assert r.status_code == 200
    assert ("update_record", "menu_items", "r1", {"price": 22000}) in fake_pb.calls
    assert client.delete("/api/pb/collections/menu_items/records/r1").status_code == 200
    assert ("delete_record", "menu_items", "r1") in fake_pb.calls


def test_record_validation_errors_pass_through_field_data(client, db_session, fake_pb):
    _admin(client, db_session)
    fake_pb.error = PocketBaseError(
        "Failed to create record.",
        status=400,
        data={"title": {"code": "validation_required", "message": "Cannot be blank."}},
    )
    r = client.post("/api/pb/collections/menu_items/records", json={})
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert detail["message"] == "Failed to create record."
    assert detail["fields"]["title"]["message"] == "Cannot be blank."


def test_system_collection_records_still_blocked(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.get("/api/pb/collections/_superusers/records")
    assert r.status_code == 404


def test_records_api_requires_pb_access(client, db_session, fake_pb):
    add_role(db_session, "viewer", [])
    add_user(db_session, "v1", role="viewer")
    login_as(client, "v1", "viewer")
    assert client.get("/api/pb/collections/menu_items/records").status_code == 403
