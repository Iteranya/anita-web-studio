# tests/test_smoke.py
import pytest


@pytest.mark.xfail(
    strict=True,
    reason="Phase 1A: /auth/{slug} is registered before /auth/check-setup and swallows it (404)",
)
def test_check_setup_returns_json(client):
    r = client.get("/auth/check-setup")
    assert r.status_code == 200
    assert r.json() == {"initialized": False}


def test_page_list_anonymous_empty(client):
    r = client.get("/page/list")
    assert r.status_code == 200
    assert r.json() == []


def test_auth_redirects_to_setup(client):
    r = client.get("/auth", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"].endswith("/auth/setup")


def test_media_static_file_served(client):
    r = client.get("/media/anita.webp")
    assert r.status_code == 200
    assert len(r.content) > 0


def test_public_home_without_home_page_is_404_not_500(client):
    r = client.get("/")
    assert r.status_code == 404


@pytest.mark.xfail(
    strict=True,
    reason="Phase 3.4: /api/{slug} declares response_class=schemas.Page, which breaks OpenAPI generation",
)
def test_openapi_schema_is_valid(client):
    r = client.get("/openapi.json")
    assert r.status_code == 200
