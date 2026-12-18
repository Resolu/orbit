"""``ctx.storage`` — isolated document/KV store of a plugin (arch. 07 §3.3,
arch. 15 §3, DEC-P05, STOR-001..004).

The service is a **high-level document/KV contract**: it delegates to the
Core-side provider backed by the plugin's SQLite space
(``data/plugins/<id>/storage.db``). In preparation of the subprocess
runtime (DEC-P07), no operation ever touches the SQLite file from the
plugin side (STOR-002): everything crosses the provider, which enforces the
isolation to the plugin's own space (STOR-001 — any path escape is refused
**and** journalised).

Blocking methods exist in sync **and** async variants (SDK-003); the async
form is recommended in the event loop (DEC-P02). A sync variant called **on
the loop** is detected and bounded: the call is offloaded to the SDK
executor with the configured timeout (GLOB-003) instead of blocking the
loop unboundedly. Transactions are a synchronous, short, local construct
(STOR-002: atomicity per transaction).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

from orbit.sdk._guard import on_event_loop, run_guarded_async, run_guarded_sync
from orbit.sdk.errors import CapabilityUnavailable

if TYPE_CHECKING:
    from collections.abc import Mapping
    from contextlib import AbstractContextManager

    from orbit.sdk._host import StorageProvider
    from orbit.sdk._state import ContextState

__all__ = ["BlobStore", "Page", "PluginStorage", "TmpSpace"]

#: Default page size of :meth:`PluginStorage.query` (arch. 15 §3.2).
DEFAULT_QUERY_LIMIT: int = 100

logger = logging.getLogger("orbit.sdk")
T = TypeVar("T")


class Page:
    """One page of a :meth:`PluginStorage.query` result.

    Attributes:
        items: The documents of the page (ordered by key).
        next_cursor: Opaque cursor of the next page (``None`` after the last).
    """

    __slots__ = ("items", "next_cursor")

    def __init__(self, items: tuple[dict[str, Any], ...], next_cursor: str | None) -> None:
        self.items = items
        self.next_cursor = next_cursor

    def __repr__(self) -> str:
        return f"Page(items={len(self.items)}, next_cursor={self.next_cursor!r})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Page):
            return NotImplemented
        return self.items == other.items and self.next_cursor == other.next_cursor


class BlobStore:
    """Binary blob space of the plugin (STOR-003: large binaries live out of
    SQLite, referenced by name).

    The paths returned by :meth:`path` are sandboxed and read-only by
    contract (STOR-001); a plugin has no other door to the file system.
    """

    __slots__ = ("_storage",)

    def __init__(self, storage: PluginStorage) -> None:
        self._storage = storage

    def put(self, name: str, data: bytes | Path) -> str:
        """Store ``data`` under ``name``; returns the blob reference.

        Raises:
            PermissionDenied: ``name`` (or a source ``Path``) escapes the
                plugin space — refused and journalised (STOR-001).
            OperationTimeout: The guarded operation exceeded its timeout.
            PluginUnloadedError: Context invalidated (SDK-002).
        """
        return self._storage._blob_put(name, data)

    async def put_async(self, name: str, data: bytes | Path) -> str:
        """Async variant of :meth:`put` (SDK-003, DEC-P02)."""
        return await self._storage._blob_put_async(name, data)

    def get(self, ref: str) -> bytes:
        """Return the bytes of blob ``ref``."""
        return self._storage._blob_get(ref)

    async def get_async(self, ref: str) -> bytes:
        """Async variant of :meth:`get` (SDK-003, DEC-P02)."""
        return await self._storage._blob_get_async(ref)

    def path(self, ref: str) -> Path:
        """Return the sandboxed, read-only path of blob ``ref`` (STOR-001)."""
        return self._storage._blob_path(ref)


class TmpSpace:
    """Temporary file space ``data/plugins/<id>/tmp/`` (arch. 15 §3.2).

    Contents are purgeable at any time (STOR-004: at the plugin Stop when
    configured, and at every Orbit start at the latest).
    """

    __slots__ = ("_storage",)

    def __init__(self, storage: PluginStorage) -> None:
        self._storage = storage

    def write(self, name: str, data: bytes) -> Path:
        """Write ``data`` to the tmp file ``name``; returns the sandboxed path."""
        return self._storage._tmp_write(name, data)

    async def write_async(self, name: str, data: bytes) -> Path:
        """Async variant of :meth:`write` (SDK-003, DEC-P02)."""
        return await self._storage._tmp_write_async(name, data)

    def read(self, name: str) -> bytes:
        """Return the bytes of the tmp file ``name``."""
        return self._storage._tmp_read(name)

    async def read_async(self, name: str) -> bytes:
        """Async variant of :meth:`read` (SDK-003, DEC-P02)."""
        return await self._storage._tmp_read_async(name)

    def path(self, name: str) -> Path:
        """Return the sandboxed path of the tmp file ``name``."""
        return self._storage._tmp_path(name)

    def clear(self) -> None:
        """Purge the whole tmp space (STOR-004)."""
        self._storage._tmp_clear()


class PluginStorage:
    """The ``ctx.storage`` service (arch. 07 §3.3): document/KV + blobs +
    tmp, isolated to the plugin's own data space (STOR-001)."""

    __slots__ = ("_provider", "_state", "_timeout")

    def __init__(
        self,
        state: ContextState,
        provider: StorageProvider | None,
        *,
        timeout: float,
    ) -> None:
        self._state = state
        self._provider = provider
        self._timeout = timeout

    # ---------------------------------------------------------- internals ---

    def _require_provider(self) -> StorageProvider:
        self._state.require_alive()
        if self._provider is None:
            msg = "The storage service is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        return self._provider

    def _run_sync(self, what: str, operation: Callable[[], T]) -> T:
        """Run a sync provider operation with the DEC-P02 encadrement: a
        call made **on the loop** is offloaded to the SDK executor with a
        bounded wait (a sync-long operation in the loop is detected and
        bounded, not silently tolerated); off-loop, it runs directly."""
        if not on_event_loop():
            return operation()
        logger.debug(
            "Blocking sync SDK call %r detected on the event loop: offloading "
            "with a %.1fs bound (DEC-P02)",
            what,
            self._timeout,
        )
        return run_guarded_sync(operation, what=what, timeout=self._timeout)

    def _wrap_value_error(self, error: ValueError, what: str) -> ValueError:
        # Value-level errors (collection/key/limit/cursor validation) are
        # plugin-side mistakes: re-raised with context, never converted to a
        # canonical SDK error nor masked.
        raise ValueError(f"{what}: {error}") from error

    # --------------------------------------------------------------- KV ----

    def get(self, collection: str, key: str) -> dict[str, Any] | None:
        """Return the document at ``(collection, key)``, or ``None``.

        Raises:
            CapabilityUnavailable: Provider not wired.
            PluginUnloadedError: Context invalidated (SDK-002).
            OperationTimeout: Guarded operation exceeded its timeout.
            ValueError: Invalid collection or key.
        """
        what = f"storage.get({collection!r}, {key!r})"
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        try:
            return self._run_sync(what, lambda: provider.get(plugin_id, collection, key))
        except ValueError as error:
            raise self._wrap_value_error(error, what) from error

    async def get_async(self, collection: str, key: str) -> dict[str, Any] | None:
        """Async variant of :meth:`get` (SDK-003, DEC-P02)."""
        what = f"storage.get({collection!r}, {key!r})"
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        try:
            return await run_guarded_async(
                lambda: provider.get(plugin_id, collection, key),
                what=what,
                timeout=self._timeout,
            )
        except ValueError as error:
            raise self._wrap_value_error(error, what) from error

    def set(self, collection: str, key: str, document: Mapping[str, Any]) -> None:
        """Store ``document`` at ``(collection, key)`` (atomic write).

        Raises:
            CapabilityUnavailable: Provider not wired.
            PluginUnloadedError: Context invalidated (SDK-002).
            OperationTimeout: Guarded operation exceeded its timeout.
            ValueError: Invalid collection, key, or non-JSON-ready document.
        """
        what = f"storage.set({collection!r}, {key!r})"
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        try:
            self._run_sync(what, lambda: provider.set(plugin_id, collection, key, document))
        except ValueError as error:
            raise self._wrap_value_error(error, what) from error

    async def set_async(
        self, collection: str, key: str, document: Mapping[str, Any]
    ) -> None:
        """Async variant of :meth:`set` (SDK-003, DEC-P02)."""
        what = f"storage.set({collection!r}, {key!r})"
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        try:
            await run_guarded_async(
                lambda: provider.set(plugin_id, collection, key, document),
                what=what,
                timeout=self._timeout,
            )
        except ValueError as error:
            raise self._wrap_value_error(error, what) from error

    def delete(self, collection: str, key: str) -> bool:
        """Delete ``(collection, key)``; returns whether a document existed.

        Raises:
            CapabilityUnavailable: Provider not wired.
            PluginUnloadedError: Context invalidated (SDK-002).
            OperationTimeout: Guarded operation exceeded its timeout.
            ValueError: Invalid collection or key.
        """
        what = f"storage.delete({collection!r}, {key!r})"
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        try:
            return self._run_sync(what, lambda: provider.delete(plugin_id, collection, key))
        except ValueError as error:
            raise self._wrap_value_error(error, what) from error

    async def delete_async(self, collection: str, key: str) -> bool:
        """Async variant of :meth:`delete` (SDK-003, DEC-P02)."""
        what = f"storage.delete({collection!r}, {key!r})"
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        try:
            return await run_guarded_async(
                lambda: provider.delete(plugin_id, collection, key),
                what=what,
                timeout=self._timeout,
            )
        except ValueError as error:
            raise self._wrap_value_error(error, what) from error

    def query(
        self,
        collection: str,
        filter: Mapping[str, Any] | None = None,
        *,
        limit: int = DEFAULT_QUERY_LIMIT,
        cursor: str | None = None,
    ) -> Page:
        """Query ``collection`` with a top-level equality filter, paginated.

        Raises:
            CapabilityUnavailable: Provider not wired.
            PluginUnloadedError: Context invalidated (SDK-002).
            OperationTimeout: Guarded operation exceeded its timeout.
            ValueError: Invalid collection, limit or cursor.
        """
        what = f"storage.query({collection!r})"
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        try:
            items, next_cursor = self._run_sync(
                what,
                lambda: provider.query(
                    plugin_id, collection, filter, limit=limit, cursor=cursor
                ),
            )
        except ValueError as error:
            raise self._wrap_value_error(error, what) from error
        return Page(items=items, next_cursor=next_cursor)

    async def query_async(
        self,
        collection: str,
        filter: Mapping[str, Any] | None = None,
        *,
        limit: int = DEFAULT_QUERY_LIMIT,
        cursor: str | None = None,
    ) -> Page:
        """Async variant of :meth:`query` (SDK-003, DEC-P02)."""
        what = f"storage.query({collection!r})"
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        try:
            items, next_cursor = await run_guarded_async(
                lambda: provider.query(
                    plugin_id, collection, filter, limit=limit, cursor=cursor
                ),
                what=what,
                timeout=self._timeout,
            )
        except ValueError as error:
            raise self._wrap_value_error(error, what) from error
        return Page(items=items, next_cursor=next_cursor)

    def transaction(self) -> AbstractContextManager[None]:
        """Open an atomic local transaction (STOR-002): commit at the end,
        roll back on any error; nesting is refused.

        Returns:
            A synchronous context manager — the body runs on the calling
            thread and must stay short (DEC-P02).
        """
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return provider.transaction(plugin_id)

    def blobs(self) -> BlobStore:
        """Return the plugin blob space (STOR-003)."""
        self._require_provider()
        return BlobStore(self)

    def tmp(self) -> TmpSpace:
        """Return the plugin temporary space (STOR-004)."""
        self._require_provider()
        return TmpSpace(self)

    # -------------------------------------------------- blobs/tmp internals ---

    def _blob_put(self, name: str, data: bytes | Path) -> str:
        what = f"storage.blobs.put({name!r})"
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        try:
            return self._run_sync(what, lambda: provider.blob_put(plugin_id, name, data))
        except ValueError as error:
            raise self._wrap_value_error(error, what) from error

    async def _blob_put_async(self, name: str, data: bytes | Path) -> str:
        what = f"storage.blobs.put({name!r})"
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        try:
            return await run_guarded_async(
                lambda: provider.blob_put(plugin_id, name, data),
                what=what,
                timeout=self._timeout,
            )
        except ValueError as error:
            raise self._wrap_value_error(error, what) from error

    def _blob_get(self, ref: str) -> bytes:
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return self._run_sync(
            f"storage.blobs.get({ref!r})", lambda: provider.blob_get(plugin_id, ref)
        )

    async def _blob_get_async(self, ref: str) -> bytes:
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return await run_guarded_async(
            lambda: provider.blob_get(plugin_id, ref),
            what=f"storage.blobs.get({ref!r})",
            timeout=self._timeout,
        )

    def _blob_path(self, ref: str) -> Path:
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return provider.blob_path(plugin_id, ref)

    def _tmp_write(self, name: str, data: bytes) -> Path:
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return self._run_sync(
            f"storage.tmp.write({name!r})", lambda: provider.tmp_write(plugin_id, name, data)
        )

    async def _tmp_write_async(self, name: str, data: bytes) -> Path:
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return await run_guarded_async(
            lambda: provider.tmp_write(plugin_id, name, data),
            what=f"storage.tmp.write({name!r})",
            timeout=self._timeout,
        )

    def _tmp_read(self, name: str) -> bytes:
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return self._run_sync(
            f"storage.tmp.read({name!r})", lambda: provider.tmp_read(plugin_id, name)
        )

    async def _tmp_read_async(self, name: str) -> bytes:
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return await run_guarded_async(
            lambda: provider.tmp_read(plugin_id, name),
            what=f"storage.tmp.read({name!r})",
            timeout=self._timeout,
        )

    def _tmp_path(self, name: str) -> Path:
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return provider.tmp_path(plugin_id, name)

    def _tmp_clear(self) -> None:
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        provider.tmp_clear(plugin_id)
