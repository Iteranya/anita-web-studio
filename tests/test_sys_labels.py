# tests/test_sys_labels.py

from tests.helpers import add_admin, add_page, add_role, add_user, login

EDITOR_PERMS = [
    "page:create", "page:read", "page:update", "page:delete",
    "html:create", "html:read", "html:update", "html:delete",
]


def _editor(db):
    add_role(db, "editor", EDITOR_PERMS)
    add_user(db, "editor1", role="editor")


def test_editor_cannot_delete_system_page(client, db_session):
    _editor(db_session)
    add_page(db_session, "home", labels=["sys:home", "any:read", "editor:delete"], author="system")
    login(client, "editor1")
    assert client.delete("/api/pages/home").status_code == 403


def test_editor_cannot_change_system_labels(client, db_session):
    _editor(db_session)
    add_page(db_session, "home", labels=["sys:home", "any:read", "editor:update"])
    add_page(db_session, "normal", labels=["any:read", "editor:update"])
    login(client, "editor1")

    # removing a sys label
    assert client.put("/api/pages/home", json={"labels": ["any:read", "editor:update"]}).status_code == 403
    # adding a sys label
    assert client.put("/api/pages/home", json={"labels": ["sys:home", "sys:template", "any:read", "editor:update"]}).status_code == 403
    # non-system label change still works on a normal page
    assert client.put("/api/pages/normal", json={"labels": ["any:read", "editor:read"]}).status_code == 200


def test_editor_can_update_system_page_content_without_touching_labels(client, db_session):
    _editor(db_session)
    add_page(db_session, "home", labels=["sys:home", "any:read", "editor:update"], type="html", html="<p>v1</p>")
    login(client, "editor1")
    r = client.put("/api/pages/home", json={"title": "Home Updated"})
    assert r.status_code == 200, r.text


def test_editor_cannot_create_page_with_system_label(client, db_session):
    _editor(db_session)
    login(client, "editor1")
    r = client.post("/api/pages/", json={
        "slug": "sneaky", "title": "Sneaky", "type": "html", "labels": ["sys:home"],
    })
    assert r.status_code == 403


def test_admin_can_manage_system_pages(client, db_session):
    add_admin(db_session, "admin1")
    add_page(db_session, "home", labels=["sys:home", "any:read"])
    login(client, "admin1")

    r = client.put("/api/pages/home", json={"labels": ["any:read"]})
    assert r.status_code == 200, r.text
    assert client.delete("/api/pages/home").status_code == 204
