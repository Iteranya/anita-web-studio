# tests/test_media_hardening.py

import asyncio
import io
import re

import pytest
from PIL import Image

from routes import media_route
from services import media as media_mod
from services.media import (
    ImageProcessingError,
    MediaService,
    ensure_media_collection,
)
from tests.helpers import add_admin, login


class FakeClient:
    url = "http://pb.test"
    collection_id = "col1"

    def __init__(self):
        self.records = []
        self.collections = []
        self.uploaded = []
        self.updated = []
        self.deleted = []
        self.created_collections = []
        self.updated_collections = []

    async def upload_file(self, collection, filename, file_bytes, content_type="application/octet-stream", fields=None, file_field="file"):
        self.uploaded.append({
            "collection": collection, "filename": filename, "bytes": file_bytes,
            "content_type": content_type, "fields": fields,
        })
        return {"id": "rec1", "collectionId": self.collection_id, "file": filename, "filename": filename}

    async def list_records(self, collection, **kw):
        self.last_list_kw = kw
        return {"items": list(self.records), "totalPages": 1, "totalItems": len(self.records)}

    async def update_record(self, collection, record_id, data):
        self.updated.append((collection, record_id, data))
        return {"id": record_id, **data}

    async def delete_record(self, collection, record_id):
        self.deleted.append((collection, record_id))
        return {}

    async def list_collections(self):
        return [dict(c) for c in self.collections]

    async def create_collection(self, payload):
        self.created_collections.append(payload)
        return {"id": "newcol", **payload}

    async def update_collection(self, collection, payload):
        self.updated_collections.append((collection, payload))
        return {"id": collection, **payload}

    def file_url(self, record, field="file"):
        return f"http://pb.test/api/files/{record.get('collectionId', 'col1')}/{record.get('id', '')}/{record.get(field, '')}"


def _png_bytes(size=(8, 8), mode="RGB"):
    color = (200, 30, 30) if mode == "RGB" else (200, 30, 30, 128)
    img = Image.new(mode, size, color)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _admin(client, db):
    add_admin(db, "admin1")
    login(client, "admin1")


# ═══ service-level ═══

def test_process_and_save_image_uses_uuid_filename_and_keeps_original():
    fake = FakeClient()
    svc = MediaService(fake)

    out = asyncio.run(svc.process_and_save_image(_png_bytes(), "my photo.PNG"))

    assert re.match(r"^[0-9a-f]{32}\.(jpg|webp)$", out["saved_as"]), out["saved_as"]
    assert out["original"] == "my photo.PNG"
    assert out["record_id"] == "rec1"
    assert out["storage"] == "pocketbase"
    up = fake.uploaded[0]
    assert up["collection"] == "media"
    assert up["filename"] == out["saved_as"]
    assert up["fields"]["original_name"] == "my photo.PNG"
    assert up["content_type"] in ("image/jpeg", "image/webp")


def test_alpha_image_becomes_webp():
    fake = FakeClient()
    svc = MediaService(fake)
    out = asyncio.run(svc.process_and_save_image(_png_bytes(mode="RGBA"), "alpha.png"))
    assert out["format_chosen"] == "webp"
    assert out["saved_as"].endswith(".webp")
    assert fake.uploaded[0]["content_type"] == "image/webp"


def test_size_cap_enforced(monkeypatch):
    monkeypatch.setattr(media_mod, "MAX_MEDIA_BYTES", 10)
    svc = MediaService(FakeClient())
    with pytest.raises(ImageProcessingError, match="too large"):
        asyncio.run(svc.process_and_save_image(b"x" * 50, "big.png"))
    assert svc.client.uploaded == []


def test_pixel_cap_enforced(monkeypatch):
    monkeypatch.setattr(media_mod, "MAX_IMAGE_PIXELS", 100)
    monkeypatch.setattr(media_mod.Image, "MAX_IMAGE_PIXELS", 100)
    svc = MediaService(FakeClient())
    with pytest.raises(ImageProcessingError, match="too many pixels"):
        asyncio.run(svc.process_and_save_image(_png_bytes(size=(20, 20)), "huge.png"))
    assert svc.client.uploaded == []


def test_non_image_rejected():
    svc = MediaService(FakeClient())
    with pytest.raises(ImageProcessingError):
        asyncio.run(svc.process_and_save_image(b"not an image", "fake.png"))


def test_find_by_filename_uses_filter_query():
    fake = FakeClient()
    fake.records = [{"id": "r1", "collectionId": "c1", "file": "a.webp", "filename": "a.webp"}]
    svc = MediaService(fake)

    item = asyncio.run(svc.find_by_filename('a.webp'))
    assert item["url"] == "http://pb.test/api/files/c1/r1/a.webp"
    assert fake.last_list_kw["per_page"] == 1
    assert 'filename="a.webp"' in fake.last_list_kw["filter"]


# ═══ ensure_media_collection ═══

def test_ensure_media_collection_creates_when_missing():
    fake = FakeClient()
    result = asyncio.run(ensure_media_collection(fake))
    assert result["created"] is True
    payload = fake.created_collections[0]
    assert payload["name"] == "media"
    names = [f["name"] for f in payload["fields"]]
    for expected in ("filename", "file", "friendly_name", "description", "size", "format"):
        assert expected in names
    assert payload["listRule"] == ""
    assert payload["createRule"] is None


def test_ensure_media_collection_repairs_additively():
    fake = FakeClient()
    existing_fields = [
        {"name": "filename", "type": "text", "id": "f1", "required": True},
        {"name": "custom_col", "type": "text", "id": "f2"},
    ]
    fake.collections = [{
        "id": "col1", "name": "media", "type": "base", "fields": existing_fields,
        "listRule": "", "viewRule": "", "createRule": None, "updateRule": None, "deleteRule": None,
        "indexes": ["CREATE INDEX idx_x ON media (custom_col)"],
    }]

    result = asyncio.run(ensure_media_collection(fake))

    assert result["created"] is False
    added = result["added_fields"]
    assert "file" in added and "filename" not in added and "custom_col" not in added
    _, payload = fake.updated_collections[0]
    names = [f.get("name") for f in payload["fields"]]
    assert names.count("filename") == 1
    assert "custom_col" in names
    assert any(f.get("id") == "f2" for f in payload["fields"])  # existing field preserved verbatim
    assert payload["indexes"] == ["CREATE INDEX idx_x ON media (custom_col)"]
    assert payload["listRule"] == ""


def test_ensure_media_collection_noop_when_complete():
    fake = FakeClient()
    fake.collections = [{
        "id": "col1", "name": "media", "type": "base",
        "fields": [dict(f) for f in media_mod.MEDIA_COLLECTION_FIELDS],
        "listRule": "", "viewRule": "", "createRule": None, "updateRule": None, "deleteRule": None,
    }]
    result = asyncio.run(ensure_media_collection(fake))
    assert result["created"] is False
    assert result["added_fields"] == []
    assert fake.updated_collections == []
    assert fake.created_collections == []


# ═══ route-level ═══

@pytest.fixture
def fake_pb(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(media_route, "get_client_for_settings", lambda settings: fake)
    return fake


def test_patch_metadata_sanitizes_html(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.patch("/api/media/rec1", json={
        "friendly_name": "<script>alert(1)</script>Hello",
        "description": "<b>bold</b><img src=x onerror=alert(1)>",
    })
    assert r.status_code == 200, r.text
    _, record_id, data = fake_pb.updated[0]
    assert record_id == "rec1"
    assert "<script" not in data["friendly_name"] and "Hello" in data["friendly_name"]
    assert "<b>" not in data["description"] and "<img" not in data["description"]
    assert "bold" in data["description"]


def test_upload_too_large_reports_error(client, db_session, fake_pb, monkeypatch):
    _admin(client, db_session)
    monkeypatch.setattr(media_route, "MAX_MEDIA_BYTES", 10)
    monkeypatch.setattr(media_mod, "MAX_MEDIA_BYTES", 10)
    r = client.post("/api/media/", files=[("files", ("big.png", b"x" * 50, "image/png"))])
    assert r.status_code == 200
    report = r.json()["files"][0]
    assert "too large" in report["error"]
    assert fake_pb.uploaded == []


def test_upload_success_route(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/media/", files=[("files", ("photo.png", _png_bytes(), "image/png"))])
    assert r.status_code == 200, r.text
    report = r.json()["files"][0]
    assert report["record_id"] == "rec1"
    assert report["storage"] == "pocketbase"
    assert re.match(r"^[0-9a-f]{32}\.(jpg|webp)$", report["saved_as"])
    assert "error" not in report


def test_get_media_proxies_pocketbase_bytes_same_origin(client, db_session, fake_pb, monkeypatch):
    fake_pb.records = [{"id": "r1", "collectionId": "c1", "file": "abc.webp", "filename": "abc.webp"}]
    calls = []

    async def fake_fetch(url):
        calls.append(url)
        return b"webp-bytes", "image/webp"

    monkeypatch.setattr(media_route, "_fetch_upstream_media", fake_fetch)
    r = client.get("/media/abc.webp", follow_redirects=False)
    assert r.status_code == 200
    assert r.content == b"webp-bytes"
    assert r.headers["content-type"].startswith("image/webp")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"].startswith("public, max-age=300")
    assert calls == ["http://pb.test/api/files/c1/r1/abc.webp"]


def test_list_media_returns_same_origin_alias(client, db_session, fake_pb):
    _admin(client, db_session)
    fake_pb.records = [{"id": "r1", "collectionId": "c1", "file": "abc.webp", "filename": "abc.webp", "size": 3, "format": "webp"}]
    r = client.get("/api/media/")
    assert r.status_code == 200
    assert r.json()[0]["url"] == "/media/abc.webp"


def test_upload_success_route_reports_same_origin_url(client, db_session, fake_pb):
    _admin(client, db_session)
    r = client.post("/api/media/", files=[("files", ("photo.png", _png_bytes(), "image/png"))])
    assert r.status_code == 200, r.text
    report = r.json()["files"][0]
    assert report["url"] == f"/media/{report['saved_as']}"


def test_get_media_rejects_traversal(client, db_session, fake_pb):
    assert client.get("/media/..%2F..%2Fanita.db").status_code in (400, 404)


def test_media_unconfigured_returns_503(client, db_session):
    _admin(client, db_session)
    r = client.get("/api/media/")
    assert r.status_code == 503


def test_delete_media_maps_not_found(client, db_session, fake_pb):
    _admin(client, db_session)
    from services.pocketbase import PocketBaseNotFound

    async def boom(collection, record_id):
        raise PocketBaseNotFound("missing")

    fake_pb.delete_record = boom
    assert client.delete("/api/media/nope").status_code == 404
