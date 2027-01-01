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

    r = client.post("/api/config/", json={"pb_admin_password": "super-secret"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["pb_admin_password"] == MASK

    # stored value is intact
    assert _stored(db_session, "pb_admin_password") == "super-secret"

    r = client.get("/api/config/")
    assert r.status_code == 200
    assert r.json()["pb_admin_password"] == MASK


def test_config_post_mask_or_empty_keeps_secret(client, db_session):
    add_admin(db_session, "admin1")
    login(client, "admin1")

    client.post("/api/config/", json={"pb_admin_password": "keep-me"})

    # sending the mask or an empty string must not overwrite
    r = client.post("/api/config/", json={"pb_admin_password": MASK})
    assert r.status_code == 200
    assert _stored(db_session, "pb_admin_password") == "keep-me"

    client.post("/api/config/", json={"pb_admin_password": ""})
    assert _stored(db_session, "pb_admin_password") == "keep-me"

    # a new value does overwrite
    client.post("/api/config/", json={"pb_admin_password": "new-secret"})
    assert _stored(db_session, "pb_admin_password") == "new-secret"


def test_allow_registration_defaults_false(client, db_session):
    add_admin(db_session, "admin1")
    login(client, "admin1")
    r = client.get("/api/config/")
    assert r.status_code == 200
    assert r.json()["allow_registration"] is False


def test_removed_ai_and_midtrans_settings_are_gone(client, db_session):
    add_admin(db_session, "admin1")
    login(client, "admin1")

    r = client.get("/api/config/")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "ai_endpoint", "base_llm", "temperature", "ai_key", "system_note", "routes",
        "midtrans_server_key", "midtrans_merchant_id", "midtrans_is_production",
        "midtrans_notification_url", "midtrans_order_prefix", "midtrans_user_collection",
        "midtrans_transaction_collection", "midtrans_registration_collection",
    ):
        assert key not in body, f"removed setting still returned: {key}"

    # Settings UI no longer renders the AI or Midtrans cards
    page = client.get("/anita/config").text
    assert "Midtrans" not in page
    assert "cfg-midtrans" not in page and "cfg-ai-" not in page and "cfg-base-llm" not in page

    # posting legacy fields is ignored, not saved
    r = client.post("/api/config/", json={"ai_key": "sk-legacy", "midtrans_server_key": "mid-legacy", "theme": "default"})
    assert r.status_code == 200
    assert _stored(db_session, "ai_key") is None
    assert _stored(db_session, "midtrans_server_key") is None
