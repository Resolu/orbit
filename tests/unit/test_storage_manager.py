"""Unit tests for the StorageManager (prompt 01-06 §8).

Scenarios: provisioning (idempotent, correct descriptor), path isolation
(STOR-001: escape attempts refused **and** journalised), explicit purge
(DATA-001: confirmation flag mandatory, journalised, limited to the plugin
space), startup purge of ``tmp/`` (STOR-004, locked-file tolerance) and
backups (SQLite backup API for the internal and plugin databases).
"""

from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from orbit.core.storage.core_db import CoreDatabase
from orbit.core.storage.errors import (
    StorageIsolationError,
    StorageManagerError,
    StoragePurgeNotConfirmedError,
)
from orbit.core.storage.manager import StorageManager


@pytest.fixture
async def manager(home: Path) -> AsyncIterator[StorageManager]:
    manager = StorageManager(home)
    await manager.start()
    try:
        yield manager
    finally:
        await manager.stop()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "orbit-home"


class TestProvisioning:
    async def test_provision_creates_the_plugin_data_space(
        self, manager: StorageManager, home: Path
    ) -> None:
        space = manager.provision("demo-plugin")
        root = home / "data" / "plugins" / "demo-plugin"
        assert space.root == root
        assert root.is_dir()
        assert space.storage_db_path == root / "storage.db"
        assert space.config_path == root / "config.toml"
        assert space.secrets_path == root / "secrets.enc"
        assert space.tmp_dir == root / "tmp"
        assert not space.tmp_dir.exists()  # tmp/ is created on demand

    async def test_provision_is_idempotent(self, manager: StorageManager, home: Path) -> None:
        first = manager.provision("demo-plugin")
        marker = home / "data" / "plugins" / "demo-plugin" / "storage.db"
        marker.write_bytes(b"existing data")
        second = manager.provision("demo-plugin")
        assert second.root == first.root
        assert marker.read_bytes() == b"existing data"  # nothing wiped

    async def test_provision_rejects_invalid_plugin_ids(self, manager: StorageManager) -> None:
        for bad_id in ("../escape", "UPPER", "", "with_underscore", ".hidden"):
            with pytest.raises(StorageManagerError):
                manager.provision(bad_id)

    async def test_space_size_reports_existing_files(
        self, manager: StorageManager, home: Path
    ) -> None:
        manager.provision("demo-plugin")
        db_path = home / "data" / "plugins" / "demo-plugin" / "storage.db"
        db_path.write_bytes(b"x" * 2048)
        space = manager.provision("demo-plugin")
        assert space.size_bytes() >= 2048

    async def test_provision_adopts_an_existing_space(
        self, manager: StorageManager, home: Path
    ) -> None:
        # DATA-001 / prompt §12: data exist as soon as the plugin is
        # installed, even before any provisioning call — provision must adopt
        # (not wipe) an existing space.
        root = home / "data" / "plugins" / "legacy"
        root.mkdir(parents=True)
        (root / "config.toml").write_text('value = "kept"\n')
        space = manager.provision("legacy")
        assert space.config_path.read_text() == 'value = "kept"\n'


class TestIsolation:
    async def test_parent_escape_is_refused_and_journalised(
        self,
        manager: StorageManager,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with (
            caplog.at_level(logging.WARNING, logger="orbit.core.storage"),
            pytest.raises(StorageIsolationError),
        ):
            manager.resolve_plugin_path("demo", "../outside.txt")
        assert any("STOR-001" in record.getMessage() for record in caplog.records)

    async def test_absolute_path_is_refused(self, manager: StorageManager) -> None:
        with pytest.raises(StorageIsolationError):
            manager.resolve_plugin_path("demo", "/etc/passwd")

    async def test_deep_parent_escape_is_refused(self, manager: StorageManager) -> None:
        with pytest.raises(StorageIsolationError):
            manager.resolve_plugin_path("demo", "sub/dir/../../../etc/passwd")

    async def test_symlink_escape_is_refused_on_the_resolved_path(
        self, manager: StorageManager, home: Path
    ) -> None:
        manager.provision("demo")
        outside = home / "outside-secret.txt"
        outside.write_text("secret")
        link = home / "data" / "plugins" / "demo" / "innocent"
        link.symlink_to(outside)
        with pytest.raises(StorageIsolationError):
            manager.resolve_plugin_path("demo", "innocent/inside.txt")

    async def test_symlink_pointing_outside_the_space_itself_is_refused(
        self, manager: StorageManager, home: Path
    ) -> None:
        manager.provision("demo")
        outside = home / "outside-file.txt"
        outside.write_text("secret")
        link = home / "data" / "plugins" / "demo" / "link.db"
        link.symlink_to(outside)
        with pytest.raises(StorageIsolationError):
            manager.resolve_plugin_path("demo", "link.db")

    async def test_legitimate_relative_path_is_resolved_inside_the_space(
        self, manager: StorageManager, home: Path
    ) -> None:
        resolved = manager.resolve_plugin_path("demo", "storage.db")
        assert resolved == home / "data" / "plugins" / "demo" / "storage.db"

    async def test_escape_attempt_from_the_tmp_space_is_refused(
        self, manager: StorageManager
    ) -> None:
        with pytest.raises(StorageIsolationError):
            manager.resolve_plugin_path("demo", "tmp/../../core/orbit.db")


class TestPurge:
    async def test_purge_without_confirmation_is_refused(
        self,
        manager: StorageManager,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        manager.provision("demo")
        with (
            caplog.at_level(logging.WARNING, logger="orbit.core.storage"),
            pytest.raises(StoragePurgeNotConfirmedError),
        ):
            manager.purge("demo")
        assert (manager.paths.data_dir / "plugins" / "demo").is_dir()
        assert any("DATA-001" in record.getMessage() for record in caplog.records)

    async def test_purge_with_confirmation_removes_only_the_plugin_space(
        self, manager: StorageManager, caplog: pytest.LogCaptureFixture
    ) -> None:
        manager.provision("demo")
        core_db = manager.paths.data_dir / "core" / "orbit.db"
        assert core_db.exists()
        with caplog.at_level(logging.INFO, logger="orbit.core.storage"):
            manager.purge("demo", confirmed=True)
        assert not (manager.paths.data_dir / "plugins" / "demo").exists()
        assert core_db.exists()  # data/core/ is never touched (arch. 15 §6)
        assert any("purge" in record.getMessage().lower() for record in caplog.records)

    async def test_purge_of_an_absent_space_is_an_explicit_no_op(
        self, manager: StorageManager
    ) -> None:
        manager.purge("never-provisioned", confirmed=True)  # idempotent

    async def test_purge_cannot_target_data_core(self, manager: StorageManager) -> None:
        # Plugin identifiers are validated, so no purge target can ever
        # resolve to data/core/ (arch. 15 §6).
        with pytest.raises(StorageManagerError):
            manager.purge("../core", confirmed=True)


class TestTmpPurge:
    async def test_tmp_directories_are_purged_at_startup(self, home: Path) -> None:
        first = StorageManager(home)
        await first.start()
        first.provision("demo")
        tmp_dir = home / "data" / "plugins" / "demo" / "tmp"
        tmp_dir.mkdir()
        (tmp_dir / "leftover.bin").write_bytes(b"junk")
        (tmp_dir / "nested").mkdir()
        (tmp_dir / "nested" / "deep.txt").write_text("junk")
        await first.stop()

        restarted = StorageManager(home)
        await restarted.start()
        try:
            assert list(tmp_dir.rglob("*")) == []
            assert tmp_dir.is_dir()  # the directory itself remains
        finally:
            await restarted.stop()

    async def test_locked_tmp_file_does_not_block_startup(
        self,
        home: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        tmp_dir = home / "data" / "plugins" / "demo" / "tmp"
        tmp_dir.mkdir(parents=True)
        locked = tmp_dir / "locked.bin"
        locked.write_bytes(b"busy")
        free = tmp_dir / "free.bin"
        free.write_bytes(b"free")

        original_unlink = os.unlink

        def failing_unlink(path: str, *args: object, **kwargs: object) -> None:
            if Path(path) == locked:
                msg = "file busy (simulated lock)"
                raise PermissionError(msg)
            original_unlink(path)  # type: ignore[arg-type]

        monkeypatch.setattr("orbit.core.storage.manager.os.unlink", failing_unlink)
        restarted = StorageManager(home)
        with caplog.at_level(logging.WARNING, logger="orbit.core.storage"):
            await restarted.start()  # must not raise (STOR-004)
        try:
            assert free.exists() is False
            assert locked.exists()  # skipped, warned about
            assert any("tmp" in r.getMessage().lower() for r in caplog.records)
        finally:
            await restarted.stop()


class TestBackups:
    async def test_plugin_backup_is_a_coherent_restorable_copy(
        self, manager: StorageManager, home: Path
    ) -> None:
        manager.provision("demo")
        db_path = home / "data" / "plugins" / "demo" / "storage.db"
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE items (name TEXT)")
        conn.execute("INSERT INTO items VALUES ('kept')")
        conn.commit()
        conn.close()

        handle = manager.backup("demo")
        assert handle.plugin_id == "demo"
        assert handle.path.exists()
        assert handle.path.is_relative_to(home / "backups")

        restored = sqlite3.connect(handle.path / "storage.db")
        try:
            rows = restored.execute("SELECT name FROM items").fetchall()
            assert rows == [("kept",)]
        finally:
            restored.close()

    async def test_plugin_backup_without_storage_db_still_copies_other_files(
        self, manager: StorageManager
    ) -> None:
        manager.provision("demo")
        (manager.paths.data_dir / "plugins" / "demo" / "config.toml").write_text('a = "b"\n')
        handle = manager.backup("demo")
        assert (handle.path / "config.toml").read_text() == 'a = "b"\n'

    async def test_plugin_backup_of_an_unprovisioned_plugin_is_refused(
        self, manager: StorageManager
    ) -> None:
        with pytest.raises(StorageManagerError):
            manager.backup("ghost")

    async def test_core_database_backup(self, manager: StorageManager, home: Path) -> None:
        db = manager.core_database
        assert isinstance(db, CoreDatabase)
        db.documents.set("plugin_registry", "demo", {"state": "active"})
        backup_path = manager.backup_core()
        assert backup_path.exists()
        assert backup_path.is_relative_to(home / "backups")
        restored = sqlite3.connect(backup_path)
        try:
            row = restored.execute("SELECT document FROM kv_documents WHERE key='demo'").fetchone()
            assert row is not None and "active" in str(row[0])
        finally:
            restored.close()

    async def test_backups_live_outside_data(self, manager: StorageManager) -> None:
        backup_path = manager.backup_core()
        assert not backup_path.is_relative_to(manager.paths.data_dir)


class TestManagerLifecycle:
    async def test_stop_closes_the_internal_database(
        self, manager: StorageManager, home: Path
    ) -> None:
        db_path = home / "data" / "core" / "orbit.db"
        await manager.stop()
        assert not CoreDatabase.is_open(db_path)
        await manager.start()  # restartable

    async def test_unwritable_core_directory_is_an_explicit_error(self, home: Path) -> None:
        core_dir = home / "data" / "core"
        core_dir.mkdir(parents=True)
        core_dir.chmod(0o500)
        manager = StorageManager(home)
        try:
            with pytest.raises(StorageManagerError, match="writ"):
                await manager.start()
        finally:
            core_dir.chmod(0o700)
            await manager.stop()
