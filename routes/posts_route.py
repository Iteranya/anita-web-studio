"""
Headless blog API.

- GET  /api/posts             — published posts (no body)
- GET  /api/posts/{slug}      — one published post (markdown body + sanitized html)
- POST /api/markdown/preview  — render+sanitize markdown for the Studio editor

Posts live in the reserved PocketBase ``posts`` collection (see services/posts.py).
Drafts are never exposed here.
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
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
from src.dependencies import get_current_user
from src.policy import has_permission

router = APIRouter(tags=["Posts"])

MAX_PREVIEW_CHARS = 200_000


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
