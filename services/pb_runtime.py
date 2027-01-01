"""
Managed PocketBase runtime.

Lifecycle for ``pb_mode=managed``: pinned binary in ./pocketbase/, data in
./pb_data/, loopback-only serve process, service superuser provisioning via
the PocketBase CLI, and additive repair of the reserved ``media`` collection.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import os
import secrets
import shutil
import socket
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
from sqlalchemy.orm import Session

from data import crud
from services.config import ConfigService
from services.media import ensure_media_collection
from services.posts import ensure_posts_collection
from services.pocketbase import (
    PocketBaseClient,
    PocketBaseError,
    clear_client_cache,
    get_client_for_settings,
)
from src import pb_manifest

BASE_DIR = Path(__file__).resolve().parent.parent
PB_DIR = BASE_DIR / "pocketbase"
PB_DATA_DIR = BASE_DIR / "pb_data"
PB_LOG_FILE = PB_DATA_DIR / "pocketbase.log"
SERVICE_EMAIL_DEFAULT = "anita@anita.local"
HEALTH_TIMEOUT_SECONDS = 15.0

_process: Optional[subprocess.Popen] = None


class PocketBaseRuntimeError(Exception):
    pass


# -- binary management ------------------------------------------------------

def binary_name() -> str:
    return "pocketbase.exe" if os.name == "nt" else "pocketbase"


def binary_path() -> Path:
    return PB_DIR / binary_name()


def is_binary_present() -> bool:
    return binary_path().is_file()


def installed_version() -> Optional[str]:
    path = binary_path()
    if not path.is_file():
        return pb_manifest.PB_VERSION
    try:
        out = subprocess.run(
            [str(path), "--version"], capture_output=True, text=True, timeout=10
        )
        text = (out.stdout or out.stderr or "").strip()
        return text.split()[-1] if text else pb_manifest.PB_VERSION
    except Exception:
        return pb_manifest.PB_VERSION


def verify_sha256(data: bytes, expected: str) -> None:
    actual = hashlib.sha256(data).hexdigest()
    if actual.lower() != (expected or "").lower():
        raise PocketBaseRuntimeError(
            "Checksum mismatch — refusing to install the downloaded binary."
        )


async def download_binary() -> Dict[str, Any]:
    """Download the pinned PocketBase build for this platform and verify its sha256."""
    key = pb_manifest.platform_key()
    if key is None:
        raise PocketBaseRuntimeError(
            "No pinned PocketBase build exists for this platform/architecture."
        )
    asset = pb_manifest.ASSETS[key]
    url = pb_manifest.download_url(key)

    try:
        async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as http:
            resp = await http.get(url)
    except httpx.HTTPError as exc:
        raise PocketBaseRuntimeError(f"Download failed: {exc}") from exc
    if resp.status_code != 200:
        raise PocketBaseRuntimeError(f"Download failed (HTTP {resp.status_code}).")

    data = resp.content
    verify_sha256(data, asset["sha256"])

    PB_DIR.mkdir(parents=True, exist_ok=True)
    target = binary_path()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            member = next(
                (n for n in zf.namelist() if os.path.basename(n) == binary_name()),
                None,
            )
            if member is None:
                raise PocketBaseRuntimeError(
                    "Downloaded archive does not contain the PocketBase binary."
                )
            with zf.open(member) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            if os.name != "nt":
                os.chmod(target, 0o755)
    except zipfile.BadZipFile as exc:
        raise PocketBaseRuntimeError("Downloaded archive is not a valid zip file.") from exc

    return {"version": pb_manifest.PB_VERSION, "path": str(target)}


# -- credentials & provisioning ----------------------------------------------

def _generate_password() -> str:
    return secrets.token_urlsafe(24)


def ensure_service_credentials(db: Session) -> Dict[str, str]:
    """Make sure a service superuser identity + random password exist in settings."""
    settings = ConfigService(db).get_all_settings()
    email = (settings.get("pb_admin_email") or "").strip() or SERVICE_EMAIL_DEFAULT
    password = settings.get("pb_admin_password") or ""
    changed = False
    if not (settings.get("pb_admin_email") or "").strip():
        crud.save_setting(db, "pb_admin_email", email)
        changed = True
    if not password:
        password = _generate_password()
        crud.save_setting(db, "pb_admin_password", password)
        changed = True
    if changed:
        clear_client_cache()
    return {"email": email, "password": password}


def upsert_service_superuser(email: str, password: str) -> None:
    """Idempotently create/update the superuser via the PocketBase CLI (offline)."""
    binary = binary_path()
    if not binary.is_file():
        raise PocketBaseRuntimeError("PocketBase binary is not installed.")
    PB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(binary), "superuser", "upsert", email, password,
        "--dir", str(PB_DATA_DIR),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except Exception as exc:
        raise PocketBaseRuntimeError(f"Failed to run PocketBase CLI: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[:300]
        raise PocketBaseRuntimeError(f"PocketBase superuser upsert failed: {detail}")


# -- process lifecycle -------------------------------------------------------

def managed_running() -> bool:
    return _process is not None and _process.poll() is None


def _local_url(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


async def _wait_healthy(client: PocketBaseClient, timeout: float = HEALTH_TIMEOUT_SECONDS) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _process is not None and _process.poll() is not None:
            return False
        try:
            health = await client.health()
            if health.get("code") == 200 or health.get("message"):
                return True
        except PocketBaseError:
            pass
        await asyncio.sleep(0.25)
    return False


async def start_managed(db: Session) -> Dict[str, Any]:
    """Start the managed PocketBase process (idempotent)."""
    global _process

    settings = ConfigService(db).get_all_settings()
    if (settings.get("pb_mode") or "managed") != "managed":
        return {"started": False, "reason": "external mode"}

    if managed_running():
        return {"started": True, "url": (settings.get("pb_url") or "").strip()}

    if not is_binary_present():
        return {
            "started": False,
            "reason": "PocketBase binary is not installed — use the Download button.",
        }

    try:
        port = int(settings.get("pb_port") or 7001)
    except (TypeError, ValueError):
        raise PocketBaseRuntimeError(f"Invalid PocketBase port in settings: {settings.get('pb_port')!r}.")
    if not (1024 <= port <= 65535):
        raise PocketBaseRuntimeError(f"PocketBase port {port} is out of range (1024-65535).")
    if _port_in_use(port):
        raise PocketBaseRuntimeError(
            f"PocketBase port {port} is already in use. Stop the conflicting process, or start Anita with another CMS/PocketBase port pair."
        )
    url = _local_url(port)

    creds = ensure_service_credentials(db)
    PB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    upsert_service_superuser(creds["email"], creds["password"])

    log_handle = open(PB_LOG_FILE, "ab")
    try:
        _process = subprocess.Popen(
            [str(binary_path()), "serve", f"--http=127.0.0.1:{port}", f"--dir={PB_DATA_DIR}"],
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            cwd=str(BASE_DIR),
        )
    except Exception as exc:
        raise PocketBaseRuntimeError(f"Failed to launch PocketBase: {exc}") from exc
    finally:
        log_handle.close()

    # Persist the URL the runtime actually uses.
    if (settings.get("pb_url") or "").strip() != url:
        crud.save_setting(db, "pb_url", url)
    if settings.get("pb_port") != port:
        crud.save_setting(db, "pb_port", port)
    clear_client_cache()

    client = PocketBaseClient(url, creds["email"], creds["password"])
    if not await _wait_healthy(client):
        stop_managed()
        raise PocketBaseRuntimeError("PocketBase did not become healthy in time.")

    try:
        await ensure_media_collection(client)
    except PocketBaseError as exc:
        stop_managed()
        raise PocketBaseRuntimeError(f"Failed to ensure media collection: {exc}") from exc

    try:
        await ensure_posts_collection(client)
    except PocketBaseError as exc:
        stop_managed()
        raise PocketBaseRuntimeError(f"Failed to ensure posts collection: {exc}") from exc

    # First-run template content: media + posts from the DB template's seed manifest.
    try:
        from services.template_seed import seed_template_if_pending
        seeded = await seed_template_if_pending(db, client)
        if seeded.get("seeded"):
            print(f"[Template] Seeded {seeded.get('media_created', 0)} media file(s) and {seeded.get('posts_created', 0)} post(s).")
    except Exception as exc:
        print(f"[Template] Content seeding skipped: {exc}")

    return {"started": True, "url": url, "port": port}


def stop_managed() -> None:
    global _process
    proc = _process
    _process = None
    if proc is None:
        return
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


async def restart_managed(db: Session) -> Dict[str, Any]:
    settings = ConfigService(db).get_all_settings()
    if (settings.get("pb_mode") or "managed") != "managed":
        raise PocketBaseRuntimeError("Restart is only available in managed mode.")
    stop_managed()
    return await start_managed(db)


async def reset_credentials(db: Session) -> Dict[str, Any]:
    settings = ConfigService(db).get_all_settings()
    if (settings.get("pb_mode") or "managed") != "managed":
        raise PocketBaseRuntimeError("Credential reset is only available in managed mode.")
    if not is_binary_present():
        raise PocketBaseRuntimeError("PocketBase binary is not installed.")

    was_running = managed_running()
    if was_running:
        stop_managed()

    email = (settings.get("pb_admin_email") or "").strip() or SERVICE_EMAIL_DEFAULT
    password = _generate_password()
    PB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    upsert_service_superuser(email, password)
    crud.save_setting(db, "pb_admin_email", email)
    crud.save_setting(db, "pb_admin_password", password)
    clear_client_cache()

    restarted = False
    if was_running:
        await start_managed(db)
        restarted = True
    return {"email": email, "restarted": restarted}


# -- status -----------------------------------------------------------------

async def status(db: Session) -> Dict[str, Any]:
    settings = ConfigService(db).get_all_settings()
    mode = settings.get("pb_mode") or "managed"
    url = (settings.get("pb_url") or "").strip()
    email = (settings.get("pb_admin_email") or "").strip()
    password = settings.get("pb_admin_password") or ""
    configured = bool(url and email and password)

    reachable = False
    error: Optional[str] = None
    if configured:
        try:
            client = get_client_for_settings(settings)
            await client.health()
            await client.check_auth()
            reachable = True
        except PocketBaseError as exc:
            error = str(exc)

    return {
        "mode": mode,
        "configured": configured,
        "binary_present": is_binary_present(),
        "running": managed_running(),
        "reachable": reachable,
        "version": installed_version(),
        "url": url,
        "public_url": (settings.get("pb_public_url") or "").strip() or url,
        "superuser_email": email,
        "error": error,
    }
