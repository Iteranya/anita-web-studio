"""
Headless blog API.

- GET  /api/posts             — published posts (no body)
- GET  /api/posts/{slug}      — one published post (markdown body + sanitized html)
- POST /api/markdown/preview  — render+sanitize markdown for the Studio editor

Posts live in the reserved PocketBase ``posts`` collection (see services/posts.py).
Drafts are never exposed here.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from data.database import get_db
from data.schemas import CurrentUser
from services import posts as posts_service
from services.config import ConfigService
from services.pocketbase import (
    PocketBaseError,
    PocketBaseNotConfigured,
    PocketBaseNotFound,
    PocketBaseUnreachable,
    get_client_for_settings,
)
from services.users import UserService
from src.dependencies import get_current_user, post_create, post_delete, post_read, post_update
from src.policy import has_permission

router = APIRouter(tags=["Posts"])

MAX_PREVIEW_CHARS = 200_000

POST_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
WRITABLE_POST_FIELDS = ("title", "slug", "excerpt", "body", "cover", "status", "published_at", "author", "tags")
STRING_POST_FIELDS = ("title", "slug", "excerpt", "body", "cover", "status", "published_at", "author")


def _sanitize_post_payload(body: Any, *, partial: bool) -> Dict[str, Any]:
    """Whitelist + validate post fields for create/patch. Raises HTTP 400."""
    if not isinstance(body, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Body must be a JSON object.")

    out: Dict[str, Any] = {k: body[k] for k in WRITABLE_POST_FIELDS if k in body}

    for key in STRING_POST_FIELDS:
        if key in out and out[key] is not None and not isinstance(out[key], str):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Field '{key}' must be a string.")

    if "status" in out and out["status"] not in ("draft", "published"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Field 'status' must be 'draft' or 'published'.")

    if "slug" in out:
        slug = (out["slug"] or "").strip()
        if slug and not POST_SLUG_RE.match(slug):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail="Slug must be lowercase letters, digits and dashes.")
        out["slug"] = slug

    if "title" in out:
        out["title"] = (out["title"] or "").strip()

    if "tags" in out:
        tags = out["tags"]
        if tags is None:
            tags = []
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Field 'tags' must be a list of strings.")
        out["tags"] = list(dict.fromkeys(t.strip() for t in tags if t.strip()))

    if not partial:
        if not out.get("title"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Title is required.")
        if not out.get("slug"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Slug is required.")
        out.setdefault("status", "draft")
        out.setdefault("tags", [])
    elif "title" in out and not out["title"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Title cannot be empty.")

    if out.get("status") == "published" and not out.get("published_at"):
        out["published_at"] = datetime.now(timezone.utc).isoformat()

    return out


def _client(db: Session):
    settings = ConfigService(db).get_all_settings()
    try:
        return get_client_for_settings(settings)
    except PocketBaseNotConfigured as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))


def _map_error(exc: PocketBaseError) -> HTTPException:
    if isinstance(exc, PocketBaseNotFound):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, (PocketBaseUnreachable, PocketBaseNotConfigured)):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


async def _read_json(request: Request) -> Any:
    try:
        return await request.json()
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON body")


@router.get("/api/posts")
async def list_posts(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100, alias="perPage"),
    db: Session = Depends(get_db),
):
    """Published posts, newest first (metadata only, no body)."""
    client = _client(db)
    try:
        return await posts_service.list_published(client, page=page, per_page=per_page)
    except PocketBaseError as exc:
        raise _map_error(exc)


# ── Studio management API (post:* permissions, includes drafts) ──────
# NOTE: /api/posts/manage must be declared BEFORE /api/posts/{slug}.

@router.get("/api/posts/manage")
async def manage_list_posts(
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200, alias="perPage"),
    user: CurrentUser = Depends(post_read),
    db: Session = Depends(get_db),
):
    """All posts (drafts included) for the Studio Posts view."""
    client = _client(db)
    flt = None
    if status_filter in ("draft", "published"):
        flt = f'status = "{status_filter}"'
    try:
        payload = await client.list_records(
            posts_service.POSTS_COLLECTION_NAME,
            page=page, per_page=per_page, sort="-updated", filter=flt,
        )
    except PocketBaseError as exc:
        raise _map_error(exc)
    raw = payload.get("items", []) if isinstance(payload, dict) else []
    items = [posts_service.post_summary(r) for r in raw]
    return {
        "items": items,
        "page": payload.get("page", page),
        "perPage": payload.get("perPage", per_page),
        "totalItems": payload.get("totalItems", len(items)),
        "totalPages": payload.get("totalPages", 1),
    }


@router.post("/api/posts/manage")
async def manage_create_post(
    request: Request,
    user: CurrentUser = Depends(post_create),
    db: Session = Depends(get_db),
):
    data = _sanitize_post_payload(await _read_json(request), partial=False)
    client = _client(db)
    try:
        created = await client.create_record(posts_service.POSTS_COLLECTION_NAME, data)
    except PocketBaseError as exc:
        raise _map_error(exc)
    return posts_service.post_full(created)


@router.get("/api/posts/manage/{record_id}")
async def manage_get_post(
    record_id: str,
    user: CurrentUser = Depends(post_read),
    db: Session = Depends(get_db),
):
    client = _client(db)
    try:
        record = await client.get_record(posts_service.POSTS_COLLECTION_NAME, record_id)
    except PocketBaseError as exc:
        raise _map_error(exc)
    return posts_service.post_full(record)


@router.patch("/api/posts/manage/{record_id}")
async def manage_update_post(
    record_id: str,
    request: Request,
    user: CurrentUser = Depends(post_update),
    db: Session = Depends(get_db),
):
    data = _sanitize_post_payload(await _read_json(request), partial=True)
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to update.")
    client = _client(db)
    try:
        updated = await client.update_record(posts_service.POSTS_COLLECTION_NAME, record_id, data)
    except PocketBaseError as exc:
        raise _map_error(exc)
    return posts_service.post_full(updated)


@router.delete("/api/posts/manage/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
async def manage_delete_post(
    record_id: str,
    user: CurrentUser = Depends(post_delete),
    db: Session = Depends(get_db),
):
    client = _client(db)
    try:
        await client.delete_record(posts_service.POSTS_COLLECTION_NAME, record_id)
    except PocketBaseError as exc:
        raise _map_error(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/api/posts/{slug}")
async def get_post(slug: str, db: Session = Depends(get_db)):
    """One published post: markdown ``body`` plus sanitized rendered ``html``."""
    client = _client(db)
    try:
        post = await posts_service.get_published(client, slug)
    except PocketBaseError as exc:
        raise _map_error(exc)
    if not post:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")
    return post


@router.post("/api/markdown/preview")
async def markdown_preview(
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Render+sanitize markdown for the Studio editor preview."""
    permissions = UserService(db).get_user_permissions(user.username)
    if not any(has_permission(permissions, p) for p in ("post:create", "post:update", "post:read")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed to preview posts.")

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON body")
    if not isinstance(body, dict) or not isinstance(body.get("markdown"), str):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Body must be {\"markdown\": \"...\"}")
    source: str = body["markdown"]
    if len(source) > MAX_PREVIEW_CHARS:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            detail=f"Markdown is too large (max {MAX_PREVIEW_CHARS} chars).")

    return {"html": posts_service.render_markdown(source)}
