# src/policy.py
"""
Access policy layer — one place for "can this user do this to this thing?".

Model: RBAC (roles -> permission names, see src/permissions.py) + ABAC
(labels on pages: any:*, {role}:*, sys:*).

Permission helpers:
  has_permission(perms, action)                       plain permission check
  can_read_page(user, perms, page)                    visibility rule
  can_access_page(user, perms, verb, page)            object-level read/update/delete
  has_page_type_permission(perms, type, verb)         page-type capability (html:*)
  can_edit_page / can_delete_page                     combined checks
  can_manage_sys_labels(perms)                        wildcard only
  filter_readable_pages(user, perms, pages)           list helper

Label grammar (strict):
  - chars: a-z 0-9 _ : -  (spaces become _, input lowercased)
  - sys:<name>   only {home, head}
  - any:<verb>   only {read, update}
  - <role>:<verb> where verb in {read, update, delete, create} -> <role> must exist
  - main:<group> allowed; free labels allowed
"""

import re
from typing import Iterable, List, Optional, Set

from src.permissions import normalize_permissions

SYS_PREFIX = "sys:"
ANY_PREFIX = "any:"
MAIN_PREFIX = "main:"

SYS_LABEL_NAMES = {"home", "head"}
ANY_VERBS = {"read", "update"}
ROLE_VERBS = {"read", "update", "delete", "create"}

LABEL_RE = re.compile(r"^[a-z0-9][a-z0-9_:-]*$")


# ------------------------------------------------------------------
# Labels
# ------------------------------------------------------------------

def label_names(obj) -> Set[str]:
    """Extract label names from an ORM object with a `.labels` relationship,
    from an iterable of strings, or from an iterable of Label-like objects."""
    labels = getattr(obj, "labels", obj) or []
    names: Set[str] = set()
    for label in labels:
        if isinstance(label, str):
            names.add(label)
        elif hasattr(label, "name"):
            names.add(label.name)
    return names


def sys_labels(labels: Iterable[str]) -> Set[str]:
    """Subset of labels in the reserved `sys:` namespace."""
    return {label for label in (labels or ()) if isinstance(label, str) and label.startswith(SYS_PREFIX)}


def normalize_labels(labels: Iterable[str]) -> List[str]:
    """Lowercase + collapse whitespace to underscores. Raises ValueError on non-strings."""
    out: List[str] = []
    for label in labels or []:
        if not isinstance(label, str):
            raise ValueError("Labels must be strings")
        out.append("_".join(label.strip().lower().split()))
    return out


def validate_labels(labels: Iterable[str], role_names: Iterable[str]) -> List[str]:
    """Strict label grammar validation. Returns the normalized list. Raises ValueError."""
    roles = {str(role).lower() for role in (role_names or ())}
    cleaned: List[str] = []

    for raw in normalize_labels(labels):
        if not raw or not LABEL_RE.match(raw):
            raise ValueError(f"Invalid label format: '{raw}'")

        if raw.startswith(SYS_PREFIX):
            name = raw[len(SYS_PREFIX):]
            if name not in SYS_LABEL_NAMES:
                raise ValueError(f"Unknown system label: '{raw}'")
        elif raw.startswith(ANY_PREFIX):
            verb = raw[len(ANY_PREFIX):]
            if verb not in ANY_VERBS:
                raise ValueError(f"Unsupported access label: '{raw}'")
        elif ":" in raw:
            prefix, _, suffix = raw.partition(":")
            if suffix in ROLE_VERBS and prefix not in roles:
                raise ValueError(f"Label '{raw}' refers to unknown role '{prefix}'")

        if raw not in cleaned:
            cleaned.append(raw)

    return cleaned


# ------------------------------------------------------------------
# Permissions
# ------------------------------------------------------------------

def is_wildcard(permissions: Iterable[str]) -> bool:
    """True when the permission list contains the super-admin wildcard."""
    return "*" in set(permissions or ())


def has_permission(permissions: Iterable[str], action: str) -> bool:
    """`*` or the exact permission (aliases expanded)."""
    perms = set(normalize_permissions(permissions))
    return "*" in perms or action in perms


def can_manage_sys_labels(permissions: Iterable[str]) -> bool:
    return is_wildcard(permissions)


# ------------------------------------------------------------------
# Pages
# ------------------------------------------------------------------

def can_read_page(user, permissions, page) -> bool:
    """
    Whether `user` may read `page`:
      1. `any:read` label -> public
      2. wildcard `*` or `page:read` -> any page
      3. `{role}:read` label on the page
      4. author owns the page
    """
    names = label_names(page)
    if "any:read" in names:
        return True
    if user is None:
        return False

    if has_permission(permissions, "page:read"):
        return True

    role = getattr(user, "role", None)
    if role and f"{str(role).lower()}:read" in names:
        return True

    return getattr(page, "author", None) == getattr(user, "username", None)


# Backwards-compatible alias
can_view_page = can_read_page


def can_access_page(user, permissions, verb: str, page) -> bool:
    """Object-level access for verb in {read, update, delete}."""
    if verb == "read":
        return can_read_page(user, permissions, page)

    names = label_names(page)
    if has_permission(permissions, f"page:{verb}"):
        return True
    if user is None:
        return False

    role = getattr(user, "role", None)
    if role and f"{str(role).lower()}:{verb}" in names:
        return True
    if verb == "update" and "any:update" in names:
        return True

    return getattr(page, "author", None) == getattr(user, "username", None)


def has_page_type_permission(permissions, page_type: Optional[str], verb: str) -> bool:
    """Capability check for a page type, e.g. html:update."""
    if not page_type:
        return False
    return has_permission(permissions, f"{page_type}:{verb}")


def can_edit_page(user, permissions, page) -> bool:
    return (
        can_access_page(user, permissions, "update", page)
        and has_page_type_permission(permissions, getattr(page, "type", None), "update")
    )


def can_delete_page(user, permissions, page) -> bool:
    if sys_labels(label_names(page)) and not is_wildcard(permissions):
        return False
    return (
        can_access_page(user, permissions, "delete", page)
        and has_page_type_permission(permissions, getattr(page, "type", None), "delete")
    )


def filter_readable_pages(user, permissions, pages) -> list:
    """List helper: keep only pages the user may read."""
    return [page for page in pages if can_read_page(user, permissions, page)]
