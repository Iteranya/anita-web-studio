# src/policy.py
"""
Access-policy helpers.

Phase 1A keeps this small: page visibility + system-label protection, shared by
the page routes, the preview route, and later the full policy layer (Phase 1B).
"""

from typing import Iterable, Set

SYS_PREFIX = "sys:"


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


def is_wildcard(permissions: Iterable[str]) -> bool:
    """True when the permission list contains the super-admin wildcard."""
    return "*" in set(permissions or ())


def sys_labels(labels: Iterable[str]) -> Set[str]:
    """Subset of labels in the reserved `sys:` namespace."""
    return {label for label in (labels or ()) if isinstance(label, str) and label.startswith(SYS_PREFIX)}


def can_view_page(user, permissions, page) -> bool:
    """
    Whether `user` may read `page`.

    Rules (same as the historical inline checks in the page routes):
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

    perms = set(permissions or ())
    if "*" in perms or "page:read" in perms:
        return True

    role = getattr(user, "role", None)
    if role and f"{role}:read" in names:
        return True

    return getattr(page, "author", None) == getattr(user, "username", None)
