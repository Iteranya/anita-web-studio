# tests/test_config_secrets.py

from data import models
from tests.helpers import add_admin, login

MASK = "********"


def _stored(db, key):
    row = db.query(models.Setting).filter(models.Setting.key == key).first()
    return row.value if row else None


def test_config_get_and_post_mask_secrets(client, db_session):
    add_admin(db_session, "admin1")
    login(client, "admin1")

    r = client.post("/api/config/", json={
        "pb_admin_password": "super-secret",
        "midtrans_server_key": "mid-server-key",
        "ai_key": "sk-123",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["pb_admin_password"] == MASK
    assert body["midtrans_server_key"] == MASK
    assert body["ai_key"] == MASK

    # stored values are intact
    assert _stored(db_session, "pb_admin_password") == "super-secret"
    assert _stored(db_session, "midtrans_server_key") == "mid-server-key"
    assert _stored(db_session, "ai_key") == "sk-123"

    r = client.get("/api/config/")
    assert r.status_code == 200
    assert r.json()["pb_admin_password"] == MASK
    assert r.json()["midtrans_server_key"] == MASK
    assert r.json()["ai_key"] == MASK


def test_config_post_mask_or_empty_keeps_secret(client, db_session):
    add_admin(db_session, "admin1")
    login(client, "admin1")

    client.post("/api/config/", json={"pb_admin_password": "keep-me", "ai_key": "keep-ai"})

    # sending the mask or an empty string must not overwrite
    r = client.post("/api/config/", json={
        "pb_admin_password": MASK,
        "ai_key": "",
        "midtrans_server_key": MASK,
    })
    assert r.status_code == 200
    assert _stored(db_session, "pb_admin_password") == "keep-me"
    assert _stored(db_session, "ai_key") == "keep-ai"

    # a new value does overwrite
    client.post("/api/config/", json={"pb_admin_password": "new-secret"})
    assert _stored(db_session, "pb_admin_password") == "new-secret"


def test_allow_registration_defaults_false(client, db_session):
    add_admin(db_session, "admin1")
    login(client, "admin1")
    r = client.get("/api/config/")
    assert r.status_code == 200
    assert r.json()["allow_registration"] is False
