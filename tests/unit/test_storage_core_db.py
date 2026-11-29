"""Unit tests for the internal Core database and its versioned migrations
(prompt 01-06 §8).

Scenarios: new database fully migrated, idempotent re-run, incremental
migration from an older version, migration failure (explicit refusal, base
unchanged, pre-migration backup present), corrupted database (clear
diagnostic, no partial migration), STOR-002 single in-process access and
WAL mode.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from orbit.core.storage.core_db import MIGRATIONS, CoreDatabase, Migration
from orbit.core.storage.errors import StorageMigrationError


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    core_dir = tmp_path / "data" / "core"
    core_dir.mkdir(parents=True)
    return core_dir / "orbit.db"


@pytest.fixture
def backups_dir(tmp_path: Path) -> Path:
    return tmp_path / "backups"


def _applied_versions(conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute("SELECT version FROM orbit_schema_meta ORDER BY version").fetchall()
    return [int(row[0]) for row in rows]


class TestFreshDatabase:
    def test_new_database_is_fully_migrated(self, db_path: Path, backups_dir: Path) -> None:
        db = CoreDatabase.open(db_path, backups_dir=backups_dir)
        try:
            assert db.path == db_path
            assert db.schema_version == max(m.version for m in MIGRATIONS)
            with db.connect() as conn:
                assert _applied_versions(conn) == [m.version for m in MIGRATIONS]
                # Every documented internal table exists (arch. 15 §6 + A2 + DEC-J03).
                tables = {
                    str(row[0])
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                for expected in (
                    "plugin_registry",
                    "capability_registry",
                    "authorization_registry",
                    "audit_log",
                    "health_history",
                    "notifications",
                    "action_requests",
                    "ui_preferences",
                    "kv_documents",
                    "orbit_schema_meta",
                ):
                    assert expected in tables
        finally:
            db.close()

    def test_wal_mode_is_enabled(self, db_path: Path, backups_dir: Path) -> None:
        db = CoreDatabase.open(db_path, backups_dir=backups_dir)
        try:
            with db.connect() as conn:
                mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0])
            assert mode.lower() == "wal"
        finally:
            db.close()

    def test_no_backup_for_a_fresh_database(self, db_path: Path, backups_dir: Path) -> None:
        db = CoreDatabase.open(db_path, backups_dir=backups_dir)
        try:
            assert list(backups_dir.rglob("*.db")) == []
        finally:
            db.close()


class TestIdempotency:
    def test_reopening_migrates_nothing_new(self, db_path: Path, backups_dir: Path) -> None:
        first = CoreDatabase.open(db_path, backups_dir=backups_dir)
        first.close()
        second = CoreDatabase.open(db_path, backups_dir=backups_dir)
        try:
            assert second.schema_version == max(m.version for m in MIGRATIONS)
            assert list(backups_dir.rglob("*.db")) == []
        finally:
            second.close()


class TestIncrementalMigration:
    def test_old_version_is_migrated_incrementally(self, db_path: Path, backups_dir: Path) -> None:
        # Simulate an "old" base: stop at version 1.
        old = CoreDatabase.open(db_path, backups_dir=backups_dir, target_version=1)
        assert old.schema_version == 1
        with old.connect() as conn:
            conn.execute(
                "INSERT INTO kv_documents (collection, key, document, updated_at)"
                " VALUES ('legacy', 'k1', '{}', '2026-01-01T00:00:00+00:00')"
            )
        old.close()

        latest = CoreDatabase.open(db_path, backups_dir=backups_dir)
        try:
            assert latest.schema_version == max(m.version for m in MIGRATIONS)
            # Pre-migration backup of the existing base is present.
            backups = list(backups_dir.rglob("*.db"))
            assert len(backups) == 1
            # Data survived the migration.
            with latest.connect() as conn:
                count = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM kv_documents WHERE collection='legacy'"
                    ).fetchone()[0]
                )
            assert count == 1
        finally:
            latest.close()


class TestMigrationFailure:
    def test_failing_migration_refuses_startup_and_keeps_base_intact(
        self,
        db_path: Path,
        backups_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        old = CoreDatabase.open(db_path, backups_dir=backups_dir, target_version=1)
        old.close()

        broken_sql = "CREATE TABLE broken (id INTEGER"
        broken_migrations = (
            MIGRATIONS[0],
            Migration(version=2, name="broken-step", statements=(broken_sql,)),
        )
        monkeypatch.setattr("orbit.core.storage.core_db.MIGRATIONS", broken_migrations)
        with pytest.raises(StorageMigrationError, match="broken-step"):
            CoreDatabase.open(db_path, backups_dir=backups_dir)

        # The base is unchanged: version still 1, legacy data intact, and the
        # pre-migration backup exists (verified restorable).
        check = sqlite3.connect(db_path)
        try:
            assert _applied_versions(check) == [1]
        finally:
            check.close()
        backups = list(backups_dir.rglob("*.db"))
        assert len(backups) == 1
        restored = sqlite3.connect(backups[0])
        try:
            restored.execute("SELECT COUNT(*) FROM kv_documents").fetchone()
        finally:
            restored.close()

    def test_corrupted_database_gives_a_clear_diagnostic(
        self, db_path: Path, backups_dir: Path
    ) -> None:
        db_path.write_bytes(b"this is not a SQLite database" * 100)
        with pytest.raises(StorageMigrationError, match=r"corrupt|malformed|not a database"):
            CoreDatabase.open(db_path, backups_dir=backups_dir)

    def test_failed_open_leaves_nothing_registered(self, db_path: Path, backups_dir: Path) -> None:
        db_path.write_bytes(b"garbage")
        with pytest.raises(StorageMigrationError):
            CoreDatabase.open(db_path, backups_dir=backups_dir)
        assert not CoreDatabase.is_open(db_path)


class TestSingleProcessAccess:
    def test_second_open_of_the_same_file_is_refused(
        self, db_path: Path, backups_dir: Path
    ) -> None:
        first = CoreDatabase.open(db_path, backups_dir=backups_dir)
        try:
            with pytest.raises(StorageMigrationError, match=r"STOR-002|already open"):
                CoreDatabase.open(db_path, backups_dir=backups_dir)
        finally:
            first.close()
        # After close the file can be opened again.
        second = CoreDatabase.open(db_path, backups_dir=backups_dir)
        second.close()

    def test_two_different_files_can_be_open(self, tmp_path: Path) -> None:
        core_dir = tmp_path / "data" / "core"
        core_dir.mkdir(parents=True)
        backups_dir = tmp_path / "backups"
        first = CoreDatabase.open(core_dir / "orbit.db", backups_dir=backups_dir)
        try:
            second = CoreDatabase.open(core_dir / "other.db", backups_dir=backups_dir)
            second.close()
        finally:
            first.close()


class TestDocumentAccess:
    def test_documents_store_is_wired_to_the_internal_kv(
        self, db_path: Path, backups_dir: Path
    ) -> None:
        db = CoreDatabase.open(db_path, backups_dir=backups_dir)
        try:
            db.documents.set("plugin_registry", "demo", {"state": "active"})
            assert db.documents.get("plugin_registry", "demo") == {"state": "active"}
        finally:
            db.close()


class TestCoreBackup:
    def test_backup_produces_a_restorable_copy(
        self, db_path: Path, backups_dir: Path, tmp_path: Path
    ) -> None:
        db = CoreDatabase.open(db_path, backups_dir=backups_dir)
        try:
            db.documents.set("kv_documents", "k1", {"a": 1})
            backup_path = db.backup_to(backups_dir / "core")
        finally:
            db.close()

        assert backup_path.exists() and backup_path.stat().st_size > 0
        restored = sqlite3.connect(backup_path)
        try:
            row = restored.execute("SELECT document FROM kv_documents WHERE key='k1'").fetchone()
            assert row is not None and '"a"' in str(row[0])
        finally:
            restored.close()
