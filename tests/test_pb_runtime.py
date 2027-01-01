# tests/test_pb_runtime.py

import asyncio
import hashlib
import subprocess

import pytest

from data import models
from services import pb_runtime
from src import pb_manifest
from tests.helpers import add_setting


def _setting(db, key):
    row = db.query(models.Setting).filter(models.Setting.key == key).first()
    return row.value if row else None


def test_manifest_hashes_are_valid_sha256_and_urls_point_to_release():
    for key, asset in pb_manifest.ASSETS.items():
        assert len(asset["sha256"]) == 64, key
        int(asset["sha256"], 16)
        assert asset["asset"].startswith(f"pocketbase_{pb_manifest.PB_VERSION}_")
        assert pb_manifest.download_url(key).endswith("/" + asset["asset"])
        assert f"/releases/download/{pb_manifest.PB_TAG}/" in pb_manifest.download_url(key)


def test_platform_key_mapping():
    assert pb_manifest.platform_key("win32", "AMD64") == "windows_amd64"
    assert pb_manifest.platform_key("linux", "x86_64") == "linux_amd64"
    assert pb_manifest.platform_key("darwin", "arm64") == "darwin_arm64"
    assert pb_manifest.platform_key("freebsd", "amd64") is None
    assert pb_manifest.platform_key("win32", "sparc") is None


def test_verify_sha256_accepts_match_and_refuses_mismatch():
    data = b"pocketbase-binary"
    good = hashlib.sha256(data).hexdigest()
    pb_runtime.verify_sha256(data, good)  # no raise
    with pytest.raises(pb_runtime.PocketBaseRuntimeError):
        pb_runtime.verify_sha256(data, "0" * 64)


def test_status_reports_missing_binary_without_touching_network(client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(pb_runtime, "PB_DIR", tmp_path / "pocketbase")
    monkeypatch.setattr(pb_runtime, "PB_DATA_DIR", tmp_path / "pb_data")
    add_setting(db_session, "pb_mode", "managed")
    db_session.commit()

    status = asyncio.run(pb_runtime.status(db_session))
    assert status["mode"] == "managed"
    assert status["binary_present"] is False
    assert status["running"] is False
    assert status["reachable"] is False
    assert status["configured"] is False


def test_ensure_service_credentials_generates_once(db_session):
    creds = pb_runtime.ensure_service_credentials(db_session)
    assert creds["email"] == "anita@anita.local"
    assert len(creds["password"]) >= 20
    assert _setting(db_session, "pb_admin_email") == creds["email"]
    assert _setting(db_session, "pb_admin_password") == creds["password"]

    again = pb_runtime.ensure_service_credentials(db_session)
    assert again == creds


def test_upsert_service_superuser_builds_cli_command(tmp_path, monkeypatch):
    binary = tmp_path / pb_runtime.binary_name()
    binary.write_bytes(b"fake")
    monkeypatch.setattr(pb_runtime, "PB_DIR", tmp_path)
    monkeypatch.setattr(pb_runtime, "PB_DATA_DIR", tmp_path / "pb_data")

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(pb_runtime.subprocess, "run", fake_run)
    pb_runtime.upsert_service_superuser("anita@anita.local", "pw123")

    cmd = captured["cmd"]
    assert cmd[1:3] == ["superuser", "upsert"]
    assert "anita@anita.local" in cmd and "pw123" in cmd
    assert "--dir" in cmd


def test_upsert_service_superuser_raises_on_cli_failure(tmp_path, monkeypatch):
    binary = tmp_path / pb_runtime.binary_name()
    binary.write_bytes(b"fake")
    monkeypatch.setattr(pb_runtime, "PB_DIR", tmp_path)
    monkeypatch.setattr(pb_runtime, "PB_DATA_DIR", tmp_path / "pb_data")
    monkeypatch.setattr(
        pb_runtime.subprocess, "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="nope"),
    )
    with pytest.raises(pb_runtime.PocketBaseRuntimeError):
        pb_runtime.upsert_service_superuser("a@b.c", "pw")


def test_start_managed_skips_in_external_mode(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(pb_runtime, "PB_DIR", tmp_path / "pocketbase")
    add_setting(db_session, "pb_mode", "external")
    db_session.commit()
    result = asyncio.run(pb_runtime.start_managed(db_session))
    assert result["started"] is False
    assert "external" in result["reason"].lower()


def test_start_managed_without_binary_points_at_download_button(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(pb_runtime, "PB_DIR", tmp_path / "pocketbase")
    result = asyncio.run(pb_runtime.start_managed(db_session))
    assert result["started"] is False
    assert "download" in result["reason"].lower()


def test_stop_managed_is_safe_when_not_running():
    pb_runtime.stop_managed()
    assert pb_runtime.managed_running() is False
