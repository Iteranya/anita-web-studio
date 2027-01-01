# tests/test_collections_41.py
"""Phase 4.1a — Collections 2.0: schema service, collection routes, builder metadata."""

import copy

import pytest

from routes import collections_route
from services import pb_schema
from services.pocketbase import PocketBaseError, PocketBaseNotFound
from src.permissions import PERMISSIONS
from tests.helpers import add_admin, add_role, add_user, login, login_as

CATEGORIES = {"id": "pbc_cat", "name": "categories", "type": "base", "fields": []}
NOTES = {
    "id": "pbc_notes",
    "name": "notes",
    "type": "base",
    "fields": [
        {"name": "id", "type": "text", "system": True, "id": "text1"},
        {"name": "title", "type": "text", "id": "t2", "required": False},
        {"name": "external", "type": "number", "id": "n3"},
        {"name": "created", "type": "autodate", "id": "a4", "onCreate": True, "onUpdate": False},
        {"name": "updated", "type": "autodate", "id": "a5", "onCreate": True, "onUpdate": True},
    ],
    "listRule": None,
    "viewRule": None,
    "createRule": None,
    "updateRule": None,
    "deleteRule": None,
    "indexes": ["CREATE INDEX idx_a ON notes (title)"],
}
VIEW = {
    "id": "pbc_view",
    "name": "v_menu",
    "type": "view",
    "viewQuery": "SELECT id, title FROM notes",
    "fields": [
        {"name": "id", "type": "text", "id": "f1"},
        {"name": "title", "type": "text", "id": "f2"},
    ],
    "listRule": "",
    "viewRule": "",
}


class FakePB:
    def __init__(self, live=None):
        self.live = copy.deepcopy(live or [])
        self.calls = []
        self.error = None

    def _raise(self):
        if self.error is not None:
            raise self.error

    async def list_collections(self):
        self.calls.append(("list",))
        self._raise()
        return copy.deepcopy(self.live)

    async def get_collection(self, ref):
        self.calls.append(("get", ref))
        self._raise()
        for c in self.live:
            if c["name"] == ref or c["id"] == ref:
                return copy.deepcopy(c)
        raise PocketBaseNotFound("missing", 404)

    async def create_collection(self, payload):
        self.calls.append(("create", copy.deepcopy(payload)))
        self._raise()
        c = copy.deepcopy(payload)
        c["id"] = "pbc_new"
        c.setdefault("fields", [])
        self.live.append(c)
        return c

    async def update_collection(self, ref, payload):
        self.calls.append(("update", ref, copy.deepcopy(payload)))
        self._raise()
        for c in self.live:
            if c["name"] == ref or c["id"] == ref:
                c.update(copy.deepcopy(payload))
                return copy.deepcopy(c)
        raise PocketBaseNotFound("missing", 404)

    async def delete_collection(self, ref):
        self.calls.append(("delete", ref))
        self._raise()
        self.live = [c for c in self.live if c["name"] != ref and c["id"] != ref]


@pytest.fixture
def fake_pb(monkeypatch):
    fake = FakePB([CATEGORIES, NOTES, VIEW])
    monkeypatch.setattr(collections_route, "get_client_for_settings", lambda settings: fake)
    return fake


def _admin(client, db):
    add_admin(db, "admin1")
    login(client, "admin1")


def _pb_access_only(client, db):
    add_role(db, "dba", ["pb:access"])
    add_user(db, "dba1", role="dba")
    login_as(client, "dba1", "dba")


# ═══ registry & meta ═══

def test_pb_schema_permission_registered():
    assert "pb:schema" in PERMISSIONS


def test_meta_endpoint_shape(client, db_session):
    _admin(client, db_session)
    r = client.get("/api/pb/meta")
    assert r.status_code == 200, r.text
    m = r.json()
    assert set(m["rulePresets"]) == {"admin", "public", "public_create", "owner", "custom"}
    assert m["rulePresets"]["owner"]["usesOwnerField"] is True
    assert m["rulePresets"]["custom"]["custom"] is True
    assert [s["slot"] for s in m["ruleSlots"]] == ["list", "view", "create", "update", "delete"]
    slots = {s["slot"]: s["field"] for s in m["ruleSlots"]}
    assert slots["list"] == "listRule" and slots["delete"] == "deleteRule"
    for t in ("text", "number", "bool", "email", "url", "date", "select", "file", "relation", "json", "autodate"):
        assert t in m["fieldTypes"], t
    assert set(m["standardFields"]) == {"created", "updated"}
    assert m["pbVersion"] == "0.40.6"


def test_meta_requires_pb_access(client, db_session):
    add_role(db_session, "viewer", [])
    add_user(db_session, "v1", role="viewer")
    login_as(client, "v1", "viewer")
    assert client.get("/api/pb/meta").status_code == 403


# ═══ create ═══

def test_create_requires_pb_schema_permission(client, db_session, fake_pb):
    _pb_access_only(client, db_session)
    r = client.post("/api/pb/collections", json={"name": "x", "type": "base", "fields": []})
    assert r.status_code == 403
    assert not [c for c in fake_pb.calls if c[0] == "create"]


def test_create_base_collection_builds_pb40_payload(client, db_session, fake_pb):
    _admin(client, db_session)
    body = {
        "name": "cafe_menu",
        "type": "base",
        "fields": [
            {"name": "title", "type": "text", "required": True},
            {"name": "price", "type": "number", "onlyInt": True},
            {"name": "status", "type": "select", "values": ["on", "off"]},
            {"name": "cat", "type": "relation", "collection": "categories"},
        ],
        "rules": {"list": "public", "view": "public", "create": "public_create", "update": "admin", "delete": "admin"},
        "ownerField": "owner",
        "indexes": ["CREATE INDEX idx_x ON cafe_menu (title)"],
    }
    r = client.post("/api/pb/collections", json=body)
    assert r.status_code == 200, r.text

    payload = [c for c in fake_pb.calls if c[0] == "create"][0][1]
    names = [f["name"] for f in payload["fields"]]
    assert names == ["title", "price", "status", "cat", "created", "updated"]
    by_name = {f["name"]: f for f in payload["fields"]}
    assert by_name["title"]["required"] is True
    assert by_name["price"]["onlyInt"] is True
    assert by_name["status"]["values"] == ["on", "off"]
    assert by_name["cat"]["collectionId"] == "pbc_cat"
    assert by_name["created"] == {"name": "created", "type": "autodate", "onCreate": True, "onUpdate": False}
    assert by_name["updated"] == {"name": "updated", "type": "autodate", "onCreate": True, "onUpdate": True}
    assert payload["listRule"] == ""
    assert payload["viewRule"] == ""
    assert payload["createRule"] == ""
    assert payload["updateRule"] is None
    assert payload["deleteRule"] is None
    assert payload["indexes"] == ["CREATE INDEX idx_x ON cafe_menu (title)"]


def test_owner_rule_requires_owner_field(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/pb/collections", json={
        "name": "notes2", "type": "base",
        "fields": [{"name": "title", "type": "text"}],
        "rules": {"update": "owner"},
    })
    assert r.status_code == 400
    assert "owner" in r.json()["detail"].lower()
    assert not [c for c in fake_pb.calls if c[0] == "create"]


def test_owner_rule_with_owner_field_translates(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/pb/collections", json={
        "name": "notes2", "type": "base",
        "fields": [{"name": "title", "type": "text"}, {"name": "owner", "type": "text"}],
        "rules": {"update": "owner", "delete": "owner"},
    })
    assert r.status_code == 200, r.text
    payload = [c for c in fake_pb.calls if c[0] == "create"][0][1]
    assert payload["updateRule"] == '@request.auth.id != "" && owner = @request.auth.id'
    assert payload["deleteRule"] == '@request.auth.id != "" && owner = @request.auth.id'


def test_custom_owner_field_name(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/pb/collections", json={
        "name": "notes2", "type": "base",
        "fields": [{"name": "author", "type": "text"}],
        "rules": {"update": "owner"},
        "ownerField": "author",
    })
    assert r.status_code == 200, r.text
    payload = [c for c in fake_pb.calls if c[0] == "create"][0][1]
    assert payload["updateRule"] == '@request.auth.id != "" && author = @request.auth.id'


@pytest.mark.parametrize("body,needle", [
    ({"name": "_sys", "type": "base", "fields": []}, "underscore"),
    ({"name": "bad name", "type": "base", "fields": []}, "letters, digits"),
    ({"name": "media", "type": "base", "fields": []}, "reserved"),
    ({"name": "x", "type": "weird", "fields": []}, "collection type"),
    ({"name": "x", "type": "base", "fields": [], "rules": {"list": "nope"}}, "rule preset"),
    ({"name": "x", "type": "base", "fields": [{"name": "f", "type": "wizardry"}]}, "unsupported type"),
    ({"name": "x", "type": "base", "fields": [{"name": "r", "type": "relation"}]}, "target collection"),
    ({"name": "x", "type": "base", "fields": [{"name": "s", "type": "select"}]}, "values"),
    ({"name": "x", "type": "base", "fields": [{"name": "a", "type": "text"}, {"name": "a", "type": "text"}]}, "Duplicate"),
    ({"name": "v", "type": "view"}, "viewQuery"),
    ({"name": "x", "type": "base", "fields": [], "rules": {"bogus": "public"}}, "rule slot"),
])
def test_create_validation_errors(client, db_session, fake_pb, body, needle):
    _admin(client, db_session)
    r = client.post("/api/pb/collections", json=body)
    assert r.status_code == 400, r.text
    assert needle.lower() in str(r.json()["detail"]).lower()
    assert not [c for c in fake_pb.calls if c[0] == "create"]


def test_create_view_collection_has_no_fields_and_no_timestamps(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/pb/collections", json={
        "name": "v_menu2", "type": "view",
        "viewQuery": "SELECT id, title FROM notes",
        "rules": {"list": "public", "view": "public"},
    })
    assert r.status_code == 200, r.text
    payload = [c for c in fake_pb.calls if c[0] == "create"][0][1]
    assert payload["type"] == "view"
    assert payload["viewQuery"] == "SELECT id, title FROM notes"
    assert "fields" not in payload
    assert payload["listRule"] == ""


def test_create_auth_collection_gets_standard_fields_only(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/pb/collections", json={"name": "members", "type": "auth", "fields": []})
    assert r.status_code == 200, r.text
    payload = [c for c in fake_pb.calls if c[0] == "create"][0][1]
    assert [f["name"] for f in payload["fields"]] == ["created", "updated"]


def test_pb_validation_error_is_passed_through(client, db_session, fake_pb):
    _admin(client, db_session)
    fake_pb.error = PocketBaseError(
        "Failed to create collection.", status=400,
        data={"updateRule": {"code": "validation_invalid_rule", "message": "bad rule"}},
    )
    r = client.post("/api/pb/collections", json={"name": "x", "type": "base", "fields": []})
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert detail["message"] == "Failed to create collection."
    assert detail["fields"]["updateRule"]["message"] == "bad rule"


# ═══ patch (additive merge) ═══

def test_patch_merges_fields_additively_and_preserves_ids(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.patch("/api/pb/collections/notes", json={
        "fields": [
            {"name": "title", "type": "text", "required": True},
            {"name": "price", "type": "number"},
        ],
        "rules": {"list": "public"},
        "indexes": ["CREATE INDEX idx_a ON notes (title)", "CREATE INDEX idx_b ON notes (price)"],
    })
    assert r.status_code == 200, r.text
    ref, payload = [c for c in fake_pb.calls if c[0] == "update"][0][1], fake_pb.calls[-1][2]
    names = [f["name"] for f in payload["fields"]]
    assert names == ["id", "title", "external", "created", "updated", "price"]
    by_name = {f["name"]: f for f in payload["fields"]}
    assert by_name["title"]["id"] == "t2" and by_name["title"]["required"] is True
    assert by_name["external"] == {"name": "external", "type": "number", "id": "n3"}
    assert by_name["created"]["id"] == "a4"
    assert payload["listRule"] == ""
    assert "viewRule" not in payload
    assert payload["indexes"] == ["CREATE INDEX idx_a ON notes (title)", "CREATE INDEX idx_b ON notes (price)"]


def test_patch_removes_only_explicit_remove_fields_and_protects_system(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.patch("/api/pb/collections/notes", json={"fields": [], "removeFields": ["external"]})
    assert r.status_code == 200, r.text
    payload = fake_pb.calls[-1][2]
    names = [f["name"] for f in payload["fields"]]
    assert "external" not in names
    assert all(n in names for n in ("id", "title", "created", "updated"))

    r = client.patch("/api/pb/collections/notes", json={"removeFields": ["created"]})
    assert r.status_code == 400
    assert "system" in str(r.json()["detail"]).lower()


def test_patch_refuses_field_type_change(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.patch("/api/pb/collections/notes", json={"fields": [{"name": "title", "type": "number"}]})
    assert r.status_code == 400
    assert "type" in str(r.json()["detail"]).lower()


def test_patch_view_sends_fields_with_viewquery(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.patch("/api/pb/collections/v_menu", json={"viewQuery": "SELECT id, title, price FROM notes"})
    assert r.status_code == 200, r.text
    payload = fake_pb.calls[-1][2]
    assert payload["viewQuery"] == "SELECT id, title, price FROM notes"
    assert [f["name"] for f in payload["fields"]] == ["id", "title"]


def test_patch_unknown_and_system_collection_404(client, db_session, fake_pb):
    _admin(client, db_session)
    assert client.patch("/api/pb/collections/nope", json={"rules": {"list": "public"}}).status_code == 404
    assert client.patch("/api/pb/collections/_superusers", json={"rules": {"list": "public"}}).status_code == 404


def test_patch_owner_rule_validated_against_merged_fields(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.patch("/api/pb/collections/notes", json={"rules": {"update": "owner"}})
    assert r.status_code == 400
    assert "owner" in str(r.json()["detail"]).lower()


# ═══ get / delete ═══

def test_get_detail_and_guards(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.get("/api/pb/collections/notes")
    assert r.status_code == 200
    assert r.json()["name"] == "notes"
    assert client.get("/api/pb/collections/_superusers").status_code == 404


def test_delete_collection_204(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.delete("/api/pb/collections/notes")
    assert r.status_code == 204
    assert ("delete", "notes") in fake_pb.calls


def test_delete_media_needs_force_and_system_blocked(client, db_session, fake_pb):
    fake_pb.live.append({"id": "pbc_media", "name": "media", "type": "base", "fields": []})
    _admin(client, db_session)
    assert client.delete("/api/pb/collections/media").status_code == 400
    assert client.delete("/api/pb/collections/media?force=1").status_code == 204
    assert client.delete("/api/pb/collections/_superusers").status_code == 400


def test_delete_reference_error_surfaces(client, db_session, fake_pb):
    _admin(client, db_session)
    fake_pb.error = PocketBaseError("Failed to delete collection.", status=400, data={})
    r = client.delete("/api/pb/collections/notes")
    assert r.status_code == 400
    assert r.json()["detail"]["message"] == "Failed to delete collection."


# ═══ pure service helpers ═══

def test_rule_vocabulary_translation_and_inference():
    assert pb_schema.translate_rule("admin") is None
    assert pb_schema.translate_rule("public") == ""
    assert pb_schema.translate_rule("public_create") == ""
    assert pb_schema.translate_rule("owner") == '@request.auth.id != "" && owner = @request.auth.id'
    assert pb_schema.translate_rule("owner", "author") == '@request.auth.id != "" && author = @request.auth.id'
    assert pb_schema.translate_rule({"custom": "x = 1"}) == "x = 1"
    with pytest.raises(pb_schema.SchemaError):
        pb_schema.translate_rule("unknown")
    assert pb_schema.infer_rule_preset(None, "list")["preset"] == "admin"
    assert pb_schema.infer_rule_preset("", "create")["preset"] == "public_create"
    assert pb_schema.infer_rule_preset("", "list")["preset"] == "public"
    assert pb_schema.infer_rule_preset('@request.auth.id != "" && owner = @request.auth.id', "update")["preset"] == "owner"
    got = pb_schema.infer_rule_preset("x = 1", "list")
    assert got == {"preset": "custom", "custom": "x = 1"}


def test_ensure_standard_fields_skips_views_and_duplicates():
    assert pb_schema.ensure_standard_fields([], "view") == []
    base = pb_schema.ensure_standard_fields([{"name": "title", "type": "text"}], "base")
    assert [f["name"] for f in base] == ["title", "created", "updated"]
    again = pb_schema.ensure_standard_fields(base, "base")
    assert [f["name"] for f in again] == ["title", "created", "updated"]


def test_meta_is_generated_from_source_of_truth():
    meta = pb_schema.schema_meta()
    # adding to RULE_PRESETS automatically shows up in meta
    pb_schema.RULE_PRESETS["__probe"] = {"label": "Probe", "description": "", "expression": "x"}
    try:
        assert "__probe" in pb_schema.schema_meta()["rulePresets"]
    finally:
        del pb_schema.RULE_PRESETS["__probe"]
    assert "__probe" not in meta["rulePresets"]
