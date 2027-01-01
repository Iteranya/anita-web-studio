# tests/test_policy.py

import pytest

from src import policy
from src.permissions import normalize_permissions, validate_permissions


class FakeUser:
    def __init__(self, username="u", role="viewer"):
        self.username = username
        self.role = role


class FakePage:
    def __init__(self, labels=None, author="system", type="html"):
        self.labels = labels or []
        self.author = author
        self.type = type


# ------------------------------------------------------------------
# Permissions
# ------------------------------------------------------------------

def test_has_permission_wildcard_and_exact():
    assert policy.has_permission(["*"], "page:delete")
    assert policy.has_permission(["page:read"], "page:read")
    assert not policy.has_permission(["page:read"], "page:delete")
    assert not policy.has_permission([], "page:read")


def test_has_permission_expands_legacy_alias():
    assert policy.has_permission(["media:upload"], "media:create")
    assert normalize_permissions(["media:upload", "media:create"]) == ["media:create"]


def test_validate_permissions_rejects_retired_and_unknown():
    with pytest.raises(ValueError):
        validate_permissions(["page:read", "markdown:update"])
    with pytest.raises(ValueError):
        validate_permissions(["nonsense"])
    assert validate_permissions(["media:upload"]) == ["media:create"]


# ------------------------------------------------------------------
# Labels
# ------------------------------------------------------------------

def test_validate_labels_normalizes_and_accepts_valid():
    roles = {"admin", "editor", "viewer"}
    assert policy.validate_labels(
        ["Any:Read", "sys:home", "editor:update", "main:blog", "tag_one"], roles
    ) == ["any:read", "sys:home", "editor:update", "main:blog", "tag_one"]


@pytest.mark.parametrize("bad", [
    "sys:theme",       # retired
    "sys:template",    # retired
    "sys:homex",       # unknown sys name
    "any:delete",      # unsupported verb
    "any:read_all",    # unsupported verb
    "ghostrole:read",  # unknown role
    "bad label!",      # invalid charset
    "-starts-with-dash",
    "",
])
def test_validate_labels_rejects(bad):
    roles = {"admin", "editor", "viewer"}
    with pytest.raises(ValueError):
        policy.validate_labels([bad], roles)


def test_sys_labels_subset():
    assert policy.sys_labels(["any:read", "sys:home", "main:blog"]) == {"sys:home"}
    assert policy.sys_labels([]) == set()


# ------------------------------------------------------------------
# Page access
# ------------------------------------------------------------------

def test_can_read_page_rules():
    private = FakePage(labels=[], author="alice")
    assert policy.can_read_page(None, None, FakePage(labels=["any:read"]))
    assert not policy.can_read_page(None, None, private)
    assert policy.can_read_page(FakeUser("bob", "editor"), ["page:read"], private)
    assert policy.can_read_page(FakeUser("alice", "viewer"), [], private)
    assert policy.can_read_page(FakeUser("bob", "editor"), [], FakePage(labels=["editor:read"]))
    assert not policy.can_read_page(FakeUser("bob", "viewer"), [], FakePage(labels=["editor:read"]))


def test_can_access_page_update_and_delete():
    page = FakePage(labels=["editor:update"], author="alice")
    bob = FakeUser("bob", "editor")
    assert policy.can_access_page(bob, [], "update", page)
    assert not policy.can_access_page(bob, [], "delete", page)
    assert policy.can_access_page(FakeUser("alice", "viewer"), [], "delete", page)  # author

    open_page = FakePage(labels=["any:update"], author="carol")
    assert policy.can_access_page(FakeUser("bob", "viewer"), [], "update", open_page)
    assert not policy.can_access_page(None, None, "update", open_page)


def test_can_edit_page_requires_type_capability():
    page = FakePage(labels=["editor:update"], type="html")
    user = FakeUser("bob", "editor")
    assert policy.can_edit_page(user, ["html:update"], page)
    assert not policy.can_edit_page(user, ["html:read"], page)


def test_can_delete_page_blocks_system_pages_for_non_admins():
    sys_page = FakePage(labels=["sys:home", "editor:delete"], author="bob")
    user = FakeUser("bob", "editor")
    assert not policy.can_delete_page(user, ["html:delete"], sys_page)
    assert policy.can_delete_page(user, ["*"], sys_page)

    normal = FakePage(labels=["editor:delete"], author="bob")
    assert policy.can_delete_page(user, ["html:delete"], normal)


def test_sys_label_management_requires_wildcard():
    assert policy.can_manage_sys_labels(["*"])
    assert not policy.can_manage_sys_labels(["page:update"])
    assert not policy.can_manage_sys_labels([])


def test_filter_readable_pages():
    user = FakeUser("bob", "viewer")
    pages = [
        FakePage(labels=["any:read"]),
        FakePage(labels=[]),
        FakePage(labels=[], author="bob"),
    ]
    assert len(policy.filter_readable_pages(user, [], pages)) == 2
    assert len(policy.filter_readable_pages(user, ["page:read"], pages)) == 3
