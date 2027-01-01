# tests/test_agent_guide.py
"""Dedicated agent routes: GET /agent (markdown) and GET /agent.json."""


def test_agent_markdown_is_public_and_complete(raw_client):
    r = raw_client.get("/agent")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    text = r.text
    for needle in (
        "X-CSRFToken", "/auth/login", "/page/{slug}/source", "/css/{slug}", "/js/{slug}",
        "/api/pb/collections", "/api/config/public", "any:read", "/openapi.json",
    ):
        assert needle in text, needle


def test_agent_json_is_public_and_structured(raw_client):
    r = raw_client.get("/agent.json")
    assert r.status_code == 200
    data = r.json()
    assert data["name"] == "Anita Web Studio"
    assert data["openapi"] == "/openapi.json"
    assert data["auth"]["csrf_header"] == "X-CSRFToken"
    assert set(data["serving"].keys()) == {"html", "css", "js"}
    paths = {(route["method"], route["path"]) for route in data["routes"]}
    assert ("PUT", "/page/{slug}/source") in paths
    assert ("GET", "/css/{slug}") in paths
    assert ("POST", "/media/") in paths


def test_agent_routes_do_not_require_auth(raw_client):
    assert raw_client.get("/agent").status_code == 200
    assert raw_client.get("/agent.json").status_code == 200
