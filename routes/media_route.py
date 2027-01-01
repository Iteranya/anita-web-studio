# file: routes/media_route.py

import os
from typing import List
from fastapi import APIRouter, Depends, Request, UploadFile, File, HTTPException, status
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session
import httpx

from data.database import get_db
from data.schemas import CurrentUser, sanitize_text
from services.config import ConfigService
from services.media import MediaService, ImageProcessingError, MAX_MEDIA_BYTES
from services.pocketbase import (
    PocketBaseError,
    PocketBaseNotConfigured,
    PocketBaseNotFound,
    PocketBaseUnreachable,
    get_client_for_settings,
)
from src.dependencies import media_read, media_create, media_update, media_delete

router = APIRouter(prefix="/api/media", tags=["Media"])
public_router = APIRouter(prefix="/media", tags=["Media Public"])


# ═══ DEPENDENCIES ═══

def get_media_service(db: Session = Depends(get_db)) -> MediaService:
    """Build a MediaService over the shared PocketBase client from current settings."""
    settings = ConfigService(db).get_all_settings()
    try:
        client = get_client_for_settings(settings)
    except PocketBaseNotConfigured:
        client = None
    return MediaService(client)


def _pb_http_error(exc: PocketBaseError) -> HTTPException:
    if isinstance(exc, PocketBaseNotFound):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, (PocketBaseUnreachable, PocketBaseNotConfigured)):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


# ═══ ROUTES ═══

@router.get("/")
async def list_images(
    user: CurrentUser = Depends(media_read),
    media_svc: MediaService = Depends(get_media_service),
):
    """List all available media files."""
    try:
        items = await media_svc.list_files()
    except PocketBaseError as exc:
        raise _pb_http_error(exc)
    # The admin UI loads thumbnails from the same origin: never point the
    # browser at the internal PocketBase URL (triggers browser local-network
    # permission prompts, and 127.0.0.1 is unreachable on a real deployment).
    for item in items:
        filename = item.get("filename")
        if filename:
            item["url"] = f"/media/{filename}"
    return items


async def _fetch_upstream_media(url: str):
    """Fetch a PocketBase file server-side so /media/* stays same-origin for browsers."""
    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as http:
            resp = await http.get(url)
    except httpx.HTTPError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="PocketBase media storage is unreachable.")
    if resp.status_code == 404:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media file not found.")
    if resp.status_code >= 400:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="PocketBase media storage returned an error.")
    return resp.content, resp.headers.get("content-type") or "application/octet-stream"


@public_router.get("/{filename}")
async def get_media(
    filename: str,
    media_svc: MediaService = Depends(get_media_service),
):
    """Serve a legacy local media file, or proxy its PocketBase copy (same-origin)."""
    if filename != os.path.basename(filename) or filename in (".", ".."):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename.")

    # 1. Legacy local file
    local_path = os.path.join(media_svc.MEDIA_DIR, filename)
    if os.path.isfile(local_path):
        return FileResponse(local_path, headers={"X-Content-Type-Options": "nosniff"})

    # 2. PocketBase lookup (filtered query, not a full scan) — proxied through Anita
    if media_svc.client is not None:
        try:
            item = await media_svc.find_by_filename(filename)
        except PocketBaseError as exc:
            raise _pb_http_error(exc)
        if item and item.get("url"):
            content, media_type = await _fetch_upstream_media(item["url"])
            return Response(content=content, media_type=media_type, headers={
                "Cache-Control": "public, max-age=300, must-revalidate",
                "X-Content-Type-Options": "nosniff",
            })

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"File '{filename}' not found.",
    )


@router.post("/")
async def upload_media(
    files: List[UploadFile] = File(...),
    user: CurrentUser = Depends(media_create),
    media_svc: MediaService = Depends(get_media_service),
):
    """Upload one or more files."""
    reports = []

    for file in files:
        report_data = {"original": os.path.basename(file.filename or "upload")}
        try:
            contents = await file.read(MAX_MEDIA_BYTES + 1)
            if not contents:
                raise ValueError("Uploaded file is empty.")
            if len(contents) > MAX_MEDIA_BYTES:
                raise ImageProcessingError(
                    f"File is too large (max {MAX_MEDIA_BYTES // (1024 * 1024)} MB)."
                )

            processed_data = await media_svc.process_and_save_image(contents, file.filename)
            report_data.update(processed_data)
            if processed_data.get("saved_as"):
                report_data["url"] = f"/media/{processed_data['saved_as']}"

        except (ImageProcessingError, ValueError) as e:
            report_data["error"] = str(e)
        except PocketBaseError as e:
            report_data["error"] = str(e)
        except Exception as e:
            report_data["error"] = f"Unexpected: {e}"

        reports.append(report_data)

    return {"status": "completed", "total": len(files), "files": reports}


@router.delete("/{identifier}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_media(
    identifier: str,
    user: CurrentUser = Depends(media_delete),
    media_svc: MediaService = Depends(get_media_service),
):
    """Delete a media file by record ID."""
    try:
        await media_svc.delete_file(identifier)
    except PocketBaseError as exc:
        raise _pb_http_error(exc)


@router.patch("/{record_id}")
async def update_media_metadata(
    record_id: str,
    request: Request,
    user: CurrentUser = Depends(media_update),
    media_svc: MediaService = Depends(get_media_service),
):
    """Update sanitized metadata on a media record."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object")

    patch_data = {}
    if "friendly_name" in body:
        patch_data["friendly_name"] = sanitize_text(str(body["friendly_name"] or ""))
    if "description" in body:
        patch_data["description"] = sanitize_text(str(body["description"] or ""))

    if not patch_data:
        raise HTTPException(status_code=400, detail="Nothing to update")

    try:
        await media_svc.patch_file(record_id, patch_data)
    except PocketBaseError as exc:
        raise _pb_http_error(exc)
    return {"status": "ok"}
