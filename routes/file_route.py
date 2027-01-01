# routes/file_route.py

import mimetypes
import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from data.database import get_db
from data.schemas import CurrentUser
from services.users import UserService
from src.audit import logger
from src.dependencies import file_create, file_delete, optional_user

router = APIRouter(prefix="/api/files", tags=["Files"])
public_router = APIRouter(prefix="/file", tags=["File Public"])

BASE_DIR = Path(__file__).resolve().parent.parent
FILE_DIR = BASE_DIR / "uploads" / "file"
FILE_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf", ".txt"}
PUBLIC_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

# Make sure common web formats resolve to correct MIME types on every OS
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/jpeg", ".jpg")


def get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(db)


def _safe_filename(filename: str) -> str:
    """Accept a bare basename only. Rejects traversal, separators, dotfiles and NUL."""
    if not filename or filename in (".", ".."):
        raise HTTPException(status_code=400, detail="Invalid filename")
    if filename != os.path.basename(filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    if any(ch in filename for ch in ("/", "\\", "\x00")):
        raise HTTPException(status_code=400, detail="Invalid filename")
    if filename.startswith("."):
        raise HTTPException(status_code=400, detail="Invalid filename")
    return filename


def _resolve_file(filename: str) -> Path:
    name = _safe_filename(filename)
    path = (FILE_DIR / name).resolve()
    if not path.is_relative_to(FILE_DIR.resolve()):
        raise HTTPException(status_code=400, detail="Invalid filename")
    return path


@public_router.get("/{filename}", response_class=FileResponse)
async def get_file(
    filename: str,
    user_service: UserService = Depends(get_user_service),
    user: Optional[CurrentUser] = Depends(optional_user),
):
    """Images are public by default (they are meant to be embedded).
    Non-image files require the `file:read` permission."""
    path = _resolve_file(filename)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    if path.suffix.lower() not in PUBLIC_IMAGE_EXTENSIONS:
        permissions = user_service.get_user_permissions(user.username) if user else []
        if "*" not in permissions and "file:read" not in permissions:
            raise HTTPException(status_code=404, detail="File not found")

    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(
        path=path,
        media_type=media_type,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.post("/")
async def upload_file(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(file_create),
):
    filename = _safe_filename(file.filename or "")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"File type '{ext or '?'}' is not allowed.")

    contents = await file.read(MAX_FILE_BYTES + 1)
    if len(contents) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the 5 MB limit.")
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    path = _resolve_file(filename)
    path.write_bytes(contents)
    logger.info(f"User '{user.username}' uploaded file '{filename}' ({len(contents)} bytes)")
    return {"status": "success", "filename": filename}


@router.delete("/{filename}")
async def delete_file(
    filename: str,
    user: CurrentUser = Depends(file_delete),
):
    path = _resolve_file(filename)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    path.unlink()
    logger.info(f"User '{user.username}' deleted file '{filename}'")
    return {"status": "deleted", "filename": filename}
