"""StorageManager of the Orbit Core (prompt 01-06, arch. 03 §1
``IStorageManager``).

Responsibilities (CORE-001: one responsibility per component):

- **provision** (STOR-001): create/isolate the durable data space
  ``data/plugins/<id>/`` of a plugin (arch. 15 §1, DEC-V17, GLOB-005) and
  return its descriptor; idempotent and replayable.
- **isolation** (STOR-001): every path resolution is validated on the
  **resolved** path (symlinks included) and any escape attempt — ``..``,
  absolute path, symlink leaving the space, foreign plugin space — is refused
  **and journalised**. At this stage the guarantee covers the internal Core
  uses; its application at the SDK boundary comes with the proxys (phase 03).
- **purge** (DATA-001, LC-008): an explicit, journalised, irreversible action
  that requires an explicit ``confirmed=True`` flag from the calling code; it
  can only ever target a plugin space under ``data/plugins/`` — never
  ``data/core/``.
- **tmp purge** (STOR-004): ``data/plugins/*/tmp/`` is purged at every Orbit
  startup, before the components and plugins start; a locked file is skipped
  with a journalised warning and never blocks the startup.
- **backups** (arch. 15 §4): coherent copies via the SQLite backup API for
  the internal base and the plugin ``storage.db``, written under
  ``<orbit-home>/backups/`` (outside ``data/``).
- **internal database** (DEC-P09): owns the ``data/core/orbit.db``
  :class:`CoreDatabase` (versioned migrations, document/KV store) that the
  future registries consume through the KV contract alone (CORE-003).

**Concurrency guarantees (STOR-002)**: storage is mono-process. The Core holds
the only SQLite connection of each database file in the process (enforced by
the open-file registry of :class:`CoreDatabase`); the future subprocess
plugins will access their storage through the IPC layer (phase 03, prompt
03-05), never through a direct file connection from a second process.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from orbit.core.services import Service
from orbit.core.storage.core_db import CoreDatabase
from orbit.core.storage.errors import (
    StorageIsolationError,
    StorageManagerError,
    StoragePurgeNotConfirmedError,
)

__all__ = [
    "BACKUPS_DIR_NAME",
    "DATA_DIR_NAME",
    "BackupHandle",
    "PluginDataSpace",
    "StorageLayout",
    "StorageManager",
]

logger = logging.getLogger("orbit.core.storage")

#: Subdirectory of ``ORBIT_HOME`` holding all durable data (arch. 02 §3).
DATA_DIR_NAME: str = "data"

#: Backup area, outside ``data/`` (prompt 01-06 §5.7).
BACKUPS_DIR_NAME: str = "backups"

#: Valid plugin identifiers (arch. 05 §3; same rule as the ConfigurationManager
#: and the LoggingSystem — duplicated intentionally to keep the components
#: decoupled).
_PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")


def _validate_plugin_id(plugin_id: str) -> str:
    if not _PLUGIN_ID_RE.fullmatch(plugin_id):
        msg = (
            f"Invalid plugin identifier {plugin_id!r}: expected a lowercase "
            "identifier matching ^[a-z][a-z0-9-]{0,62}$"
        )
        raise StorageManagerError(msg)
    return plugin_id


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _backup_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")


@dataclass(frozen=True)
class StorageLayout:
    """Resolved locations of the storage areas under the Orbit home."""

    home: Path

    @property
    def data_dir(self) -> Path:
        """``<orbit-home>/data``."""
        return self.home / DATA_DIR_NAME

    @property
    def core_data_dir(self) -> Path:
        """``<orbit-home>/data/core`` (internal Core database only)."""
        return self.data_dir / "core"

    @property
    def core_db_path(self) -> Path:
        """``<orbit-home>/data/core/orbit.db`` (DEC-P09)."""
        return self.core_data_dir / "orbit.db"

    @property
    def plugins_data_dir(self) -> Path:
        """``<orbit-home>/data/plugins`` (durable plugin data spaces)."""
        return self.data_dir / "plugins"

    @property
    def backups_dir(self) -> Path:
        """``<orbit-home>/backups`` (backup area, outside ``data/``)."""
        return self.home / BACKUPS_DIR_NAME


@dataclass(frozen=True)
class PluginDataSpace:
    """Descriptor of the durable data space of one plugin (arch. 15 §1).

    Pure data object: every path-based operation goes back through the
    :class:`StorageManager` so that isolation (STOR-001) stays enforced.
    """

    plugin_id: str
    root: Path
    storage_db_path: Path
    config_path: Path
    secrets_path: Path
    tmp_dir: Path

    def size_bytes(self) -> int:
        """Total size of the files currently present in the space (UI-005 shows
        it before a purge, arch. 15 §4)."""
        total = 0
        for dirpath, _dirnames, filenames in os.walk(self.root):
            for filename in filenames:
                try:
                    total += (Path(dirpath) / filename).stat().st_size
                except OSError:
                    continue
        return total


@dataclass(frozen=True)
class BackupHandle:
    """Descriptor of a completed plugin backup."""

    plugin_id: str
    path: Path
    created_at: str
    size_bytes: int


class StorageManager(Service):
    """Provisioning, isolation, purge, tmp handling and backups of the Core."""

    def __init__(self, home: Path) -> None:
        super().__init__(name="storage", dependencies=("logging",))
        self._layout = StorageLayout(home)
        self._database: CoreDatabase | None = None

    # ---------------------------------------------------------- layout ---

    @property
    def paths(self) -> StorageLayout:
        """The resolved storage layout (Core administration/tests only)."""
        return self._layout

    @property
    def core_database(self) -> CoreDatabase:
        """The internal Core database (``data/core/orbit.db``).

        Raises:
            StorageManagerError: If the manager is not running.
        """
        if self._database is None:
            msg = "The StorageManager is not running: no internal database is open"
            raise StorageManagerError(msg)
        return self._database

    # ------------------------------------------------------- lifecycle ---

    async def start(self) -> None:
        """Start the storage layer (arch. 02 §4.1: after configuration and
        logs, before the consumer components and plugins).

        Sequence: directories (created, writability verified) → internal
        database opened and migrated (a migration failure aborts the startup
        explicitly, prompt 01-06 §5.1) → startup purge of ``data/plugins/*/tmp/``
        (STOR-004).

        Raises:
            StorageManagerError: If a directory cannot be prepared (explicit
                startup failure).
            StorageMigrationError: If the internal database cannot be opened
                or migrated.
        """
        self._ensure_directories()
        self._database = CoreDatabase.open(
            self._layout.core_db_path, backups_dir=self._layout.backups_dir
        )
        logger.info(
            "Internal Core database open at %s (schema v%d)",
            self._layout.core_db_path,
            self._database.schema_version,
        )
        self._purge_plugin_tmp_dirs()

    async def stop(self) -> None:
        """Stop the storage layer: close the internal database."""
        if self._database is not None:
            self._database.close()
            self._database = None
            logger.info("Internal Core database closed")

    def _ensure_directories(self) -> None:
        for directory in (
            self._layout.data_dir,
            self._layout.core_data_dir,
            self._layout.plugins_data_dir,
            self._layout.backups_dir,
        ):
            try:
                directory.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                msg = f"Cannot create the storage directory {directory}: {error}"
                raise StorageManagerError(msg) from error
            if not os.access(directory, os.W_OK):
                msg = f"The storage directory is not writable: {directory}"
                raise StorageManagerError(msg)

    # ------------------------------------------------------- provision ---

    def provision(self, plugin_id: str) -> PluginDataSpace:
        """Create (or adopt) the durable data space of ``plugin_id`` (STOR-001).

        Idempotent and replayable: an existing space is adopted as-is — the
        data of a plugin exist as soon as it is installed and survive the
        removal of its folder (DEC-V17, DATA-001, prompt 01-06 §12).

        Returns:
            The descriptor of the space (paths, size).

        Raises:
            StorageManagerError: On an invalid plugin id or an I/O failure.
        """
        _validate_plugin_id(plugin_id)
        root = self._layout.plugins_data_dir / plugin_id
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            msg = f"Cannot provision the data space of plugin {plugin_id!r}: {error}"
            raise StorageManagerError(msg) from error
        if not os.access(root, os.W_OK):
            msg = f"The data space of plugin {plugin_id!r} is not writable: {root}"
            raise StorageManagerError(msg)
        space = PluginDataSpace(
            plugin_id=plugin_id,
            root=root,
            storage_db_path=root / "storage.db",
            config_path=root / "config.toml",
            secrets_path=root / "secrets.enc",
            tmp_dir=root / "tmp",  # created on demand (arch. 15 §1)
        )
        logger.info(
            "Provisioned data space of plugin %r at %s (%d bytes)",
            plugin_id,
            root,
            space.size_bytes(),
        )
        return space

    # ------------------------------------------------------- isolation ---

    def resolve_plugin_path(self, plugin_id: str, relative: str | Path) -> Path:
        """Resolve ``relative`` inside the space of ``plugin_id`` (STOR-001).

        The validation is performed on the **resolved** path: a symbolic link
        leaving the space is refused exactly like a lexical ``..`` escape.

        Args:
            plugin_id: Owner plugin of the space.
            relative: Path relative to the plugin space root.

        Returns:
            The resolved absolute path, guaranteed inside
            ``data/plugins/<plugin_id>/``.

        Raises:
            StorageIsolationError: On any escape attempt — refused **and**
                journalised.
            StorageManagerError: On an invalid plugin id.
        """
        _validate_plugin_id(plugin_id)
        root = self._layout.plugins_data_dir / plugin_id
        candidate = Path(relative)
        try:
            if candidate.is_absolute():
                raise StorageIsolationError(
                    f"Absolute paths are refused inside a plugin data space (STOR-001): {candidate}"
                )
            if ".." in candidate.parts:
                raise StorageIsolationError(
                    f"Parent-directory traversal is refused inside a plugin "
                    f"data space (STOR-001): {candidate}"
                )
            resolved = (root / candidate).resolve()
            resolved_root = root.resolve()
            if resolved != resolved_root and resolved_root not in resolved.parents:
                raise StorageIsolationError(
                    f"Path resolves outside the data space of plugin "
                    f"{plugin_id!r} (STOR-001): {candidate} -> {resolved}"
                )
        except StorageIsolationError as error:
            self._journalise_escape_attempt(plugin_id, relative, str(error))
            raise
        return resolved

    def _journalise_escape_attempt(self, plugin_id: str, relative: str | Path, reason: str) -> None:
        """STOR-001: every escape attempt is journalised, never silent."""
        logger.warning(
            "STOR-001: refused path escape attempt in the data space of plugin "
            "%r (requested path: %r): %s",
            plugin_id,
            str(relative),
            reason,
        )

    # ----------------------------------------------------------- purge ---

    def purge(self, plugin_id: str, *, confirmed: bool = False) -> None:
        """Irreversibly delete the data space of ``plugin_id`` (DATA-001, LC-008).

        The confirmation must be an explicit decision of the calling code
        (``confirmed=True``); the double UX confirmation comes with the Core
        UI (phase 04). The purge only ever targets a space under
        ``data/plugins/`` — ``data/core/`` is structurally out of reach
        (arch. 15 §6) and every refusal is journalised.

        Raises:
            StoragePurgeNotConfirmedError: If ``confirmed`` is not ``True``.
            StorageManagerError: On an invalid plugin id or an I/O failure.
        """
        _validate_plugin_id(plugin_id)
        root = self._layout.plugins_data_dir / plugin_id
        if not confirmed:
            logger.warning(
                "DATA-001: purge of the data space of plugin %r refused: the "
                "irreversible purge requires the explicit confirmed=True flag "
                "from the calling code",
                plugin_id,
            )
            msg = (
                f"Purge of the data space of plugin {plugin_id!r} refused: the "
                "irreversible purge requires confirmed=True (DATA-001)"
            )
            raise StoragePurgeNotConfirmedError(msg)
        if not root.exists():
            logger.info("Purge of plugin %r: no data space to purge", plugin_id)
            return
        try:
            shutil.rmtree(root)
        except OSError as error:
            msg = f"Cannot purge the data space of plugin {plugin_id!r}: {error}"
            raise StorageManagerError(msg) from error
        logger.warning(
            "DATA-001: data space of plugin %r purged (irreversible, "
            "explicitly confirmed by the caller): %s",
            plugin_id,
            root,
        )

    # -------------------------------------------------------------- tmp ---

    def _purge_plugin_tmp_dirs(self) -> None:
        """Purge ``data/plugins/*/tmp/`` at startup (STOR-004).

        A locked or undeletable entry is skipped with a journalised warning:
        the startup is never blocked by leftover temporary files.
        """
        plugins_dir = self._layout.plugins_data_dir
        if not plugins_dir.is_dir():
            return
        for entry in sorted(plugins_dir.iterdir()):
            tmp_dir = entry / "tmp"
            if not tmp_dir.is_dir():
                continue
            for child in sorted(tmp_dir.iterdir()):
                try:
                    if child.is_dir() and not child.is_symlink():
                        shutil.rmtree(child)
                    else:
                        child.unlink()
                except OSError as error:
                    logger.warning(
                        "STOR-004: could not purge temporary file %s at startup "
                        "(locked or busy); it will be purged at the next start: %s",
                        child,
                        error,
                    )
            logger.debug("Purged temporary directory %s (STOR-004)", tmp_dir)

    # ---------------------------------------------------------- backups ---

    def backup(self, plugin_id: str) -> BackupHandle:
        """Write a coherent backup of the data space of ``plugin_id``.

        ``storage.db`` is copied through the SQLite backup API (coherent
        snapshot, arch. 15 §4); the other files (config, secrets) are copied
        as-is. The backup is written under ``<orbit-home>/backups/plugins/<id>/``.

        Raises:
            StorageManagerError: On an invalid plugin id or an I/O failure.
        """
        _validate_plugin_id(plugin_id)
        root = self._layout.plugins_data_dir / plugin_id
        if not root.is_dir():
            msg = (
                f"Cannot back up plugin {plugin_id!r}: its data space does not "
                "exist (provision it first)"
            )
            raise StorageManagerError(msg)
        target_dir = self._layout.backups_dir / "plugins" / plugin_id / _backup_timestamp()
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            msg = f"Cannot create the backup directory {target_dir}: {error}"
            raise StorageManagerError(msg) from error
        for child in sorted(root.iterdir()):
            target_child = target_dir / child.name
            if child.name == "storage.db":
                self._backup_plugin_database(child, target_child, plugin_id)
            else:
                try:
                    if child.is_dir():
                        shutil.copytree(child, target_child)
                    else:
                        shutil.copy2(child, target_child)
                except OSError as error:
                    msg = f"Cannot back up the file {child} of plugin {plugin_id!r}: {error}"
                    raise StorageManagerError(msg) from error
        logger.info("Plugin %r backed up to %s", plugin_id, target_dir)
        return BackupHandle(
            plugin_id=plugin_id,
            path=target_dir,
            created_at=_utc_now_iso(),
            size_bytes=self._directory_size(target_dir),
        )

    @staticmethod
    def _backup_plugin_database(source: Path, target: Path, plugin_id: str) -> None:
        """Coherent copy of one plugin ``storage.db`` (SQLite backup API)."""
        source_connection: sqlite3.Connection | None = None
        target_connection: sqlite3.Connection | None = None
        try:
            source_connection = sqlite3.connect(source)
            target_connection = sqlite3.connect(target)
            source_connection.backup(target_connection)
        except sqlite3.Error as error:
            msg = f"Cannot back up the SQLite database of plugin {plugin_id!r}: {error}"
            raise StorageManagerError(msg) from error
        finally:
            if target_connection is not None:
                target_connection.close()
            if source_connection is not None:
                source_connection.close()

    def backup_core(self) -> Path:
        """Write a coherent backup of the internal database (SQLite backup API).

        Returns:
            The path of the backup file, under ``<orbit-home>/backups/core/``.
        """
        return self.core_database.backup_to(self._layout.backups_dir / "core")

    @staticmethod
    def _directory_size(path: Path) -> int:
        total = 0
        for dirpath, _dirnames, filenames in os.walk(path):
            for filename in filenames:
                try:
                    total += (Path(dirpath) / filename).stat().st_size
                except OSError:
                    continue
        return total
