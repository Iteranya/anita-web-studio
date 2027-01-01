"""
Media storage on PocketBase (single shared client, no local duplicates).

Images are processed in RAM and pushed to the reserved ``media`` collection.
Filenames on disk are opaque (uuid hex); the original name is kept as metadata.
"""

import io
import logging
import os
import uuid
from typing import Any, Dict, List, Optional

from PIL import Image

from services.pocketbase import (
    PocketBaseClient,
    PocketBaseNotConfigured,
)

logger = logging.getLogger("MediaService")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEDIA_DIR = os.path.join(BASE_DIR, "uploads", "media")

MEDIA_COLLECTION_NAME = "media"
MAX_MEDIA_BYTES = 10 * 1024 * 1024  # 10 MB upload cap (pre-processing)
MAX_IMAGE_PIXELS = 50_000_000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

# PocketBase v0.40 field schema is flat (no nested "options" wrapper).
MEDIA_COLLECTION_FIELDS: List[Dict[str, Any]] = [
    {"name": "filename", "type": "text", "required": True},
    {"name": "original_name", "type": "text"},
    {"name": "friendly_name", "type": "text"},
    {"name": "description", "type": "text"},
    {"name": "size", "type": "number"},
    {"name": "format", "type": "text"},
    {"name": "file", "type": "file", "maxSelect": 1, "maxSize": 20 * 1024 * 1024},
    {"name": "created", "type": "autodate", "onCreate": True, "onUpdate": False},
    {"name": "updated", "type": "autodate", "onCreate": True, "onUpdate": True},
]


class MediaServiceError(Exception):
    pass


class ImageProcessingError(MediaServiceError):
    pass


async def ensure_media_collection(client: PocketBaseClient) -> Dict[str, Any]:
    """Create the reserved ``media`` collection, or additively repair missing fields.

    Never removes or rewrites fields that already exist (they may have been
    changed in the PocketBase dashboard on purpose).
    """
    collections = await client.list_collections()
    existing = next((c for c in collections if c.get("name") == MEDIA_COLLECTION_NAME), None)

    if existing is None:
        created = await client.create_collection({
            "name": MEDIA_COLLECTION_NAME,
            "type": "base",
            "fields": [dict(f) for f in MEDIA_COLLECTION_FIELDS],
            "listRule": "",
            "viewRule": "",
            "createRule": None,
            "updateRule": None,
            "deleteRule": None,
        })
        logger.info("Created 'media' collection in PocketBase")
        return {"created": True, "added_fields": [], "collection": created}

    existing_fields = existing.get("fields") or []
    have = {f.get("name") for f in existing_fields}
    missing = [dict(f) for f in MEDIA_COLLECTION_FIELDS if f["name"] not in have]
    if not missing:
        return {"created": False, "added_fields": [], "collection": existing}

    merged_fields = [dict(f) for f in existing_fields] + missing
    payload = {
        "name": existing.get("name", MEDIA_COLLECTION_NAME),
        "type": existing.get("type", "base"),
        "fields": merged_fields,
        "indexes": existing.get("indexes", []),
        "listRule": existing.get("listRule"),
        "viewRule": existing.get("viewRule"),
        "createRule": existing.get("createRule"),
        "updateRule": existing.get("updateRule"),
        "deleteRule": existing.get("deleteRule"),
    }
    updated = await client.update_collection(existing.get("id") or existing.get("name"), payload)
    logger.info(
        "Repaired 'media' collection in PocketBase (added: %s)",
        ", ".join(f["name"] for f in missing),
    )
    return {
        "created": False,
        "added_fields": [f["name"] for f in missing],
        "collection": updated,
    }


class MediaService:
    """Thin facade over the shared PocketBase client for media operations."""

    MEDIA_DIR = MEDIA_DIR

    def __init__(self, client: Optional[PocketBaseClient]):
        self.client = client

    def _require_client(self) -> PocketBaseClient:
        if self.client is None:
            raise PocketBaseNotConfigured(
                "PocketBase is not configured (url/admin email/admin password missing)."
            )
        return self.client

    def _record_to_item(self, item: Dict[str, Any]) -> Dict[str, Any]:
        stored = item.get("file", "")
        client = self._require_client()
        return {
            "id": item.get("id", ""),
            "filename": item.get("filename", stored),
            "original_name": item.get("original_name", ""),
            "friendly_name": item.get("friendly_name", ""),
            "description": item.get("description", ""),
            "url": client.file_url(item),
            "size": item.get("size", 0),
            "format": item.get("format", ""),
            "created": item.get("created", ""),
        }

    async def list_files(self) -> List[dict]:
        client = self._require_client()
        items: List[dict] = []
        page = 1
        while True:
            payload = await client.list_records(
                MEDIA_COLLECTION_NAME, page=page, per_page=200, sort="-created"
            )
            batch = payload.get("items", []) if isinstance(payload, dict) else []
            items.extend(self._record_to_item(i) for i in batch)
            total_pages = payload.get("totalPages", 1) if isinstance(payload, dict) else 1
            if page >= total_pages or not batch:
                break
            page += 1
        return items

    async def find_by_filename(self, filename: str) -> Optional[dict]:
        client = self._require_client()
        escaped = filename.replace("\\", "\\\\").replace('"', '\\"')
        payload = await client.list_records(
            MEDIA_COLLECTION_NAME,
            page=1,
            per_page=1,
            filter=f'filename="{escaped}"',
        )
        items = payload.get("items", []) if isinstance(payload, dict) else []
        return self._record_to_item(items[0]) if items else None

    async def delete_file(self, record_id: str) -> None:
        client = self._require_client()
        await client.delete_record(MEDIA_COLLECTION_NAME, record_id)

    async def patch_file(self, record_id: str, updates: dict) -> None:
        client = self._require_client()
        await client.update_record(MEDIA_COLLECTION_NAME, record_id, updates)

    async def process_and_save_image(self, file_contents: bytes, original_filename: str) -> dict:
        """Process an uploaded image entirely in RAM, then push it to PocketBase."""
        client = self._require_client()
        original_filename = os.path.basename(original_filename or "upload")

        if len(file_contents) > MAX_MEDIA_BYTES:
            raise ImageProcessingError(
                f"File is too large (max {MAX_MEDIA_BYTES // (1024 * 1024)} MB)."
            )

        try:
            image = Image.open(io.BytesIO(file_contents))
            image.load()
        except Image.DecompressionBombError as exc:
            raise ImageProcessingError("Image has too many pixels.") from exc
        except Exception as exc:
            raise ImageProcessingError(f"Not a valid image: {exc}") from exc

        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ImageProcessingError("Image has too many pixels.")

        try:
            has_alpha = image.mode in ("RGBA", "P", "LA", "PA") or (
                image.mode == "P" and "transparency" in image.info
            )
            output_io = io.BytesIO()
            if has_alpha:
                image.convert("RGBA").save(output_io, "WEBP", quality=80, method=4)
                best_format = "webp"
                content_type = "image/webp"
            else:
                image.convert("RGB").save(output_io, "JPEG", quality=80, optimize=True)
                best_format = "jpg"
                content_type = "image/jpeg"
        except Exception as exc:
            raise ImageProcessingError(f"Failed to process image: {exc}") from exc

        file_bytes = output_io.getvalue()
        best_size = len(file_bytes)
        final_filename = f"{uuid.uuid4().hex}.{best_format}"

        record = await client.upload_file(
            MEDIA_COLLECTION_NAME,
            filename=final_filename,
            file_bytes=file_bytes,
            content_type=content_type,
            fields={
                "filename": final_filename,
                "original_name": original_filename,
                "size": best_size,
                "format": best_format,
            },
        )

        return {
            "original": original_filename,
            "saved_as": final_filename,
            "url": client.file_url(record),
            "size": best_size,
            "format_chosen": best_format,
            "storage": "pocketbase",
            "record_id": record.get("id"),
        }
