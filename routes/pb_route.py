"""
PocketBase integration routes.

- ``router``      (/pb/*)      — runtime management (status/test/download/reveal/reset/restart)
- ``data_router`` (/api/pb/*)  — scoped, authenticated data API (records CRUD)
- ``public_router``           — anonymous pass-through ``/pb-public/*`` (optional, off by default)

The PocketBase superuser token never leaves the server except through the
explicit, audited ``/pb/reveal-credentials`` call.
"""

import re
from typing import Any, Dict, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from data.database import get_db
from data.schemas import CurrentUser
from services import pb_runtime
from services.config import ConfigService
from services.pocketbase import (
    PocketBaseAuthError,
    PocketBaseError,
    PocketBaseNotConfigured,
    PocketBaseNotFound,
    PocketBaseUnreachable,
    get_client_for_settings,
)
from src.audit import logger
from src.dependencies import pb_access, require_admin

router = APIRouter(prefix="/api/pb", tags=["PocketBase Management"])
data_router = APIRouter(prefix="/api/pb", tags=["PocketBase Data"])
public_router = APIRouter(tags=["PocketBase Public"])

COLLECTION_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")


def _settings(db: Session) -> Dict[str, Any]:
    return ConfigService(db).get_all_settings()


def _resolve_collection(collection: str, settings: Dict[str, Any]) -> str:
    """Guard collection names: no system (_*) collections, optional allowlist."""
    if not COLLECTION_NAME_RE.match(collection or "") or collection.startswith("_"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Collection not found")
    allowlist = settings.get("pb_allowed_collections") or []
    if allowlist and collection not in allowlist:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Collection not found")
    return collection


def _client(settings: Dict[str, Any]):
    try:
        return get_client_for_settings(settings)
    except PocketBaseNotConfigured as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))


def _map_error(exc: PocketBaseError) -> HTTPException:
    if isinstance(exc, PocketBaseNotFound):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, (PocketBaseUnreachable, PocketBaseNotConfigured)):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    if isinstance(exc, PocketBaseAuthError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"PocketBase auth failed: {exc}")
    if exc.status in (400, 422):
        # Validation errors: pass PB's field-keyed data through so the UI can show them.
        return HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": exc.message, "fields": exc.data},
        )
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


# ═══ MANAGEMENT ROUTES (/pb/*, wildcard-admin) ═══

@router.get("/status")
async def pb_status(
    user: CurrentUser = Depends(pb_access),
    db: Session = Depends(get_db),
):
    return await pb_runtime.status(db)


@router.post("/test")
async def pb_test(
    user: CurrentUser = Depends(pb_access),
    db: Session = Depends(get_db),
):
    settings = _settings(db)
    try:
        client = get_client_for_settings(settings)
    except PocketBaseNotConfigured as exc:
        return {"ok": False, "error": str(exc)}
    try:
        health = await client.health()
        await client.check_auth()
        collections = await client.list_collections()
        return {"ok": True, "health": health, "collections": len(collections)}
    except PocketBaseError as exc:
        return {"ok": False, "error": str(exc)}


@router.post("/download")
async def pb_download(
    user: CurrentUser = Depends(require_admin),
):
    try:
        return await pb_runtime.download_binary()
    except pb_runtime.PocketBaseRuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.post("/restart")
async def pb_restart(
    user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    settings = _settings(db)
    if (settings.get("pb_mode") or "managed") != "managed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Restart is only available in managed mode.")
    try:
        return await pb_runtime.restart_managed(db)
    except pb_runtime.PocketBaseRuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.post("/reveal-credentials")
def pb_reveal_credentials(
    user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    settings = _settings(db)
    email = (settings.get("pb_admin_email") or "").strip()
    password = settings.get("pb_admin_password") or ""
    if not email or not password:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No PocketBase credentials configured.")
    logger.warn(f"PocketBase credentials revealed by '{user.username}'")
    return {"email": email, "password": password}


@router.post("/reset-credentials")
async def pb_reset_credentials(
    user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return await pb_runtime.reset_credentials(db)
    except pb_runtime.PocketBaseRuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


# ═══ SCOPED DATA API (/api/pb/*, pb:access) ═══

@data_router.get("/collections")
async def pb_list_collections(
    user: CurrentUser = Depends(pb_access),
    db: Session = Depends(get_db),
):
    settings = _settings(db)
    client = _client(settings)
    try:
        items = await client.list_collections()
    except PocketBaseError as exc:
        raise _map_error(exc)
    allowlist = settings.get("pb_allowed_collections") or []
    if allowlist:
        items = [c for c in items if c.get("name") in allowlist]
    else:
        items = [c for c in items if not str(c.get("name", "")).startswith("_")]
    return {"items": items}


@data_router.get("/collections/{collection}/records")
async def pb_list_records(
    collection: str,
    page: int = Query(1, ge=1),
    per_page: int = Query(30, ge=1, le=500, alias="perPage"),
    sort: Optional[str] = None,
    filter: Optional[str] = None,
    expand: Optional[str] = None,
    user: CurrentUser = Depends(pb_access),
    db: Session = Depends(get_db),
):
    settings = _settings(db)
    name = _resolve_collection(collection, settings)
    client = _client(settings)
    try:
        return await client.list_records(
            name, page=page, per_page=per_page, sort=sort, filter=filter, expand=expand
        )
    except PocketBaseError as exc:
        raise _map_error(exc)


@data_router.post("/collections/{collection}/records")
async def pb_create_record(
    collection: str,
    request: Request,
    user: CurrentUser = Depends(pb_access),
    db: Session = Depends(get_db),
):
    settings = _settings(db)
    name = _resolve_collection(collection, settings)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON body")
    if not isinstance(body, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Body must be a JSON object")
    client = _client(settings)
    try:
        return await client.create_record(name, body)
    except PocketBaseError as exc:
        raise _map_error(exc)


@data_router.get("/collections/{collection}/records/{record_id}")
async def pb_get_record(
    collection: str,
    record_id: str,
    user: CurrentUser = Depends(pb_access),
    db: Session = Depends(get_db),
):
    settings = _settings(db)
    name = _resolve_collection(collection, settings)
    client = _client(settings)
    try:
        return await client.get_record(name, record_id)
    except PocketBaseError as exc:
        raise _map_error(exc)


@data_router.patch("/collections/{collection}/records/{record_id}")
async def pb_update_record(
    collection: str,
    record_id: str,
    request: Request,
    user: CurrentUser = Depends(pb_access),
    db: Session = Depends(get_db),
):
    settings = _settings(db)
    name = _resolve_collection(collection, settings)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON body")
    if not isinstance(body, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Body must be a JSON object")
    client = _client(settings)
    try:
        return await client.update_record(name, record_id, body)
    except PocketBaseError as exc:
        raise _map_error(exc)


@data_router.put("/collections/{collection}/records/{record_id}", include_in_schema=False)
async def pb_update_record_put(
    collection: str,
    record_id: str,
    request: Request,
    user: CurrentUser = Depends(pb_access),
    db: Session = Depends(get_db),
):
    """PUT is accepted as an alias for PATCH."""
    return await pb_update_record(collection, record_id, request, user, db)


@data_router.delete("/collections/{collection}/records/{record_id}")
async def pb_delete_record(
    collection: str,
    record_id: str,
    user: CurrentUser = Depends(pb_access),
    db: Session = Depends(get_db),
):
    settings = _settings(db)
    name = _resolve_collection(collection, settings)
    client = _client(settings)
    try:
        return await client.delete_record(name, record_id)
    except PocketBaseError as exc:
        raise _map_error(exc)


# ═══ PUBLIC PASS-THROUGH (off by default; no CSRF, no service token) ═══

_HOP_BY_HOP = {
    "host", "content-length", "connection", "transfer-encoding",
    "cookie", "accept-encoding", "keep-alive", "proxy-authorization",
    "te", "trailer", "upgrade",
}


async def _forward_public(request: Request, target_url: str) -> Response:
    """Forward an anonymous request to PocketBase. Overridable in tests."""
    body = await request.body()
    headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in _HOP_BY_HOP
    }
    query = request.url.query
    url = target_url + (f"?{query}" if query and "?" not in target_url else "")
    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as http:
            resp = await http.request(request.method, url, content=body, headers=headers)
    except httpx.HTTPError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PocketBase is unreachable.")
    resp_headers = {
        k: v for k, v in resp.headers.items()
        if k.lower() not in ("content-encoding", "content-length", "transfer-encoding", "connection")
    }
    return Response(content=resp.content, status_code=resp.status_code, headers=resp_headers)


@public_router.api_route(
    "/pb-public/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    include_in_schema=False,
)
async def pb_public_proxy(
    path: str,
    request: Request,
    db: Session = Depends(get_db),
):
    settings = _settings(db)
    if not settings.get("pb_public_proxy", False):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    # Only PocketBase's /api/* is proxied — never /_/ (the dashboard).
    segments = path.split("/")
    if not path.startswith("api/") or any(seg == ".." for seg in segments) or "\\" in path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    pb_url = (settings.get("pb_url") or "").strip().rstrip("/")
    if not pb_url:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="PocketBase is not configured.")
    return await _forward_public(request, f"{pb_url}/{path}")
