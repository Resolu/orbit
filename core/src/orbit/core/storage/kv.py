"""Internal document/KV store over SQLite (prompt 01-06 §5.2).

A reusable, **high-level** document/KV layer on top of the internal Core
database (DEC-P05, arch. 15 §3): named collections holding JSON documents,
addressed by a string key, with a simple filtered query, keyset pagination
and local atomic transactions.

Scope: this layer serves the **internal Core base** (``data/core/orbit.db``)
only at this stage — it is consumed by the Core components (prompt 01-06
consumers) through this contract alone (CORE-003: the registries depend on
nothing but the storage layer, never on another component or their own
connections). The PluginRegistry (prompt 02-02) additionally keeps its
records in its dedicated, migration-managed ``plugin_registry`` table through
the same storage layer. The SDK exposure (``ctx.storage``) and the per-plugin
databases are phase 03 (prompt 03-01, SDK proxys); the contract below is
deliberately engine-compatible (arch. 15 §3.1: the engine can be swapped
without breaking consumers).

Concurrency: a :class:`DocumentStore` wraps one ``sqlite3.Connection``; all
operations run on the single Core process (STOR-002 — subprocess access goes
through the IPC layer, phase 03).
"""

from __future__ import annotations

import base64
import json
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from orbit.core.storage.errors import StorageError

__all__ = [
    "DEFAULT_QUERY_LIMIT",
    "DocumentStore",
    "KvEntry",
    "KvPage",
    "KvTransactionError",
]

#: Default page size of :meth:`DocumentStore.query` (mirrors arch. 15 §3.2).
DEFAULT_QUERY_LIMIT: int = 100

#: Name of the single backing table (created by the schema migrations).
_DOCUMENTS_TABLE = "kv_documents"


class KvTransactionError(StorageError):
    """Raised on invalid transaction usage (e.g. nested transactions)."""


def _utc_now_iso() -> str:
    """Current time as an ISO 8601 UTC timestamp (TIME-001)."""
    return datetime.now(UTC).isoformat()


def _validate_collection(collection: str) -> str:
    if not collection or not collection.strip():
        msg = "The KV collection name must be a non-empty string"
        raise ValueError(msg)
    return collection


def _validate_key(key: str) -> str:
    if not key:
        msg = "The KV document key must be a non-empty string"
        raise ValueError(msg)
    return key


@dataclass(frozen=True)
class KvEntry:
    """One stored document with its address and last-update timestamp."""

    collection: str
    key: str
    document: dict[str, Any]
    updated_at: str


@dataclass(frozen=True)
class KvPage:
    """One page of query results, with the cursor to the next page (if any)."""

    items: list[KvEntry]
    next_cursor: str | None


class DocumentStore:
    """Document/KV operations on one SQLite connection.

    The connection is owned by the caller (the :class:`CoreDatabase`): this
    class never opens, commits outside of :meth:`transaction`, or closes it.
    """

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    # ------------------------------------------------------------- schema ---

    @staticmethod
    def create_schema(connection: sqlite3.Connection) -> None:
        """Create the backing table (used by the schema migrations)."""
        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {_DOCUMENTS_TABLE} (
                collection TEXT NOT NULL,
                key TEXT NOT NULL,
                document TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (collection, key)
            )
            """
        )

    # -------------------------------------------------------- operations ---

    def get(self, collection: str, key: str) -> dict[str, Any] | None:
        """Return the document stored at ``(collection, key)``, or ``None``."""
        _validate_collection(collection)
        _validate_key(key)
        row = self._connection.execute(
            f"SELECT document FROM {_DOCUMENTS_TABLE} WHERE collection = ? AND key = ?",
            (collection, key),
        ).fetchone()
        if row is None:
            return None
        return self._decode(row[0])

    def get_entry(self, collection: str, key: str) -> KvEntry | None:
        """Like :meth:`get` but returns the full entry (with ``updated_at``)."""
        _validate_collection(collection)
        _validate_key(key)
        row = self._connection.execute(
            f"""
            SELECT collection, key, document, updated_at
            FROM {_DOCUMENTS_TABLE} WHERE collection = ? AND key = ?
            """,
            (collection, key),
        ).fetchone()
        if row is None:
            return None
        return KvEntry(
            collection=str(row[0]),
            key=str(row[1]),
            document=self._decode(row[2]),
            updated_at=str(row[3]),
        )

    def set(self, collection: str, key: str, document: Mapping[str, Any]) -> None:
        """Create or overwrite the document at ``(collection, key)``.

        Raises:
            ValueError: If the collection/key are empty or the document is not
                a JSON object (documents are mappings — arrays and scalars are
                refused at this boundary).
        """
        _validate_collection(collection)
        _validate_key(key)
        encoded = self._encode(document)
        self._connection.execute(
            f"""
            INSERT INTO {_DOCUMENTS_TABLE} (collection, key, document, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(collection, key)
            DO UPDATE SET document = excluded.document,
                          updated_at = excluded.updated_at
            """,
            (collection, key, encoded, _utc_now_iso()),
        )

    def delete(self, collection: str, key: str) -> bool:
        """Delete the document at ``(collection, key)``; ``True`` if it existed."""
        _validate_collection(collection)
        _validate_key(key)
        cursor = self._connection.execute(
            f"DELETE FROM {_DOCUMENTS_TABLE} WHERE collection = ? AND key = ?",
            (collection, key),
        )
        return cursor.rowcount > 0

    def count(self, collection: str) -> int:
        """Number of documents in the collection."""
        _validate_collection(collection)
        row = self._connection.execute(
            f"SELECT COUNT(*) FROM {_DOCUMENTS_TABLE} WHERE collection = ?",
            (collection,),
        ).fetchone()
        return int(row[0])

    def query(
        self,
        collection: str,
        filter: Mapping[str, Any] | None = None,
        *,
        limit: int = DEFAULT_QUERY_LIMIT,
        cursor: str | None = None,
    ) -> KvPage:
        """Query a collection with a simple equality filter and pagination.

        Args:
            collection: The collection to read.
            filter: Optional equality match on **top-level document fields**
                (evaluated through SQLite ``json_extract``).
            limit: Maximum number of entries per page (1..1000).
            cursor: Opaque pagination cursor returned by a previous page.

        Returns:
            One :class:`KvPage`; ``next_cursor`` is ``None`` after the last page.

        Raises:
            ValueError: On an invalid collection, limit or cursor.
        """
        _validate_collection(collection)
        if not 1 <= limit <= 1000:
            msg = f"The query limit must be between 1 and 1000, got {limit}"
            raise ValueError(msg)
        last_key = self._decode_cursor(cursor)

        where = ["collection = ?"]
        parameters: list[Any] = [collection]
        if filter:
            for field, expected in filter.items():
                where.append("json_extract(document, ?) = ?")
                parameters.append(f"$.{field}")
                # Bind the raw Python scalar: bool/int/float/str compare
                # directly against the json_extract result.
                parameters.append(expected)
        if last_key is not None:
            where.append("key > ?")
            parameters.append(last_key)

        rows = self._connection.execute(
            f"""
            SELECT collection, key, document, updated_at
            FROM {_DOCUMENTS_TABLE}
            WHERE {" AND ".join(where)}
            ORDER BY key
            LIMIT ?
            """,
            (*parameters, limit + 1),
        ).fetchall()
        has_more = len(rows) > limit
        rows = rows[:limit]
        entries = [
            KvEntry(
                collection=str(row[0]),
                key=str(row[1]),
                document=self._decode(row[2]),
                updated_at=str(row[3]),
            )
            for row in rows
        ]
        next_cursor = self._encode_cursor(entries[-1].key) if has_more and entries else None
        return KvPage(items=entries, next_cursor=next_cursor)

    # ------------------------------------------------------- transaction ---

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Run a block atomically: commit at the end, roll back on any error.

        A failure anywhere inside the ``with`` block (including a refused
        operation) rolls back **every** write of the block. Nested
        transactions are refused (one writer, one transaction scope).
        """
        if self._connection.in_transaction:
            msg = "Nested KV transactions are not supported"
            raise KvTransactionError(msg)
        self._connection.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._connection.execute("ROLLBACK")
            raise
        self._connection.execute("COMMIT")

    @property
    def in_transaction(self) -> bool:
        """Whether a transaction is currently open on this store."""
        return self._connection.in_transaction

    # ---------------------------------------------------------- helpers ---

    @staticmethod
    def _encode(document: Mapping[str, Any]) -> str:
        if not isinstance(document, dict):
            msg = "The KV document must be a JSON object (a mapping of fields)"
            raise ValueError(msg)
        try:
            return json.dumps(document, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError) as error:
            msg = f"The KV document must be JSON-serialisable: {error}"
            raise ValueError(msg) from error

    @staticmethod
    def _decode(raw: str | bytes) -> dict[str, Any]:
        document = json.loads(raw)
        if not isinstance(document, dict):
            msg = "The stored value is not a JSON object (corrupted store)"
            raise StorageError(msg)
        return document

    @staticmethod
    def _encode_cursor(last_key: str) -> str:
        raw = last_key.encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii")

    @staticmethod
    def _decode_cursor(cursor: str | None) -> str | None:
        if cursor is None:
            return None
        try:
            return base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as error:
            msg = f"Invalid KV pagination cursor: {error}"
            raise ValueError(msg) from error
