# tests/test_permissions_registry.py

from pathlib import Path

import pytest

from src import dependencies
from src.permissions import ALIASES, PERMISSIONS, validate_permissions
from data import models
from tests.helpers import add_admin, login_as

ROUTES_DIR = Path(__file__).resolve().parent.parent / "routes"

RETIRED = [
    "markdown:create", "markdown:read", "markdown:update", "markdown:delete",
    "collection:create", "collection:read", "collection:update", "collection:delete",
    "submission:create", "submission:read", "submission:update", "submission:delete",
]


def test_registry_has_no_retired_permissions():
    for retired in RETIRED:
        assert retired not in PERMISSIONS
    assert ALIASES == {"media:upload": "media:create"}


def test_every_dependency_permission_is_registered():
    for name in dir(dependencies):
        value = getattr(dependencies, name)
        closure = getattr(value, "__closure__", None)
        if not closure:
            continue
        for cell in closure:
            if isinstance(cell.cell_contents, str):
                assert cell.cell_contents in PERMISSIONS, f"dependency '{name}' uses unregistered '{cell.cell_contents}'"


def test_require_permission_rejects_unknown_name():
    with pytest.raises(RuntimeError):
        dependencies.require_permission("does:not:exist")


def test_no_retired_permission_strings_left_in_routes():
    text = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in ROUTES_DIR.glob("*.py"))
    assert "media:upload" not in text
    for retired in RETIRED:
        assert retired not in text, f"{retired} still referenced in routes/"


def test_validate_permissions_accepts_aliases():
    assert validate_permissions(["media:upload"]) == ["media:create"]


def test_role_create_rejects_unknown_permission(client, db_session):
    add_admin(db_session, "admin1")
    login_as(client, "admin1", "admin")

    r = client.post("/api/users/roles", json={"role_name": "broken", "permissions": ["page:read", "not:a:perm"]})
    assert r.status_code == 400
    assert "Unknown permission" in r.json()["detail"]

    r = client.post("/api/users/roles", json={"role_name": "nice", "permissions": ["page:read", "media:upload"]})
    assert r.status_code == 200, r.text
    assert r.json()["permissions"] == ["page:read", "media:create"]


def test_role_list_normalizes_legacy_alias(client, db_session):
    """/api/users/roles returns normalized permissions for roles that still store media:upload."""
    add_admin(db_session, "admin1")
    login_as(client, "admin1", "admin")
    db_session.add(models.Role(role_name="legacy", permissions=["media:upload"]))
    db_session.commit()

    roles = {r["role_name"]: r["permissions"] for r in client.get("/api/users/roles").json()}
    assert roles["legacy"] == ["media:create"]
