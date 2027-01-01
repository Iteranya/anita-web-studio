"""
Single PocketBase client used across the whole Studio.

Replaces the two duplicated token caches that used to live in
``services/media.py`` (PocketBaseFileClient) and ``routes/pb_proxy.py``.
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from typing import Any, Dict, List, Optional

import httpx

DEFAULT_TIMEOUT = 15.0
TOKEN_SAFETY_MARGIN = 30.0  # seconds before exp we consider the token stale


class PocketBaseError(Exception):
    """Base error for every PocketBase interaction."""

    def __init__(self, message: str, status: Optional[int] = None, data: Optional[Any] = None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.data = data


class PocketBaseNotConfigured(PocketBaseError):
    pass


class PocketBaseUnreachable(PocketBaseError):
    pass


class PocketBaseAuthError(PocketBaseError):
    pass


class PocketBaseNotFound(PocketBaseError):
    pass


def decode_token_exp(token: str) -> Optional[float]:
    """Decode the ``exp`` claim of a PocketBase JWT without verifying it."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")))
        exp = decoded.get("exp")
        return float(exp) if exp is not None else None
    except Exception:
        return None


class PocketBaseClient:
    """Minimal async client for a PocketBase instance using a superuser account."""

    def __init__(
        self,
        url: str,
        email: str = "",
        password: str = "",
        *,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        timeout: float = DEFAULT_TIMEOUT,
    ):
        self.url = (url or "").strip().rstrip("/")
        self.email = email or ""
        self.password = password or ""
        self._transport = transport
        self._timeout = timeout
        self._token: Optional[str] = None
        self._token_exp: float = 0.0
        self._http_client: Optional[httpx.AsyncClient] = None
        self._http_loop: Optional[asyncio.AbstractEventLoop] = None

    # -- low level ---------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(self.url and self.email and self.password)

    def _http(self) -> httpx.AsyncClient:
        """Return a pooled AsyncClient for this instance (re-created if the event loop changed)."""
        loop = asyncio.get_running_loop()
        if self._http_client is None or self._http_client.is_closed or self._http_loop is not loop:
            self._http_client = httpx.AsyncClient(
                base_url=self.url,
                timeout=self._timeout,
                transport=self._transport,
            )
            self._http_loop = loop
        return self._http_client

    async def aclose(self) -> None:
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()
        self._http_client = None
        self._http_loop = None

    async def _ensure_token(self, force: bool = False) -> str:
        if not self.configured:
            raise PocketBaseNotConfigured("PocketBase is not configured (url/email/password missing).")
        if not force and self._token and (self._token_exp - TOKEN_SAFETY_MARGIN) > time.time():
            return self._token

        http = self._http()
        try:
            resp = await http.post(
                "/api/collections/_superusers/auth-with-password",
                json={"identity": self.email, "password": self.password},
            )
        except httpx.HTTPError as exc:
            raise PocketBaseUnreachable(f"Cannot reach PocketBase at {self.url}: {exc}") from exc

        if resp.status_code != 200:
            raise PocketBaseAuthError(
                f"PocketBase superuser authentication failed (HTTP {resp.status_code}).",
                status=resp.status_code,
            )
        token = resp.json().get("token")
        if not token:
            raise PocketBaseAuthError("PocketBase returned no auth token.")
        exp = decode_token_exp(token)
        self._token = token
        self._token_exp = exp if exp is not None else time.time() + 3600
        return token

    @staticmethod
    def _build_error(resp: httpx.Response) -> PocketBaseError:
        message = f"PocketBase error (HTTP {resp.status_code})"
        data: Any = None
        try:
            payload = resp.json()
            if isinstance(payload, dict):
                message = payload.get("message") or message
                data = payload.get("data")
        except ValueError:
            pass
        if resp.status_code == 404:
            return PocketBaseNotFound(message, status=404, data=data)
        if resp.status_code in (401, 403):
            return PocketBaseError(message, status=resp.status_code, data=data)
        return PocketBaseError(message, status=resp.status_code, data=data)

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Any = None,
        data: Optional[Dict[str, Any]] = None,
        files: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        """Authenticated request with one automatic re-auth retry on HTTP 401."""
        last_exc: Optional[Exception] = None
        for attempt in (0, 1):
            token = await self._ensure_token(force=attempt == 1)
            merged_headers = {"Authorization": token}
            if headers:
                merged_headers.update(headers)
            try:
                http = self._http()
                resp = await http.request(
                    method,
                    path,
                    params=params,
                    json=json_body,
                    data=data,
                    files=files,
                    headers=merged_headers,
                )
            except httpx.HTTPError as exc:
                raise PocketBaseUnreachable(f"Cannot reach PocketBase at {self.url}: {exc}") from exc

            if resp.status_code == 401 and attempt == 0:
                self._token = None
                self._token_exp = 0.0
                last_exc = PocketBaseAuthError(resp.json().get("message", "Unauthorized") if resp.content else "Unauthorized", status=401)
                continue
            if resp.status_code >= 400:
                raise self._build_error(resp)
            if not resp.content:
                return {}
            try:
                return resp.json()
            except ValueError:
                return {}
        raise last_exc or PocketBaseAuthError("PocketBase authentication failed.")

    # -- health & auth -----------------------------------------------------

    async def health(self) -> Dict[str, Any]:
        try:
            resp = await self._http().get("/api/health")
            if resp.status_code >= 400:
                raise self._build_error(resp)
            return resp.json() if resp.content else {}
        except httpx.HTTPError as exc:
            raise PocketBaseUnreachable(f"Cannot reach PocketBase at {self.url}: {exc}") from exc

    async def auth_check(self) -> Dict[str, Any]:
        return await self.request("POST", "/api/collections/_superusers/auth-with-password", json_body={
            "identity": self.email,
            "password": self.password,
        })

    async def check_auth(self) -> bool:
        """Ensure a valid superuser token is cached (raises on failure)."""
        await self._ensure_token()
        return True

    # -- collections -------------------------------------------------------

    async def list_collections(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        page = 1
        while True:
            payload = await self.request("GET", "/api/collections", params={"page": page, "perPage": 200})
            batch = payload.get("items", []) if isinstance(payload, dict) else []
            items.extend(batch)
            total_pages = payload.get("totalPages", 1) if isinstance(payload, dict) else 1
            if page >= total_pages or not batch:
                break
            page += 1
        return items

    async def get_collection(self, collection: str) -> Dict[str, Any]:
        return await self.request("GET", f"/api/collections/{collection}")

    async def create_collection(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await self.request("POST", "/api/collections", json_body=payload)

    async def update_collection(self, collection: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await self.request("PATCH", f"/api/collections/{collection}", json_body=payload)

    async def delete_collection(self, collection: str) -> Any:
        return await self.request("DELETE", f"/api/collections/{collection}")

    # -- records -----------------------------------------------------------

    async def list_records(
        self,
        collection: str,
        *,
        page: int = 1,
        per_page: int = 30,
        sort: Optional[str] = None,
        filter: Optional[str] = None,
        expand: Optional[str] = None,
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {"page": page, "perPage": per_page}
        if sort:
            params["sort"] = sort
        if filter:
            params["filter"] = filter
        if expand:
            params["expand"] = expand
        return await self.request("GET", f"/api/collections/{collection}/records", params=params)

    async def get_record(self, collection: str, record_id: str) -> Dict[str, Any]:
        return await self.request("GET", f"/api/collections/{collection}/records/{record_id}")

    async def create_record(self, collection: str, data: Dict[str, Any]) -> Dict[str, Any]:
        return await self.request("POST", f"/api/collections/{collection}/records", json_body=data)

    async def update_record(self, collection: str, record_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        return await self.request("PATCH", f"/api/collections/{collection}/records/{record_id}", json_body=data)

    async def delete_record(self, collection: str, record_id: str) -> Any:
        return await self.request("DELETE", f"/api/collections/{collection}/records/{record_id}")

    async def upload_file(
        self,
        collection: str,
        filename: str,
        file_bytes: bytes,
        content_type: str = "application/octet-stream",
        fields: Optional[Dict[str, Any]] = None,
        file_field: str = "file",
    ) -> Dict[str, Any]:
        form_data: Dict[str, Any] = {}
        for key, value in (fields or {}).items():
            if value is not None:
                form_data[key] = str(value)
        return await self.request(
            "POST",
            f"/api/collections/{collection}/records",
            data=form_data,
            files={file_field: (filename, file_bytes, content_type)},
        )

    # -- helpers -----------------------------------------------------------

    def file_url(self, record: Dict[str, Any], field: str = "file") -> str:
        collection_id = record.get("collectionId") or record.get("collectionName") or "media"
        record_id = record.get("id") or ""
        stored = record.get(field) or ""
        return f"{self.url}/api/files/{collection_id}/{record_id}/{stored}"


def resolve_public_pb_url(settings: Dict[str, Any]) -> str:
    """Resolve the browser-facing PocketBase base URL.

    Order: explicit ``pb_public_url`` -> ``/pb-public`` when the proxy is on
    -> ``pb_url`` (direct access). Pages call ``{base}/api/...``.
    """
    direct = (settings.get("pb_public_url") or "").strip()
    if direct:
        return direct.rstrip("/")
    if settings.get("pb_public_proxy"):
        return "/pb-public"
    return (settings.get("pb_url") or "").strip().rstrip("/")


# -- cached registry --------------------------------------------------------

_CLIENT_CACHE: Dict[tuple, PocketBaseClient] = {}


def get_client_for_settings(settings: Dict[str, Any]) -> PocketBaseClient:
    """Return a (cached) client built from the Studio settings dict."""
    url = (settings.get("pb_url") or "").strip()
    email = (settings.get("pb_admin_email") or "").strip()
    password = settings.get("pb_admin_password") or ""
    if not url or not email or not password:
        raise PocketBaseNotConfigured("PocketBase is not configured (url/admin email/admin password missing).")
    key = (url, email, password)
    client = _CLIENT_CACHE.get(key)
    if client is None:
        client = PocketBaseClient(url, email, password)
        _CLIENT_CACHE[key] = client
    return client


def clear_client_cache() -> None:
    _CLIENT_CACHE.clear()


async def aclose_cached_clients() -> None:
    """Close pooled HTTP clients on app shutdown and empty the registry."""
    clients = list(_CLIENT_CACHE.values())
    _CLIENT_CACHE.clear()
    for client in clients:
        try:
            await client.aclose()
        except Exception:
            pass
