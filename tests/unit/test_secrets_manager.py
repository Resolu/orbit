"""Unit tests of the Core encrypted secret store (prompt 08-02, OQ-07).

DEC-V25: OS keyring when available, Core-encrypted files otherwise. These
tests assert the minimum guarantee: values round-trip, are encrypted at rest
and never appear in clear in the store or in the logs.
"""

from __future__ import annotations

import logging
import stat
from pathlib import Path

import pytest

from orbit.core.secrets.manager import SecretsError, SecretsManager
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.unit


@pytest.fixture
async def secrets(tmp_path: Path) -> SecretsManager:
    storage = StorageManager(tmp_path / "home")
    await storage.start()
    manager = SecretsManager(storage)
    await manager.start()
    try:
        yield manager
    finally:
        await manager.stop()
        await storage.stop()


async def test_set_get_delete_roundtrip(secrets: SecretsManager) -> None:
    assert secrets.get("plugin-a", "token") is None
    secrets.set("plugin-a", "token", "value-123")
    assert secrets.get("plugin-a", "token") == "value-123"
    secrets.set("plugin-a", "token", "value-456")
    assert secrets.get("plugin-a", "token") == "value-456"
    assert secrets.delete("plugin-a", "token") is True
    assert secrets.delete("plugin-a", "token") is False
    assert secrets.get("plugin-a", "token") is None


async def test_values_are_encrypted_at_rest(secrets: SecretsManager, tmp_path: Path) -> None:
    sentinel = "plain-text-sentinel-08-02"
    secrets.set("plugin-a", "token", sentinel)
    space = secrets._storage.provision("plugin-a")
    raw = space.secrets_path.read_text(encoding="utf-8")
    assert sentinel not in raw
    assert "token" in raw  # the name is metadata, the value is encrypted
    mode = stat.S_IMODE(space.secrets_path.stat().st_mode)
    assert mode == 0o600
    key_file = tmp_path / "home" / "data" / "core" / "secrets.key"
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600


async def test_plugins_are_isolated(secrets: SecretsManager) -> None:
    secrets.set("plugin-a", "token", "a-value")
    secrets.set("plugin-b", "token", "b-value")
    assert secrets.get("plugin-a", "token") == "a-value"
    assert secrets.get("plugin-b", "token") == "b-value"
    secrets.delete("plugin-a", "token")
    assert secrets.get("plugin-b", "token") == "b-value"


async def test_value_never_logged(
    secrets: SecretsManager, caplog: pytest.LogCaptureFixture
) -> None:
    sentinel = "never-logged-sentinel"
    caplog.set_level(logging.DEBUG)
    secrets.set("plugin-a", "token", sentinel)
    assert secrets.get("plugin-a", "token") == sentinel
    assert sentinel not in caplog.text


async def test_invalid_name_is_refused(secrets: SecretsManager) -> None:
    with pytest.raises(SecretsError):
        secrets.set("plugin-a", "../escape", "value")
    with pytest.raises(SecretsError):
        secrets.get("plugin-a", "")


# --- Prompt 11-01: hardening (rotation, backends, masking, audit) --------------


class _FakeKeyring:
    """Minimal in-memory OS keyring double (no backend on CI)."""

    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.values.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.values[(service, username)] = password


async def test_keyring_backend_is_preferred_when_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import orbit.core.secrets.manager as manager_module

    fake = _FakeKeyring()
    monkeypatch.setattr(manager_module, "_keyring", fake)
    storage = StorageManager(tmp_path / "home")
    await storage.start()
    manager = SecretsManager(storage)
    await manager.start()
    try:
        assert manager.backend == "keyring"
        manager.set("plugin-a", "token", "keyring-value")
        assert manager.get("plugin-a", "token") == "keyring-value"
        # The master key lives in the keyring, not in a Core key file.
        assert not (tmp_path / "home" / "data" / "core" / "secrets.key").exists()
        assert fake.values
    finally:
        await manager.stop()
        await storage.stop()


async def test_keyfile_fallback_when_no_keyring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import orbit.core.secrets.manager as manager_module

    monkeypatch.setattr(manager_module, "_keyring", None)
    storage = StorageManager(tmp_path / "home")
    await storage.start()
    manager = SecretsManager(storage)
    await manager.start()
    try:
        assert manager.backend == "keyfile"
        manager.set("plugin-a", "token", "fallback-value")
        assert manager.get("plugin-a", "token") == "fallback-value"
        key_file = tmp_path / "home" / "data" / "core" / "secrets.key"
        assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    finally:
        await manager.stop()
        await storage.stop()


async def test_no_secret_value_in_clear_anywhere_on_disk(
    secrets: SecretsManager, tmp_path: Path
) -> None:
    sentinel = "disk-scan-sentinel-11-01"
    secrets.set("plugin-a", "token", sentinel)
    assert secrets.get("plugin-a", "token") == sentinel
    for path in (tmp_path / "home").rglob("*"):
        if path.is_file():
            assert sentinel.encode() not in path.read_bytes(), f"clear secret in {path}"


async def test_master_key_rotation_reencrypts_every_store(
    secrets: SecretsManager, tmp_path: Path
) -> None:
    secrets.set("plugin-a", "token", "value-a")
    secrets.set("plugin-b", "token", "value-b")
    store_a = secrets._storage.provision("plugin-a").secrets_path
    before = store_a.read_text(encoding="utf-8")
    key_file = tmp_path / "home" / "data" / "core" / "secrets.key"
    old_key = key_file.read_bytes()

    assert secrets.rotate_master_key() == 2

    assert key_file.read_bytes() != old_key
    assert store_a.read_text(encoding="utf-8") != before
    assert secrets.get("plugin-a", "token") == "value-a"
    assert secrets.get("plugin-b", "token") == "value-b"


async def test_per_plugin_rotation_keeps_values(secrets: SecretsManager) -> None:
    secrets.set("plugin-a", "token", "value-a")
    assert secrets.rotate("plugin-a") == 1
    assert secrets.get("plugin-a", "token") == "value-a"


async def test_accesses_are_audited_without_the_value(tmp_path: Path) -> None:
    from orbit.core.permissions.audit import AuditAction, AuditLog

    storage = StorageManager(tmp_path / "home")
    await storage.start()
    audit = AuditLog(storage)
    await audit.start()
    manager = SecretsManager(storage, audit_log=audit)
    await manager.start()
    sentinel = "audited-secret-sentinel"
    try:
        manager.set("plugin-a", "token", sentinel)
        assert manager.get("plugin-a", "token") == sentinel
        manager.delete("plugin-a", "token")
        entries = audit.query(principal="plugin:plugin-a")
    finally:
        await manager.stop()
        await audit.stop()
        await storage.stop()
    actions = [entry.action for entry in entries]
    assert AuditAction.SECRET_WRITTEN.value in actions
    assert AuditAction.SECRET_READ.value in actions
    assert AuditAction.SECRET_DELETED.value in actions
    for entry in entries:
        assert sentinel not in str(entry.details)
        assert sentinel not in entry.object


async def test_read_secret_is_registered_for_masking(secrets: SecretsManager) -> None:
    from orbit.core.logging.redaction import mask_text

    sentinel = "masked-secret-sentinel-11-01"
    secrets.set("plugin-a", "token", sentinel)
    assert secrets.get("plugin-a", "token") == sentinel
    assert mask_text(f"accidental leak: {sentinel}") == "accidental leak: [REDACTED]"
