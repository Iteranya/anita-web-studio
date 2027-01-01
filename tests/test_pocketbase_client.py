# tests/test_pocketbase_client.py

import asyncio
import time

import httpx
import jwt
import pytest

from services.pocketbase import (
    PocketBaseAuthError,
    PocketBaseClient,
    PocketBaseNotFound,
    PocketBaseNotConfigured,
    PocketBaseUnreachable,
    clear_client_cache,
    decode_token_exp,
    get_client_for_settings,
    resolve_public_pb_url,
)


def _token(exp_delta=3600):
    return jwt.encode({"exp": int(time.time()) + exp_delta}, "x", algorithm="HS256")


def _client(handler):
    return PocketBaseClient("http://pb.test", "a@b.c", "pw", transport=httpx.MockTransport(handler))


def test_auth_token_is_cached_between_calls():
    calls = {"auth": 0, "collections": 0}

    def handler(req):
        if req.url.path == "/api/collections/_superusers/auth-with-password":
            calls["auth"] += 1
            return httpx.Response(200, json={"token": _token()})
        if req.url.path == "/api/collections":
            calls["collections"] += 1
            return httpx.Response(200, json={
                "page": 1, "perPage": 200, "totalItems": 2, "totalPages": 1,
                "items": [{"name": "a"}, {"name": "b"}],
            })
        return httpx.Response(404, json={"message": "nope"})

    client = _client(handler)
    first = asyncio.run(client.list_collections())
    second = asyncio.run(client.list_collections())
    assert [c["name"] for c in first] == ["a", "b"]
    assert len(second) == 2
    assert calls["auth"] == 1
    assert calls["collections"] == 2


def test_401_triggers_single_reauth_retry():
    calls = {"auth": 0, "records": 0}

    def handler(req):
        if req.url.path.endswith("/auth-with-password"):
            calls["auth"] += 1
            return httpx.Response(200, json={"token": _token()})
        if req.url.path == "/api/collections/posts/records":
            calls["records"] += 1
            if calls["records"] == 1:
                return httpx.Response(401, json={"message": "expired"})
            return httpx.Response(200, json={"items": [{"id": "r1"}], "totalPages": 1})
        return httpx.Response(404, json={"message": "nope"})

    client = _client(handler)
    result = asyncio.run(client.list_records("posts"))
    assert result["items"][0]["id"] == "r1"
    assert calls["auth"] == 2
    assert calls["records"] == 2


def test_expired_token_forces_reauth_next_call():
    calls = {"auth": 0}

    def handler(req):
        if req.url.path.endswith("/auth-with-password"):
            calls["auth"] += 1
            return httpx.Response(200, json={"token": _token(exp_delta=-10)})
        return httpx.Response(200, json={"items": [], "totalPages": 1})

    client = _client(handler)
    asyncio.run(client.list_records("posts"))
    asyncio.run(client.list_records("posts"))
    assert calls["auth"] == 2


def test_unreachable_raises_typed_error():
    def handler(req):
        raise httpx.ConnectError("boom", request=req)

    with pytest.raises(PocketBaseUnreachable):
        asyncio.run(_client(handler).health())


def test_not_found_raises_typed_error():
    def handler(req):
        if req.url.path.endswith("/auth-with-password"):
            return httpx.Response(200, json={"token": _token()})
        return httpx.Response(404, json={"message": "Missing."})

    with pytest.raises(PocketBaseNotFound):
        asyncio.run(_client(handler).get_record("posts", "nope"))


def test_not_configured_raises():
    with pytest.raises(PocketBaseNotConfigured):
        asyncio.run(PocketBaseClient("", "", "").list_collections())


def test_list_records_passes_query_params():
    seen = {}

    def handler(req):
        if req.url.path.endswith("/auth-with-password"):
            return httpx.Response(200, json={"token": _token()})
        seen["path"] = req.url.path
        seen["params"] = dict(req.url.params)
        return httpx.Response(200, json={"items": [], "totalPages": 1})

    client = _client(handler)
    asyncio.run(client.list_records("posts", page=2, per_page=10, sort="-created", filter="a=1", expand="author"))

    assert seen["path"] == "/api/collections/posts/records"
    assert seen["params"] == {
        "page": "2", "perPage": "10", "sort": "-created", "filter": "a=1", "expand": "author",
    }


def test_record_crud_uses_expected_methods_and_paths():
    seen = []

    def handler(req):
        if req.url.path.endswith("/auth-with-password"):
            return httpx.Response(200, json={"token": _token()})
        seen.append((req.method, req.url.path, req.content))
        return httpx.Response(200, json={"id": "rec1", "collectionId": "c1", "file": "x.webp"})

    client = _client(handler)
    asyncio.run(client.create_record("posts", {"title": "hi"}))
    asyncio.run(client.update_record("posts", "rec1", {"title": "yo"}))
    asyncio.run(client.get_record("posts", "rec1"))
    asyncio.run(client.delete_record("posts", "rec1"))

    assert seen[0][0] == "POST" and seen[0][1] == "/api/collections/posts/records"
    assert b'"title"' in seen[0][2] and b'"hi"' in seen[0][2]
    assert seen[1][0] == "PATCH" and seen[1][1] == "/api/collections/posts/records/rec1"
    assert seen[2][:2] == ("GET", "/api/collections/posts/records/rec1")
    assert seen[3][:2] == ("DELETE", "/api/collections/posts/records/rec1")


def test_upload_file_is_multipart_with_fields():
    seen = {}

    def handler(req):
        if req.url.path.endswith("/auth-with-password"):
            return httpx.Response(200, json={"token": _token()})
        seen["path"] = req.url.path
        seen["content_type"] = req.headers.get("content-type", "")
        seen["body"] = req.content
        return httpx.Response(200, json={"id": "rec1", "collectionId": "c1", "file": "abc.webp", "filename": "abc.webp"})

    client = _client(handler)
    record = asyncio.run(client.upload_file(
        "media", "abc.webp", b"\x89PNGdata", content_type="image/webp",
        fields={"filename": "abc.webp", "size": 8},
    ))

    assert seen["path"] == "/api/collections/media/records"
    assert seen["content_type"].startswith("multipart/form-data")
    assert b'name="filename"' in seen["body"]
    assert b"abc.webp" in seen["body"]
    assert b"\x89PNGdata" in seen["body"]
    assert client.file_url(record) == "http://pb.test/api/files/c1/rec1/abc.webp"


def test_decode_token_exp_handles_garbage():
    assert decode_token_exp("not-a-jwt") is None
    assert isinstance(decode_token_exp(_token()), float)


def test_get_client_for_settings_caches_and_validates():
    clear_client_cache()
    settings = {"pb_url": "http://pb.test", "pb_admin_email": "a@b.c", "pb_admin_password": "pw"}
    c1 = get_client_for_settings(settings)
    c2 = get_client_for_settings(dict(settings))
    assert c1 is c2
    clear_client_cache()
    with pytest.raises(PocketBaseNotConfigured):
        get_client_for_settings({"pb_url": "http://pb.test"})


def test_resolve_public_pb_url_order():
    assert resolve_public_pb_url({"pb_public_url": "https://db.example.com/", "pb_url": "http://x"}) == "https://db.example.com"
    assert resolve_public_pb_url({"pb_public_proxy": True, "pb_url": "http://x"}) == "/pb-public"
    assert resolve_public_pb_url({"pb_url": "http://x/", "pb_public_proxy": False}) == "http://x"
    assert resolve_public_pb_url({}) == ""


def test_http_client_is_pooled_across_requests():
    """One AsyncClient per instance/event loop — a fresh client per call costs ~175ms on Windows."""
    def handler(req):
        if req.url.path.endswith("/auth-with-password"):
            return httpx.Response(200, json={"token": _token()})
        return httpx.Response(200, json={"items": [], "totalPages": 1})

    client = _client(handler)

    async def run():
        first = client._http()
        await client.list_records("posts")
        second = client._http()
        assert first is second
        await client.aclose()
        assert client._http_client is None

    asyncio.run(run())
