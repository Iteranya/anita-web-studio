# tests/helpers.py
"""Small test factories for the in-memory test database."""

from data import models
from data.crud.labels import get_or_create_labels
from services.users import hash_password


_PASSWORD_HASHES = {}


def _cached_hash(password):
    if password not in _PASSWORD_HASHES:
        _PASSWORD_HASHES[password] = hash_password(password)
    return _PASSWORD_HASHES[password]


def add_role(db, name, permissions):
    role = models.Role(role_name=name, permissions=list(permissions))
    db.add(role)
    db.commit()
    return role


def add_user(db, username, password="password123", role="admin"):
    user = models.User(
        username=username,
        hashed_password=_cached_hash(password),
        role=role,
        display_name=username,
        disabled=False,
    )
    db.add(user)
    db.commit()
    return user


def add_admin(db, username="admin1"):
    add_role(db, "admin", ["*"])
    return add_user(db, username, role="admin")


def add_setting(db, key, value):
    setting = models.Setting(key=key, value=value)
    db.merge(setting)
    db.commit()
    return setting


def add_page(db, slug, *, title=None, type="html", author="system", labels=(), html=None, markdown=None):
    page = models.Page(
        slug=slug,
        title=title or slug,
        content="",
        type=type,
        author=author,
        html=html,
        markdown=markdown,
        custom={},
        created="2026-01-01T00:00:00+00:00",
        updated="2026-01-01T00:00:00+00:00",
    )
    page.labels = get_or_create_labels(db, list(labels))
    db.add(page)
    db.commit()
    db.refresh(page)
    return page


def login(client, username, password="password123"):
    r = client.post("/anita/auth/login", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r


def login_as(client, username, role="viewer"):
    """Set a valid access_token cookie directly (skips password verification)."""
    import os
    from datetime import datetime, timedelta, timezone
    import jwt

    token = jwt.encode(
        {
            "username": username,
            "role": role,
            "display_name": username,
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        os.environ["JWT_SECRET"],
        algorithm="HS256",
    )
    client.cookies.set("access_token", token)
