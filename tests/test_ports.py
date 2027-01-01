"""Port pairing: CMS port + PocketBase = CMS + 1000, interactive defaults 6001/7001, loud conflicts."""
import asyncio

import pytest

import main as main_module
from data import models
from services import pb_runtime
from tests.helpers import add_setting


def _iters(*values):
    it = iter(values)
    return lambda prompt="": next(it)


def _setting(db, key):
    row = db.query(models.Setting).filter(models.Setting.key == key).first()
    return row.value if row else None


# ── resolve_ports ─────────────────────────────────────────────────────

def test_cli_arg_pairs_pocketbase_with_cms_plus_1000():
    assert main_module.resolve_ports(["main.py", "6589"], {}) == (6589, 7589)
    assert main_module.resolve_ports(["main.py", "6001"], {}) == (6001, 7001)


@pytest.mark.parametrize("bad", ["abc", "80", "65000", "-1"])
def test_cli_arg_invalid_ports_raise(bad):
    with pytest.raises(ValueError):
        main_module.resolve_ports(["main.py", bad], {})


def test_interactive_defaults_are_6001_and_7001():
    out = []
    ports = main_module.resolve_ports(["main.py"], {}, ask=_iters("", ""), out=out.append)
    assert ports == (6001, 7001)
    assert out == []


def test_interactive_cms_change_moves_pocketbase_default():
    assert main_module.resolve_ports(["main.py"], {}, ask=_iters("6589", "")) == (6589, 7589)


def test_interactive_can_override_pocketbase_port():
    assert main_module.resolve_ports(["main.py"], {}, ask=_iters("6589", "7777")) == (6589, 7777)


def test_interactive_remembers_saved_pair():
    saved = {"anita_port": 6002, "pb_port": 7002}
    assert main_module.resolve_ports(["main.py"], saved, ask=_iters("", "")) == (6002, 7002)


def test_interactive_new_cms_ignores_stale_saved_pb():
    saved = {"anita_port": 6001, "pb_port": 7001}
    assert main_module.resolve_ports(["main.py"], saved, ask=_iters("6005", "")) == (6005, 7005)


def test_interactive_reprompts_on_bad_and_colliding_ports():
    out = []
    # bad cms, too-large cms, same-port pb -> then valid defaults
    ask = _iters("abc", "65000", "6001", "6001", "7001")
    ports = main_module.resolve_ports(["main.py"], {}, ask=ask, out=out.append)
    assert ports == (6001, 7001)
    assert any("must be a number" in m for m in out)
    assert any("already" in m or "cannot share" in m or "same port" in m for m in out)


# ── apply_port_settings ───────────────────────────────────────────────

def test_apply_port_settings_managed_writes_pair(db_session):
    add_setting(db_session, "pb_mode", "managed")
    db_session.commit()
    managed = main_module.apply_port_settings(db_session, 6589, 7589)
    assert managed is True
    assert _setting(db_session, "anita_port") == 6589
    assert _setting(db_session, "pb_port") == 7589
    assert _setting(db_session, "pb_url") == "http://127.0.0.1:7589"


def test_apply_port_settings_external_leaves_pb_alone(db_session):
    add_setting(db_session, "pb_mode", "external")
    add_setting(db_session, "pb_port", 9000)
    add_setting(db_session, "pb_url", "https://db.example.com")
    db_session.commit()
    managed = main_module.apply_port_settings(db_session, 6001, 7001)
    assert managed is False
    assert _setting(db_session, "anita_port") == 6001
    assert _setting(db_session, "pb_port") == 9000
    assert _setting(db_session, "pb_url") == "https://db.example.com"


def test_check_ports_available_reports_conflicts(monkeypatch):
    out = []
    monkeypatch.setattr(main_module, "is_port_in_use", lambda p: p == 7001)
    assert main_module.check_ports_available(6001, 7001, True, out=out.append) is False
    assert any("PocketBase port 7001" in m for m in out)

    out.clear()
    monkeypatch.setattr(main_module, "is_port_in_use", lambda p: True)
    assert main_module.check_ports_available(6001, 7001, True, out=out.append) is False
    assert any("CMS port 6001" in m for m in out) and any("PocketBase port 7001" in m for m in out)

    out.clear()
    # external mode ignores the PocketBase port (only CMS port is checked)
    monkeypatch.setattr(main_module, "is_port_in_use", lambda p: p == 7002)
    assert main_module.check_ports_available(6002, 7002, False, out=out.append) is True


# ── pb_runtime loud port errors ───────────────────────────────────────

def _fake_binary(tmp_path):
    pb_dir = tmp_path / "pocketbase"
    pb_dir.mkdir(parents=True, exist_ok=True)
    name = "pocketbase.exe" if pb_runtime.os.name == "nt" else "pocketbase"
    (pb_dir / name).write_bytes(b"fake")
    return pb_dir


def test_start_managed_errors_loudly_when_pb_port_busy(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(pb_runtime, "PB_DIR", _fake_binary(tmp_path))
    monkeypatch.setattr(pb_runtime, "_port_in_use", lambda p: True)
    add_setting(db_session, "pb_mode", "managed")
    add_setting(db_session, "pb_port", 7589)
    db_session.commit()

    with pytest.raises(pb_runtime.PocketBaseRuntimeError) as exc:
        asyncio.run(pb_runtime.start_managed(db_session))
    assert "7589" in str(exc.value) and "already in use" in str(exc.value)
    assert pb_runtime.managed_running() is False


def test_start_managed_rejects_invalid_pb_port(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(pb_runtime, "PB_DIR", _fake_binary(tmp_path))
    add_setting(db_session, "pb_mode", "managed")
    add_setting(db_session, "pb_port", "not-a-port")
    db_session.commit()

    with pytest.raises(pb_runtime.PocketBaseRuntimeError):
        asyncio.run(pb_runtime.start_managed(db_session))


# ── CLI auto-download of PocketBase ───────────────────────────────────

def test_ensure_pocketbase_binary_skips_when_present(monkeypatch):
    monkeypatch.setattr(pb_runtime, "is_binary_present", lambda: True)
    monkeypatch.setattr(pb_runtime, "download_binary", lambda: (_ for _ in ()).throw(AssertionError("downloaded")))
    out = []
    assert main_module.ensure_pocketbase_binary(True, out=out.append) is True
    assert out == []


def test_ensure_pocketbase_binary_downloads_when_missing(monkeypatch):
    monkeypatch.setattr(pb_runtime, "is_binary_present", lambda: False)
    called = []

    async def fake_download():
        called.append(True)
        return {"version": "0.40.6", "path": "/tmp/pocketbase"}

    monkeypatch.setattr(pb_runtime, "download_binary", fake_download)
    out = []
    assert main_module.ensure_pocketbase_binary(True, out=out.append) is True
    assert called == [True]
    assert any("downloading PocketBase" in m for m in out)
    assert any("installed" in m for m in out)


def test_ensure_pocketbase_binary_skips_external_mode(monkeypatch):
    monkeypatch.setattr(pb_runtime, "is_binary_present", lambda: (_ for _ in ()).throw(AssertionError("checked binary")))
    assert main_module.ensure_pocketbase_binary(False, out=[].append) is True


def test_ensure_pocketbase_binary_reports_download_failure(monkeypatch):
    monkeypatch.setattr(pb_runtime, "is_binary_present", lambda: False)

    async def boom():
        raise pb_runtime.PocketBaseRuntimeError("offline")

    monkeypatch.setattr(pb_runtime, "download_binary", boom)
    out = []
    assert main_module.ensure_pocketbase_binary(True, out=out.append) is False
    assert any("download failed" in m for m in out)
