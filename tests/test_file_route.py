# tests/test_file_route.py

import pytest

from routes import file_route
from tests.helpers import add_admin, add_role, add_user, login


@pytest.fixture
def file_dir(tmp_path, monkeypatch):
    target = tmp_path / "file"
    target.mkdir()
    monkeypatch.setattr(file_route, "FILE_DIR", target)
    return target


def test_image_upload_and_public_read(client, db_session, file_dir):
    add_admin(db_session, "admin1")
    login(client, "admin1")

    r = client.post("/api/files/", files={"file": ("photo.png", b"\x89PNG\r\n\x1a\nfake", "image/png")})
    assert r.status_code == 200, r.text
    assert (file_dir / "photo.png").is_file()

    # anonymous read is allowed for images
    r = client.get("/file/photo.png")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/png")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.content.startswith(b"\x89PNG")


def test_non_image_read_requires_file_read_permission(client, db_session, file_dir):
    add_admin(db_session, "admin1")
    login(client, "admin1")
    r = client.post("/api/files/", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 200

    # anonymous -> hidden
    client.cookies.delete("access_token")
    assert client.get("/file/notes.txt").status_code == 404

    # admin (wildcard) -> allowed
    login(client, "admin1")
    r = client.get("/file/notes.txt")
    assert r.status_code == 200
    assert r.content == b"hello"


def test_viewer_cannot_upload_or_delete(client, db_session, file_dir):
    add_role(db_session, "viewer", [])
    add_user(db_session, "viewer1", role="viewer")
    login(client, "viewer1")

    r = client.post("/api/files/", files={"file": ("photo.png", b"x", "image/png")})
    assert r.status_code == 403
    r = client.delete("/api/files/photo.png")
    assert r.status_code == 403


def test_traversal_filenames_rejected(client, db_session, file_dir):
    add_admin(db_session, "admin1")
    login(client, "admin1")

    for name in ["../evil.png", "..\\evil.png", "sub/evil.png", ".hidden.png", ".."]:
        r = client.post("/api/files/", files={"file": (name, b"x", "image/png")})
        assert r.status_code == 400, (name, r.status_code, r.text)
    assert not (file_dir.parent / "evil.png").exists()


def test_disallowed_extensions_rejected(client, db_session, file_dir):
    add_admin(db_session, "admin1")
    login(client, "admin1")

    for name in ["page.html", "evil.svg", "script.js", "app.exe"]:
        r = client.post("/api/files/", files={"file": (name, b"<script>", "text/plain")})
        assert r.status_code == 400, name


def test_oversized_upload_rejected(client, db_session, file_dir, monkeypatch):
    add_admin(db_session, "admin1")
    login(client, "admin1")
    monkeypatch.setattr(file_route, "MAX_FILE_BYTES", 10)

    r = client.post("/api/files/", files={"file": ("big.png", b"x" * 11, "image/png")})
    assert r.status_code == 413
    assert not (file_dir / "big.png").exists()


def test_admin_delete_file(client, db_session, file_dir):
    add_admin(db_session, "admin1")
    login(client, "admin1")

    client.post("/api/files/", files={"file": ("photo.png", b"x", "image/png")})
    r = client.delete("/api/files/photo.png")
    assert r.status_code == 200
    assert not (file_dir / "photo.png").exists()
    assert client.delete("/api/files/photo.png").status_code == 404


def test_delete_traversal_rejected(client, db_session, file_dir):
    add_admin(db_session, "admin1")
    login(client, "admin1")
    r = client.delete("/api/files/..%2F..%2Fanita.db")
    assert r.status_code in (400, 404)
