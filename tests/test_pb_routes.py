# tests/test_pb_routes.py

import pytest
from fastapi import Response

from data import models
from routes import pb_route
from services.pocketbase import PocketBaseError, PocketBaseNotFound, PocketBaseUnreachable
from tests.helpers import add_admin, add_role, add_setting, add_user, login


def _stored(db, key):
    row = db.query(models.Setting).filter(models.Setting.key == key).first()
    return row.value if row else None


class FakePB:
    def __init__(self):
        self.calls = []
        self.error = None
        self.collections = [{"name": "posts"}, {"name": "_superusers"}]

    def _maybe_raise(self):
        if self.error is not None:
            raise self.error

    async def health(self):
        self.calls.append(("health",))
        self._maybe_raise()
        return {"code": 200, "message": "API is healthy."}

    async def check_auth(self):
        self.calls.append(("check_auth",))
        self._maybe_raise()
        return True

    async def list_collections(self):
        self.calls.append(("list_collections",))
        self._maybe_raise()
        return [dict(c) for c in self.collections]

    async def list_records(self, name, **kw):
        self.calls.append(("list_records", name, kw))
        self._maybe_raise()
        return {"items": [], "page": kw.get("page", 1), "perPage": kw.get("per_page", 30), "totalItems": 0, "totalPages": 0}

    async def get_record(self, name, rid):
        self.calls.append(("get_record", name, rid))
        self._maybe_raise()
        return {"id": rid}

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


# ═══ permissions ═══

def test_data_and_status_endpoints_require_pb_access(client, db_session, fake_pb):
    add_role(db_session, "viewer", [])
    add_user(db_session, "v1", role="viewer")
    login(client, "v1")

    assert client.get("/api/pb/collections/posts/records").status_code == 403
    assert client.get("/api/pb/status").status_code == 403
    assert client.post("/api/pb/test").status_code == 403
    assert fake_pb.calls == []


def test_reveal_and_runtime_controls_require_wildcard(client, db_session, fake_pb):
    add_role(db_session, "editor", ["pb:access", "config:read"])
    add_user(db_session, "ed1", role="editor")
    login(client, "ed1")

    # editor can read data...
    assert client.get("/api/pb/collections/posts/records").status_code == 200
    # ...but cannot reveal credentials or control the runtime
    assert client.post("/api/pb/reveal-credentials").status_code == 403
    assert client.post("/api/pb/download").status_code == 403
    assert client.post("/api/pb/restart").status_code == 403
    assert client.post("/api/pb/reset-credentials").status_code == 403


# ═══ collection guards ═══

def test_system_collections_are_blocked(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.get("/api/pb/collections/_superusers/records")
    assert r.status_code == 404
    assert fake_pb.calls == []


def test_invalid_collection_name_blocked(client, db_session, fake_pb):
    _admin(client, db_session)
    assert client.get("/api/pb/collections/bad-name/records").status_code == 404
    assert client.get("/api/pb/collections/posts!.records").status_code == 404
    assert fake_pb.calls == []


def test_collection_allowlist_enforced(client, db_session, fake_pb):
    _admin(client, db_session)
    add_setting(db_session, "pb_allowed_collections", ["posts"])
    db_session.commit()

    assert client.get("/api/pb/collections/secrets/records").status_code == 404
    assert fake_pb.calls == []
    assert client.get("/api/pb/collections/posts/records").status_code == 200


def test_collections_listing_hides_system_collections(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.get("/api/pb/collections")
    assert r.status_code == 200
    assert [c["name"] for c in r.json()["items"]] == ["posts"]


# ═══ record CRUD ═══

def test_list_records_passes_query_params(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.get(
        "/api/pb/collections/posts/records",
        params={"page": 2, "perPage": 10, "sort": "-created", "filter": "a=1", "expand": "author"},
    )
    assert r.status_code == 200
    call = fake_pb.calls[-1]
    assert call[0] == "list_records" and call[1] == "posts"
    assert call[2] == {"page": 2, "per_page": 10, "sort": "-created", "filter": "a=1", "expand": "author"}


def test_record_crud_roundtrip(client, db_session, fake_pb):
    _admin(client, db_session)

    assert client.post("/api/pb/collections/posts/records", json={"title": "x"}).status_code == 200
    assert ("create_record", "posts", {"title": "x"}) in fake_pb.calls

    assert client.get("/api/pb/collections/posts/records/rec1").status_code == 200
    assert ("get_record", "posts", "rec1") in fake_pb.calls

    assert client.patch("/api/pb/collections/posts/records/rec1", json={"title": "y"}).status_code == 200
    assert ("update_record", "posts", "rec1", {"title": "y"}) in fake_pb.calls

    assert client.put("/api/pb/collections/posts/records/rec1", json={"title": "z"}).status_code == 200
    assert ("update_record", "posts", "rec1", {"title": "z"}) in fake_pb.calls

    assert client.delete("/api/pb/collections/posts/records/rec1").status_code == 200
    assert ("delete_record", "posts", "rec1") in fake_pb.calls


def test_invalid_json_body_rejected(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post(
        "/api/pb/collections/posts/records",
        content=b"not json",
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 400
    assert client.post("/api/pb/collections/posts/records", json=["a", "b"]).status_code == 400


def test_pb_errors_are_mapped(client, db_session, fake_pb):
    _admin(client, db_session)

    fake_pb.error = PocketBaseNotFound("Record not found.")
    assert client.get("/api/pb/collections/posts/records/missing").status_code == 404

    fake_pb.error = PocketBaseUnreachable("down")
    assert client.get("/api/pb/collections/posts/records").status_code == 503

    fake_pb.error = PocketBaseError("Field 'x' is invalid.", status=400, data={"x": {"code": "validation_required", "message": "Missing"}})
    r = client.get("/api/pb/collections/posts/records")
    assert r.status_code == 400
    assert r.json()["detail"]["message"] == "Field 'x' is invalid."
    assert r.json()["detail"]["fields"]["x"]["message"] == "Missing"


# ═══ management endpoints ═══

def test_reveal_credentials_returns_creds_and_audits(client, db_session, fake_pb, monkeypatch):
    _admin(client, db_session)
    add_setting(db_session, "pb_admin_email", "anita@anita.local")
    add_setting(db_session, "pb_admin_password", "very-secret")
    db_session.commit()

    events = []

    class FakeLogger:
        def warn(self, message): events.append(message)
        def info(self, message): events.append(message)
        def error(self, message): events.append(message)

    monkeypatch.setattr(pb_route, "logger", FakeLogger())

    r = client.post("/api/pb/reveal-credentials")
    assert r.status_code == 200
    assert r.json() == {"email": "anita@anita.local", "password": "very-secret"}
    assert any("revealed" in e and "admin1" in e for e in events)


def test_reveal_credentials_without_creds_is_404(client, db_session, fake_pb):
    _admin(client, db_session)
    assert client.post("/api/pb/reveal-credentials").status_code == 404


def test_restart_and_reset_reject_external_mode(client, db_session, fake_pb):
    _admin(client, db_session)
    add_setting(db_session, "pb_mode", "external")
    db_session.commit()
    assert client.post("/api/pb/restart").status_code == 400
    assert client.post("/api/pb/reset-credentials").status_code == 400


def test_status_and_test_endpoints(client, db_session, fake_pb, monkeypatch):
    _admin(client, db_session)

    async def fake_status(db):
        return {"mode": "managed", "running": True, "reachable": True}

    monkeypatch.setattr(pb_route.pb_runtime, "status", fake_status)

    r = client.get("/api/pb/status")
    assert r.status_code == 200
    assert r.json()["running"] is True

    r = client.post("/api/pb/test")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["collections"] == 2

    fake_pb.error = PocketBaseUnreachable("down")
    r = client.post("/api/pb/test")
    assert r.status_code == 200
    assert r.json()["ok"] is False


def test_download_endpoint_calls_runtime(client, db_session, fake_pb, monkeypatch):
    _admin(client, db_session)

    async def fake_download():
        return {"version": "0.40.6", "path": "/tmp/pocketbase"}

    monkeypatch.setattr(pb_route.pb_runtime, "download_binary", fake_download)
    r = client.post("/api/pb/download")
    assert r.status_code == 200
    assert r.json()["version"] == "0.40.6"


# ═══ public config & proxy ═══

def test_public_config_resolution(client, db_session):
    r = client.get("/api/config/public")
    assert r.status_code == 200
    assert r.json() == {"pb_public_url": "", "pb_public_proxy": False, "favicon": ""}

    add_setting(db_session, "pb_url", "http://pb.local:8090")
    db_session.commit()
    assert client.get("/api/config/public").json()["pb_public_url"] == "http://pb.local:8090"

    add_setting(db_session, "pb_public_proxy", True)
    db_session.commit()
    assert client.get("/api/config/public").json()["pb_public_url"] == "/pb-public"

    add_setting(db_session, "pb_public_url", "https://db.example.com/")
    db_session.commit()
    assert client.get("/api/config/public").json()["pb_public_url"] == "https://db.example.com"


def test_public_proxy_disabled_is_404(client, db_session):
    assert client.get("/pb-public/api/collections/posts/records").status_code == 404


def test_public_proxy_forwards_api_paths_only(client, db_session, monkeypatch):
    add_setting(db_session, "pb_public_proxy", True)
    add_setting(db_session, "pb_url", "http://pb.local:8090")
    db_session.commit()

    seen = {}

    async def fake_forward(request, target_url):
        seen["target"] = target_url
        seen["method"] = request.method
        return Response(content=b'{"items":[]}', status_code=200, media_type="application/json")

    monkeypatch.setattr(pb_route, "_forward_public", fake_forward)

    r = client.get("/pb-public/api/collections/posts/records?page=1")
    assert r.status_code == 200
    assert seen["target"] == "http://pb.local:8090/api/collections/posts/records"

    # the PocketBase dashboard (/_/) is never proxied
    assert client.get("/pb-public/_/").status_code == 404
    assert client.get("/pb-public/anything-else").status_code == 404


def test_public_proxy_post_needs_no_csrf_token(raw_client, db_session):
    add_setting(db_session, "pb_public_proxy", True)
    add_setting(db_session, "pb_url", "http://pb.local:8090")
    db_session.commit()

    async def fake_forward(request, target_url):
        return Response(content=b'{"ok":true}', status_code=200, media_type="application/json")

    import routes.pb_route as pr
    pr_orig = pr._forward_public
    pr._forward_public = fake_forward
    try:
        r = raw_client.post("/pb-public/api/collections/orders/records", json={"item": "x"})
        assert r.status_code == 200
    finally:
        pr._forward_public = pr_orig


# ═══ config route integration ═══

def test_config_managed_mode_ignores_connection_fields(client, db_session):
    _admin(client, db_session)
    r = client.post("/api/config/", json={
        "pb_mode": "managed",
        "pb_url": "http://evil.example",
        "pb_admin_email": "evil@example.com",
        "pb_admin_password": "evil-password",
    })
    assert r.status_code == 200, r.text
    assert _stored(db_session, "pb_url") != "http://evil.example"
    assert _stored(db_session, "pb_admin_email") != "evil@example.com"
    assert _stored(db_session, "pb_admin_password") != "evil-password"


def test_config_external_mode_accepts_connection_fields(client, db_session):
    _admin(client, db_session)
    r = client.post("/api/config/", json={
        "pb_mode": "external",
        "pb_url": "https://db.example.com",
        "pb_admin_email": "root@example.com",
        "pb_admin_password": "real-password",
    })
    assert r.status_code == 200, r.text
    assert _stored(db_session, "pb_url") == "https://db.example.com"
    assert _stored(db_session, "pb_admin_email") == "root@example.com"
    assert _stored(db_session, "pb_admin_password") == "real-password"


def test_config_omitted_allowlist_keeps_stored_value(client, db_session):
    _admin(client, db_session)
    add_setting(db_session, "pb_allowed_collections", ["posts"])
    db_session.commit()

    # a save that does not mention pb_allowed_collections must not wipe it
    r = client.post("/api/config/", json={"pb_mode": "managed"})
    assert r.status_code == 200
    assert _stored(db_session, "pb_allowed_collections") == ["posts"]

    r = client.post("/api/config/", json={"pb_allowed_collections": ["pages"]})
    assert r.status_code == 200
    assert _stored(db_session, "pb_allowed_collections") == ["pages"]


def test_config_validates_pb_runtime_fields(client, db_session):
    _admin(client, db_session)
    assert client.post("/api/config/", json={"pb_mode": "weird"}).status_code == 422
    assert client.post("/api/config/", json={"pb_port": 80}).status_code == 422
    assert client.post("/api/config/", json={"pb_port": 99999}).status_code == 422
    assert client.post("/api/config/", json={"pb_allowed_collections": "posts"}).status_code == 422
    assert client.post("/api/config/", json={"pb_public_proxy": "definitely"}).status_code == 422
    assert client.post("/api/config/", json={"pb_public_proxy": True}).status_code == 200
    assert client.post("/api/config/", json={"pb_allowed_collections": ["posts", "pages"]}).status_code == 200
