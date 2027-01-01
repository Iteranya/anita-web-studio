# tests/test_labels_http.py

from tests.helpers import add_admin, add_page, add_role, login_as


def _admin(client, db):
    add_admin(db, "admin1")
    add_role(db, "editor", [])
    login_as(client, "admin1", "admin")


def test_invalid_labels_rejected_on_update(client, db_session):
    _admin(client, db_session)
    add_page(db_session, "page-one", labels=["any:read"])

    for bad in (["sys:theme"], ["sys:template"], ["any:delete"], ["ghostrole:read"], ["bad label!"]):
        r = client.put("/api/pages/page-one", json={"labels": bad})
        assert r.status_code == 400, (bad, r.status_code, r.text)

    # valid labels (including role label and free labels) are accepted and normalized
    r = client.put("/api/pages/page-one", json={"labels": ["Any:Read", "editor:read", "main:blog", "free-label"]})
    assert r.status_code == 200, r.text
    assert set(r.json()["labels"]) == {"any:read", "editor:read", "main:blog", "free-label"}


def test_invalid_labels_rejected_on_create(client, db_session):
    _admin(client, db_session)
    for bad in (["sys:theme"], ["any:delete"], ["ghostrole:read"]):
        r = client.post("/api/pages/", json={"slug": "new-page", "title": "New", "labels": bad})
        assert r.status_code == 400, (bad, r.status_code, r.text)


def test_sys_label_whitelist_allows_home_and_head(client, db_session):
    _admin(client, db_session)
    add_page(db_session, "page-two", labels=["any:read"])
    r = client.put("/api/pages/page-two", json={"labels": ["any:read", "sys:home"]})
    assert r.status_code == 200, r.text
    r = client.put("/api/pages/page-two", json={"labels": ["any:read", "sys:head"]})
    assert r.status_code == 200, r.text
