"""
Schema management routes for PocketBase collections (PB v0.40.6).

- GET  /api/pb/meta                       — field types + rule presets (builder metadata)
- POST /api/pb/collections                — create collection (pb:schema)
- GET  /api/pb/collections/{name}         — collection detail (pb:access)
- PATCH /api/pb/collections/{name}        — additive merge update (pb:schema)
- DELETE /api/pb/collections/{name}       — delete (pb:schema; `media` needs ?force=1)

PocketBase itself validates rule expressions against the schema; its 400 errors
(field-keyed under `data`) are passed through as {"message", "fields"}.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from data.database import get_db
from data.schemas import CurrentUser
from services import pb_schema
from services.config import ConfigService
from services.pocketbase import (
    PocketBaseError,
    PocketBaseNotConfigured,
    PocketBaseNotFound,
    PocketBaseUnreachable,
    get_client_for_settings,
)
from src.dependencies import pb_access
from src.dependencies import pb_schema as require_pb_schema

router = APIRouter(prefix="/api/pb", tags=["PocketBase Schema"])


def _settings(db: Session) -> Dict[str, Any]:
    return ConfigService(db).get_all_settings()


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
    if exc.status in (400, 422):
        return HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": exc.message, "fields": exc.data},
        )
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


async def _read_json(request: Request) -> Dict[str, Any]:
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object")
    return body


def _guard_name(name: str) -> None:
    if not pb_schema.NAME_RE.match(name or "") or name.startswith("_"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Collection not found")


@router.get("/meta")
async def pb_schema_meta(user: CurrentUser = Depends(pb_access)):
    """Field types + rule presets for the collection builder (single source of truth)."""
    return pb_schema.schema_meta()


@router.post("/collections")
async def create_collection(
    request: Request,
    user: CurrentUser = Depends(require_pb_schema),
    db: Session = Depends(get_db),
):
    body = await _read_json(request)
    client = _client(_settings(db))
    try:
        live = await client.list_collections()
    except PocketBaseError as exc:
        raise _map_error(exc)
    try:
        payload = pb_schema.build_create_payload(body, live)
    except pb_schema.SchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    try:
        return await client.create_collection(payload)
    except PocketBaseError as exc:
        raise _map_error(exc)


@router.get("/collections/{name}")
async def get_collection_detail(
    name: str,
    user: CurrentUser = Depends(pb_access),
    db: Session = Depends(get_db),
):
    _guard_name(name)
    client = _client(_settings(db))
    try:
        return await client.get_collection(name)
    except PocketBaseError as exc:
        raise _map_error(exc)


@router.patch("/collections/{name}")
async def update_collection(
    name: str,
    request: Request,
    user: CurrentUser = Depends(require_pb_schema),
    db: Session = Depends(get_db),
):
    _guard_name(name)
    body = await _read_json(request)
    client = _client(_settings(db))
    try:
        live = await client.list_collections()
    except PocketBaseError as exc:
        raise _map_error(exc)

    existing = next((c for c in live if c.get("name") == name), None)
    if existing is None:
        raise HTTPException(status_code=404, detail="Collection not found")

    try:
        payload = pb_schema.build_update_payload(body, existing, live)
    except pb_schema.SchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if not payload:
        return existing
    try:
        return await client.update_collection(existing.get("id") or name, payload)
    except PocketBaseError as exc:
        raise _map_error(exc)


@router.delete("/collections/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_collection(
    name: str,
    force: bool = Query(False),
    user: CurrentUser = Depends(require_pb_schema),
    db: Session = Depends(get_db),
):
    try:
        pb_schema.validate_collection_name(name, allow_reserved=force)
    except pb_schema.SchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    client = _client(_settings(db))
    try:
        await client.delete_collection(name)
    except PocketBaseError as exc:
        raise _map_error(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
