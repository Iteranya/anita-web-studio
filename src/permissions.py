# src/permissions.py
"""
Canonical permission registry — the single source of truth for permission strings.

Anita's model is RBAC (role -> permission names) + ABAC (labels on pages: any:*,
{role}:*, sys:*).  Every permission that can be granted to a role must exist
here; `require_permission()` refuses to import an unknown name, and role saves
are validated against this registry.

Removed with the Markdown/blog detach (Phase 1B): markdown:*, collection:*, submission:*.
Posts (`post:*`) are PocketBase-backed blog articles served headlessly at /api/posts.
"""

from typing import Iterable, List

PERMISSIONS = {
    "*": "Superadmin — every permission on every object",

    # Pages (object-level labels still apply unless granted via page:* overrides)
    "page:create": "Create pages",
    "page:read": "Read any page (bypasses labels)",
    "page:update": "Update any page",
    "page:delete": "Delete any page",

    # HTML page content capability
    "html:create": "Create HTML pages",
    "html:read": "Read HTML page content",
    "html:update": "Edit HTML page content",
    "html:delete": "Delete HTML pages",

    # CSS asset pages (served at /css/{slug})
    "css:create": "Create CSS pages",
    "css:read": "Read CSS page content",
    "css:update": "Edit CSS page content",
    "css:delete": "Delete CSS pages",

    # JS asset pages (served at /js/{slug})
    "js:create": "Create JS pages",
    "js:read": "Read JS page content",
    "js:update": "Edit JS page content",
    "js:delete": "Delete JS pages",

    # Media (PocketBase-backed)
    "media:read": "List and inspect media",
    "media:create": "Upload media",
    "media:update": "Edit media metadata",
    "media:delete": "Delete media",

    # Posts (PocketBase-backed blog articles, headless API at /api/posts)
    "post:read": "List and read posts",
    "post:create": "Create posts",
    "post:update": "Edit posts",
    "post:delete": "Delete posts",

    # Legacy /file/ uploads
    "file:read": "Read non-image files",
    "file:create": "Upload files",
    "file:delete": "Delete files",

    # System configuration (secrets are masked on read)
    "config:read": "View system configuration",
    "config:update": "Change system configuration",

    # Users & roles
    "user:read": "List users",
    "user:create": "Create users",
    "user:update": "Edit users",
    "user:delete": "Delete users",
    "role:read": "List roles",
    "role:write": "Create, edit and delete roles",

    # PocketBase
    "pb:access": "Use the PocketBase API proxy",
    "pb:schema": "Create/edit PocketBase collections and presets",
}

# Legacy names accepted on read/save and mapped to their canonical form.
ALIASES = {
    "media:upload": "media:create",
}


def normalize_permissions(permissions: Iterable[str]) -> List[str]:
    """Expand aliases and drop duplicates, preserving order."""
    out: List[str] = []
    for permission in permissions or []:
        canonical = ALIASES.get(permission, permission)
        if canonical not in out:
            out.append(canonical)
    return out


def validate_permissions(permissions: Iterable[str]) -> List[str]:
    """Normalize and ensure every name exists in the registry. Raises ValueError."""
    normalized = normalize_permissions(permissions)
    unknown = [p for p in normalized if p not in PERMISSIONS]
    if unknown:
        raise ValueError("Unknown permission(s): " + ", ".join(unknown))
    return normalized
