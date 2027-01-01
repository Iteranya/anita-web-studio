"""First-run seeding of a site template's PocketBase content.

A database template can carry a ``template_seed`` setting pointing at a folder
under ``anita-template/`` (e.g. ``anita-template/anita-default/seed.json``)
with media files and posts. Once PocketBase is up and the reserved collections
exist, :func:`seed_template_if_pending` copies the media and posts in (skipping
anything that already exists), then removes the marker so later deletions by
the user are not undone on the next boot.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from data import crud
from services.pocketbase import PocketBaseClient

logger = logging.getLogger("TemplateSeed")

TEMPLATE_SEED_KEY = "template_seed"
DEFAULT_TEMPLATE_SEED_ROOT = Path(__file__).resolve().parent.parent / "anita-template"

_SEED_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]{1,200}$")


async def seed_template_if_pending(
    db: Session,
    client: PocketBaseClient,
    seed_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Seed media + posts from the template manifest when the setting is present.

    Idempotent per record (existing filename / slug is skipped), so a partial
    failure can simply be retried on the next startup.
    """
    settings = crud.get_all_settings(db)
    seed_name = settings.get(TEMPLATE_SEED_KEY)
    if not isinstance(seed_name, str) or not seed_name.strip():
        return {"seeded": False, "reason": "no template_seed setting"}
    seed_name = seed_name.strip()
    if not _SEED_NAME_RE.match(seed_name):
        logger.warning("Ignoring invalid template_seed=%r", seed_name)
        return {"seeded": False, "reason": "invalid template_seed"}

    root = Path(seed_root) if seed_root is not None else DEFAULT_TEMPLATE_SEED_ROOT
    seed_dir = root / seed_name
    manifest_path = seed_dir / "seed.json"
    if not manifest_path.is_file():
        logger.warning("Template seed manifest missing: %s", manifest_path)
        return {"seeded": False, "reason": "manifest missing"}

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    media_created = 0
    posts_created = 0

    for item in manifest.get("media", []):
        filename = str(item.get("filename") or "")
        if not _SAFE_TOKEN_RE.match(filename):
            continue
        asset_rel = str(item.get("asset") or f"media/{filename}")
        asset_path = (seed_dir / asset_rel).resolve()
        try:
            asset_path.relative_to(seed_dir.resolve())
        except ValueError:
            continue  # path escape attempt in a malformed manifest
        if not asset_path.is_file():
            continue
        existing = await client.list_records("media", page=1, per_page=1, filter=f'filename = "{filename}"')
        if existing.get("items"):
            continue
        fields = {k: item.get(k) for k in ("filename", "original_name", "friendly_name", "description", "size", "format")}
        await client.upload_file(
            "media",
            asset_path.name,
            asset_path.read_bytes(),
            content_type=item.get("content_type") or "image/webp",
            fields=fields,
        )
        media_created += 1

    for post in manifest.get("posts", []):
        slug = str(post.get("slug") or "")
        if not _SAFE_TOKEN_RE.match(slug):
            continue
        existing = await client.list_records("posts", page=1, per_page=1, filter=f'slug = "{slug}"')
        if existing.get("items"):
            continue
        payload = {
            k: post.get(k)
            for k in ("title", "slug", "excerpt", "body", "cover", "status", "published_at", "author", "tags")
            if k in post
        }
        await client.create_record("posts", payload)
        posts_created += 1

    # Seeding finished — drop the marker so user deletions are never undone.
    crud.delete_setting(db, TEMPLATE_SEED_KEY)
    return {"seeded": True, "media_created": media_created, "posts_created": posts_created}
