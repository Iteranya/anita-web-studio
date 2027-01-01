# file: src/dependencies.py

from typing import Optional
from fastapi import Depends, HTTPException, status, Cookie
from sqlalchemy.orm import Session
from pydantic import ValidationError

from services.auth import AuthService
from services.users import UserService
from data.database import get_db
from data import schemas
from src.permissions import PERMISSIONS
from src.policy import has_permission


def get_auth_service(db: Session = Depends(get_db)) -> AuthService:
    """Dependency to get an instance of AuthService with a DB session."""
    user_service = UserService(db)
    return AuthService(user_service)


def get_current_user(
    access_token: Optional[str] = Cookie(None),
    auth_service: AuthService = Depends(get_auth_service)
) -> schemas.CurrentUser:
    """
    FastAPI dependency to get the current authenticated user from a cookie.
    Returns a Pydantic model of the user's token data.
    Raises 401 Unauthorized if the user is not authenticated or the token is invalid.
    """
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = auth_service.decode_access_token(access_token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return schemas.CurrentUser(**payload)
    except ValidationError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_permission(permission: str):
    """
    Dependency generator that requires `permission`.

    The permission name must exist in src.permissions.PERMISSIONS — a typo
    raises at import time instead of silently 403-ing forever.
    """
    if permission not in PERMISSIONS:
        raise RuntimeError(f"Unknown permission in dependency: '{permission}'")

    def dependency(
        current_user: schemas.CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db)
    ) -> schemas.CurrentUser:
        user_service = UserService(db)
        user_permissions = user_service.get_user_permissions(current_user.username)

        if has_permission(user_permissions, permission):
            return current_user

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Permission '{permission}' required."
        )

    return dependency


def optional_user(
    access_token: Optional[str] = Cookie(None),
    auth_service: AuthService = Depends(get_auth_service)
) -> Optional[schemas.CurrentUser]:
    """
    FastAPI dependency that provides the user model if authenticated,
    but does not raise an error if not. Returns None for anonymous users
    or if the token is invalid.
    """
    if not access_token:
        return None

    payload = auth_service.decode_access_token(access_token)
    if not payload:
        return None

    try:
        return schemas.CurrentUser(**payload)
    except ValidationError:
        return None


# ------------------------------------------------------------------
# Registry-mapped dependencies (names come from src/permissions.py)
# ------------------------------------------------------------------

require_admin = require_permission("*")

# Pages
page_create = require_permission("page:create")
page_read = require_permission("page:read")
page_update = require_permission("page:update")
page_delete = require_permission("page:delete")

# HTML page capability (pages are HTML-only since Phase 1B)
html_create = require_permission("html:create")
html_read = require_permission("html:read")
html_update = require_permission("html:update")
html_delete = require_permission("html:delete")

# Media
media_read = require_permission("media:read")
media_create = require_permission("media:create")
media_update = require_permission("media:update")
media_delete = require_permission("media:delete")

# Posts (PocketBase-backed)
post_read = require_permission("post:read")
post_create = require_permission("post:create")
post_update = require_permission("post:update")
post_delete = require_permission("post:delete")

# Legacy /file/ uploads
file_read = require_permission("file:read")
file_create = require_permission("file:create")
file_delete = require_permission("file:delete")

# Config
config_read = require_permission("config:read")
config_update = require_permission("config:update")

# Users & roles
user_read = require_permission("user:read")
user_create = require_permission("user:create")
user_update = require_permission("user:update")
user_delete = require_permission("user:delete")
role_read = require_permission("role:read")
role_write = require_permission("role:write")

# PocketBase
pb_access = require_permission("pb:access")
pb_schema = require_permission("pb:schema")
