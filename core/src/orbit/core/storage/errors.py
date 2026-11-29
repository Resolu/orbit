"""Errors of the storage layer (prompt 01-06).

All storage failures are explicit :class:`StorageError` subclasses so that the
bootstrap (and, later, the SDK boundary) can convert them into structured
errors instead of leaking raw ``sqlite3``/``OSError`` exceptions.
"""

from __future__ import annotations

from pathlib import Path

__all__ = [
    "StorageError",
    "StorageIsolationError",
    "StorageManagerError",
    "StorageMigrationError",
    "StoragePurgeNotConfirmedError",
]


class StorageError(RuntimeError):
    """Base class of every storage-layer error."""


class StorageManagerError(StorageError):
    """Raised on a storage-manager failure (invalid plugin id, I/O error...)."""


class StorageMigrationError(StorageError):
    """Raised when the internal database cannot be opened or migrated.

    A migration failure is an **explicit startup failure** (prompt 01-06 §5.1):
    the state of the base is never left ambiguous. The message carries the
    diagnostic and, when produced, the path of the pre-migration backup.
    """

    def __init__(self, message: str, *, backup_path: Path | None = None) -> None:
        super().__init__(message)
        self.backup_path = backup_path


class StorageIsolationError(StorageError):
    """Raised when a path escapes the plugin data space (STOR-001).

    Every refusal is journalised by the caller before raising.
    """


class StoragePurgeNotConfirmedError(StorageError):
    """Raised when ``purge`` is called without the explicit confirmation flag.

    DATA-001: the purge is irreversible; the confirmation must be an explicit
    decision of the calling code (the double UX confirmation comes with the
    Core UI, phase 04).
    """
