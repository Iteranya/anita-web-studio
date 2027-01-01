"""Default install template: clean showcase DB + PocketBase seed manifest + seeding service."""
import asyncio
import json
import re
import sqlite3
from pathlib import Path

from data import crud
from services import template_seed
from services.users import DEFAULT_ROLES

REPO = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = REPO / "anita-template"
TEMPLATE_DB = TEMPLATE_DIR / "anita-default.db"
SEED_DIR = TEMPLATE_DIR / "anita-default"


def _template_conn():
    return sqlite3.connect(TEMPLATE_DB)


def _parse(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception:
            return v
    return v


def test_default_template_db_is_a_clean_showcase():
    con = _template_conn()
    try:
        pages = dict(con.execute("select slug, type from pages").fetchall())
        assert pages == {
            "home": "html",
            "anita-theme": "css",
            "blog": "html",
            "article": "html",
            "about": "html",
        }
        assert con.execute("select count(*) from users").fetchone()[0] == 0

        labels = set(con.execute(
            "select pl.page_slug, l.name from page_labels pl join labels l on l.id = pl.label_id"
        ).fetchall())
        assert ("home", "sys:home") in labels and ("home", "any:read") in labels
        assert ("anita-theme", "any:read") in labels
        for slug in ("blog", "article", "about"):
            assert (slug, "sys:head") in labels and (slug, "any:read") in labels

        roles = {r: json.loads(p) for r, p in con.execute("select role_name, permissions_json from roles")}
        assert roles == {k: list(v) for k, v in DEFAULT_ROLES.items()}

        settings = {k: _parse(v) for k, v in con.execute("select key, value from settings")}
        assert settings["template_seed"] == "anita-default"
        assert settings["pb_mode"] == "managed"
        assert settings["theme"] == "default"
        assert settings["anita_port"] == 6001
        assert settings["pb_port"] == 7001
        assert "pb_admin_email" not in settings and "pb_admin_password" not in settings
        assert not any(k.startswith(("midtrans", "ai_")) or k in ("system_note", "temperature") for k in settings)
    finally:
        con.close()


def test_default_template_seed_assets_cover_all_references():
    manifest = json.loads((SEED_DIR / "seed.json").read_text(encoding="utf-8"))
    media_names = {m["filename"] for m in manifest["media"]}
    assert len(media_names) == len(manifest["media"]) == 3

    for item in manifest["media"]:
        asset = SEED_DIR / item["asset"]
        assert asset.is_file(), item["asset"]
        assert asset.stat().st_size == item["size"]

    con = _template_conn()
    try:
        pages_html = "\n".join(html or "" for (html,) in con.execute("select html from pages"))
        settings = dict(con.execute("select key, value from settings").fetchall())
    finally:
        con.close()
    referenced = set(re.findall(r"/media/([A-Za-z0-9._-]+)", pages_html + "\n" + str(settings.get("favicon"))))
    for post in manifest["posts"]:
        referenced.update(re.findall(r"/media/([A-Za-z0-9._-]+)", post.get("cover") or ""))
    assert referenced <= media_names, sorted(referenced - media_names)

    slugs = [p["slug"] for p in manifest["posts"]]
    assert len(slugs) == len(set(slugs)) == 4
    assert all(p["status"] == "published" and p["body"] for p in manifest["posts"])


class _FakeClient:
    def __init__(self):
        self.media = []
        self.posts = []
        self.uploads = []
        self.created = []

    async def list_records(self, collection, *, page=1, per_page=30, sort=None, filter=None, expand=None):
        store = self.media if collection == "media" else self.posts
        m = re.search(r'(\w+) = "([^"]+)"', filter or "")
        if m:
            key, val = m.groups()
            items = [r for r in store if r.get(key) == val]
        else:
            items = list(store)
        return {"items": items, "page": page, "totalItems": len(items), "totalPages": 1}

    async def upload_file(self, collection, filename, file_bytes, content_type="application/octet-stream", fields=None, file_field="file"):
        self.uploads.append((collection, filename, file_bytes, content_type, dict(fields or {})))
        rec = {"id": "m1", **(fields or {})}
        self.media.append(rec)
        return rec

    async def create_record(self, collection, data):
        self.created.append(dict(data))
        self.posts.append({"id": "p1", **data})
        return data


def test_seed_template_if_pending_is_idempotent(db_session, tmp_path):
    seed_dir = tmp_path / "demo"
    (seed_dir / "media").mkdir(parents=True)
    (seed_dir / "media" / "aaa.webp").write_bytes(b"RIFF-fake-webp")
    (seed_dir / "seed.json").write_text(json.dumps({
        "media": [{"filename": "aaa.webp", "original_name": "a.png", "size": 14, "format": "webp", "asset": "media/aaa.webp"}],
        "posts": [{"title": "Hi", "slug": "hi", "excerpt": "x", "body": "Hello", "cover": "/media/aaa.webp",
                   "status": "published", "published_at": "2027-01-01 00:00:00.000Z", "author": "Anita", "tags": ["intro"]}],
    }), encoding="utf-8")

    crud.save_setting(db_session, template_seed.TEMPLATE_SEED_KEY, "demo")
    client = _FakeClient()

    first = asyncio.run(template_seed.seed_template_if_pending(db_session, client, seed_root=tmp_path))
    assert first == {"seeded": True, "media_created": 1, "posts_created": 1}
    assert len(client.uploads) == 1 and client.uploads[0][2] == b"RIFF-fake-webp"
    assert client.created[0]["slug"] == "hi" and client.created[0]["tags"] == ["intro"]
    # marker removed after a successful seed
    assert crud.get_setting(db_session, template_seed.TEMPLATE_SEED_KEY) is None

    second = asyncio.run(template_seed.seed_template_if_pending(db_session, client, seed_root=tmp_path))
    assert second["seeded"] is False
    assert len(client.uploads) == 1 and len(client.created) == 1


def test_seed_template_skips_existing_records(db_session, tmp_path):
    seed_dir = tmp_path / "demo"
    seed_dir.mkdir()
    (seed_dir / "seed.json").write_text(json.dumps({
        "media": [{"filename": "aaa.webp", "size": 1, "asset": "media/aaa.webp"}],
        "posts": [{"title": "Hi", "slug": "hi"}],
    }), encoding="utf-8")
    (seed_dir / "media").mkdir()
    (seed_dir / "media" / "aaa.webp").write_bytes(b"x")
    crud.save_setting(db_session, template_seed.TEMPLATE_SEED_KEY, "demo")
    client = _FakeClient()
    client.media.append({"filename": "aaa.webp"})
    client.posts.append({"slug": "hi"})

    res = asyncio.run(template_seed.seed_template_if_pending(db_session, client, seed_root=tmp_path))
    assert res == {"seeded": True, "media_created": 0, "posts_created": 0}
    assert client.uploads == [] and client.created == []


def test_seed_template_rejects_invalid_name(db_session, tmp_path):
    crud.save_setting(db_session, template_seed.TEMPLATE_SEED_KEY, "../escape")
    res = asyncio.run(template_seed.seed_template_if_pending(db_session, _FakeClient(), seed_root=tmp_path))
    assert res["seeded"] is False and res["reason"] == "invalid template_seed"
    assert crud.get_setting(db_session, template_seed.TEMPLATE_SEED_KEY) == "../escape"


def test_install_copies_default_template_without_prompt(monkeypatch, tmp_path):
    import main as main_module

    templates = tmp_path / "anita-template"
    templates.mkdir()
    (templates / "anita-default.db").write_bytes(b"template-bytes")
    (templates / "other.db").write_bytes(b"other-bytes")

    monkeypatch.setattr(main_module, "BASE_DIR", tmp_path)
    monkeypatch.setattr(main_module, "ENV_PATH", tmp_path / ".env")
    (tmp_path / ".env").write_text("JWT_SECRET=test-secret\n", encoding="utf-8")
    monkeypatch.setattr("builtins.input", lambda *a: (_ for _ in ()).throw(AssertionError("prompted on default template")))

    main_module.interactive_setup()

    assert (tmp_path / "anita.db").read_bytes() == b"template-bytes"
