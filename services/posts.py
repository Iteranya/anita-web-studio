"""
Posts on PocketBase (headless blog).

The reserved ``posts`` collection is ensured at startup like ``media``.
PocketBase is the single source of truth; markdown stays raw in ``body`` and
is rendered to sanitized HTML on the server when served or previewed.
"""

import logging
from typing import Any, Dict, List, Optional

import markdown as md_lib
import nh3

from services.pocketbase import PocketBaseClient

logger = logging.getLogger("PostsService")

POSTS_COLLECTION_NAME = "posts"

# PocketBase v0.40 field schema is flat (no nested "options" wrapper).
POSTS_COLLECTION_FIELDS: List[Dict[str, Any]] = [
    {"name": "title", "type": "text", "required": True, "max": 300},
    {"name": "slug", "type": "text", "required": True, "max": 200},
    {"name": "excerpt", "type": "text", "max": 500},
    {"name": "body", "type": "text"},
    {"name": "cover", "type": "text"},
    {"name": "status", "type": "select", "values": ["draft", "published"], "maxSelect": 1},
    {"name": "published_at", "type": "date"},
    {"name": "author", "type": "text"},
    {"name": "tags", "type": "json"},
    {"name": "created", "type": "autodate", "onCreate": True, "onUpdate": False},
    {"name": "updated", "type": "autodate", "onCreate": True, "onUpdate": True},
]

POSTS_COLLECTION_INDEXES: List[str] = [
    "CREATE UNIQUE INDEX `idx_posts_slug` ON `posts` (`slug`)",
]

# Public can only ever see published posts; writes are superuser-only (Anita).
POSTS_LIST_RULE = 'status = "published"'

_MAX_MARKDOWN_EXTENSIONS = ["extra", "sane_lists"]


def render_markdown(source: Optional[str]) -> str:
    """Markdown → HTML, sanitized with nh3 (no scripts/handlers/dangerous URLs)."""
    if not source:
        return ""
    rendered = md_lib.markdown(str(source), extensions=_MAX_MARKDOWN_EXTENSIONS, output_format="html")
    return nh3.clean(rendered)


async def ensure_posts_collection(client: PocketBaseClient) -> Dict[str, Any]:
    """Create the reserved ``posts`` collection, or additively repair it.

    Never removes or rewrites existing fields/rules (they may have been changed
    in the PocketBase dashboard on purpose). Missing fields and the slug index
    are appended.
    """
    collections = await client.list_collections()
    existing = next((c for c in collections if c.get("name") == POSTS_COLLECTION_NAME), None)

    if existing is None:
        created = await client.create_collection({
            "name": POSTS_COLLECTION_NAME,
            "type": "base",
            "fields": [dict(f) for f in POSTS_COLLECTION_FIELDS],
            "indexes": list(POSTS_COLLECTION_INDEXES),
            "listRule": POSTS_LIST_RULE,
            "viewRule": POSTS_LIST_RULE,
            "createRule": None,
            "updateRule": None,
            "deleteRule": None,
        })
        logger.info("Created 'posts' collection in PocketBase")
        return {"created": True, "added_fields": [], "collection": created}

    existing_fields = existing.get("fields") or []
    have = {f.get("name") for f in existing_fields}
    missing = [dict(f) for f in POSTS_COLLECTION_FIELDS if f["name"] not in have]

    existing_indexes = list(existing.get("indexes") or [])
    have_idx = {" ".join(str(i).split()) for i in existing_indexes}
    missing_idx = [i for i in POSTS_COLLECTION_INDEXES if " ".join(i.split()) not in have_idx]

    if not missing and not missing_idx:
        return {"created": False, "added_fields": [], "collection": existing}

    payload = {"fields": [dict(f) for f in existing_fields] + missing}
    if missing_idx:
        payload["indexes"] = existing_indexes + missing_idx
    updated = await client.update_collection(existing.get("id") or existing.get("name"), payload)
    if missing:
        logger.info("Repaired 'posts' collection in PocketBase (added: %s)", ", ".join(f["name"] for f in missing))
    return {"created": False, "added_fields": [f["name"] for f in missing], "collection": updated}


# ── record shaping ───────────────────────────────────────────────────

def _esc_filter(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def _tags(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(v) for v in value if v is not None]
    return []


def post_summary(record: Dict[str, Any]) -> Dict[str, Any]:
    """Public list shape — no body."""
    return {
        "id": record.get("id", ""),
        "slug": record.get("slug", ""),
        "title": record.get("title", ""),
        "excerpt": record.get("excerpt", ""),
        "cover": record.get("cover", ""),
        "status": record.get("status", ""),
        "published_at": record.get("published_at", ""),
        "author": record.get("author", ""),
        "tags": _tags(record.get("tags")),
        "created": record.get("created", ""),
        "updated": record.get("updated", ""),
    }


def post_full(record: Dict[str, Any]) -> Dict[str, Any]:
    """Public single-post shape — markdown source plus sanitized HTML."""
    data = post_summary(record)
    body = record.get("body") or ""
    data["body"] = body
    data["html"] = render_markdown(body)
    return data


async def list_published(
    client: PocketBaseClient,
    *,
    page: int = 1,
    per_page: int = 20,
) -> Dict[str, Any]:
    payload = await client.list_records(
        POSTS_COLLECTION_NAME,
        page=page,
        per_page=per_page,
        sort="-published_at,-created",
        filter=POSTS_LIST_RULE,
    )
    raw = payload.get("items", []) if isinstance(payload, dict) else []
    items = [post_summary(i) for i in raw if i.get("status") == "published"]
    return {
        "items": items,
        "page": payload.get("page", page),
        "perPage": payload.get("perPage", per_page),
        "totalItems": payload.get("totalItems", len(items)),
        "totalPages": payload.get("totalPages", 1),
    }


async def get_published(client: PocketBaseClient, slug: str) -> Optional[Dict[str, Any]]:
    payload = await client.list_records(
        POSTS_COLLECTION_NAME,
        page=1,
        per_page=1,
        filter=f'slug = "{_esc_filter(slug)}" && {POSTS_LIST_RULE}',
    )
    raw = payload.get("items", []) if isinstance(payload, dict) else []
    if not raw or raw[0].get("status") != "published":
        return None
    return post_full(raw[0])
