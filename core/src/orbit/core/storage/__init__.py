"""Storage layer of the Orbit Core (prompt 01-06).

Public surface:

- :class:`~orbit.core.storage.manager.StorageManager` — provisioning,
  isolation, purge and backups of the plugin data spaces, owner of the
  internal Core database (``IStorageManager``, arch. 03 §1).
- :class:`~orbit.core.storage.core_db.CoreDatabase` — internal database
  ``data/core/orbit.db`` with versioned migrations (DEC-P09).
- :class:`~orbit.core.storage.kv.DocumentStore` — internal document/KV
  contract consumed by the registries (CORE-003).
- :mod:`~orbit.core.storage.errors` — the explicit error taxonomy.
"""

from __future__ import annotations

from orbit.core.storage.core_db import LATEST_SCHEMA_VERSION, MIGRATIONS, CoreDatabase, Migration
from orbit.core.storage.errors import (
    StorageError,
    StorageIsolationError,
    StorageManagerError,
    StorageMigrationError,
    StoragePurgeNotConfirmedError,
)
from orbit.core.storage.kv import DocumentStore, KvEntry, KvPage, KvTransactionError
from orbit.core.storage.manager import (
    BackupHandle,
    PluginDataSpace,
    StorageLayout,
    StorageManager,
)

__all__ = [
    "LATEST_SCHEMA_VERSION",
    "MIGRATIONS",
    "BackupHandle",
    "CoreDatabase",
    "DocumentStore",
    "KvEntry",
    "KvPage",
    "KvTransactionError",
    "Migration",
    "PluginDataSpace",
    "StorageError",
    "StorageIsolationError",
    "StorageLayout",
    "StorageManager",
    "StorageManagerError",
    "StorageMigrationError",
    "StoragePurgeNotConfirmedError",
]
