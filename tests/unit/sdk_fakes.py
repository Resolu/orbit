"""Fake host-side providers for the orbit.sdk unit tests (prompt 03-01).

These doubles implement the SDK provider protocols (``orbit.sdk._host``)
the way the Core does — but in memory — so the SDK proxies can be tested
without importing any Core component. The real wiring (Core components →
SDK) is exercised by the contract test suite
(``tests/integration/test_sdk_contract.py``).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from orbit.sdk._host import (
    ConfigProvider,
    EventProvider,
    LifecycleProvider,
    LoggerProvider,
    ResourceProvider,
    StorageProvider,
)
from orbit.sdk.contracts import ConfigChange, Event, StateChange, Unsubscribe
from orbit.sdk.errors import PermissionDenied


class CapturingHandler(logging.Handler):
    """Keeps the emitted records (structured-fields assertions)."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class FakeLoggerProvider(LoggerProvider):
    """Logger source over a stdlib logger with a capture handler; the
    correlation scope records the (plugin_id, invocation_id) pairs it
    receives from the proxies."""

    def __init__(self) -> None:
        self.logger = logging.getLogger("orbit.plugins.fake-plugin")
        self.logger.setLevel(logging.DEBUG)
        self.handler = CapturingHandler()
        self.logger.handlers.clear()
        self.logger.addHandler(self.handler)
        self.scopes: list[tuple[str, str]] = []

    @contextmanager
    def correlation_scope(self, plugin_id: str, invocation_id: str):  # type: ignore[no-untyped-def]
        self.scopes.append((plugin_id, invocation_id))
        yield

    def get_logger(self, plugin_id: str) -> logging.Logger:
        assert plugin_id == "fake-plugin"
        return self.logger


class FakeConfigProvider(ConfigProvider):
    """In-memory merged configuration; ``fire()`` delivers changes the way
    the Core-side watcher would (on the loop)."""

    def __init__(self, values: dict[str, Any] | None = None) -> None:
        self.values: dict[str, Any] = values or {}
        self.callbacks: list[Any] = []
        self.stop_calls = 0
        self.slow: float | None = None  # seconds; makes every read block

    def merged_values(self, plugin_id: str) -> dict[str, Any]:
        if self.slow is not None:
            import time

            time.sleep(self.slow)
        return dict(self.values)

    def subscribe_changes(
        self, plugin_id: str, callback: Any
    ) -> Unsubscribe:
        self.callbacks.append(callback)

        def _unsubscribe() -> None:
            try:
                self.callbacks.remove(callback)
            except ValueError:
                return

        return _unsubscribe

    def fire(self, path: str, old: Any, new: Any) -> None:
        change = ConfigChange(path=path, old=old, new=new)
        for callback in list(self.callbacks):
            callback(change)

    def revision(self, plugin_id: str) -> str:
        canonical = json.dumps(self.values, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def save(
        self, plugin_id: str, patch: Mapping[str, Any], if_revision: str | None
    ) -> dict[str, Any]:
        from orbit.sdk.errors import ValidationFailed

        if self.slow is not None:
            import time

            time.sleep(self.slow)
        if if_revision is not None and if_revision != self.revision(plugin_id):
            raise ValidationFailed("conflict: stale revision")
        self.values = {**self.values, **patch}
        self.fire("saved", None, dict(patch))
        return {"revision": self.revision(plugin_id), "config": dict(self.values)}

    def stop(self, plugin_id: str) -> None:
        self.stop_calls += 1
        self.callbacks.clear()


class FakeStorageProvider(StorageProvider):
    """In-memory document/KV + blobs/tmp with the same isolation policy as
    the Core provider: single-segment names, escapes refused and recorded
    (STOR-001)."""

    def __init__(self) -> None:
        self.documents: dict[tuple[str, str], dict[str, Any]] = {}
        self.blobs: dict[str, bytes] = {}
        self.tmp_files: dict[str, bytes] = {}
        self.journal: list[str] = []
        self.in_transaction = False
        self.transaction_depth = 0
        self.slow: float | None = None  # seconds; makes every operation block
        self.closed = False

    def _refuse_escape(self, name: str) -> None:
        if "/" in name or "\\" in name or name in (".", "..") or name.startswith("."):
            self.journal.append(f"refused:{name}")
            raise PermissionDenied(f"Path escape refused (STOR-001): {name!r}")

    def _maybe_slow(self) -> None:
        if self.slow is not None:
            import time

            time.sleep(self.slow)

    def get(self, plugin_id: str, collection: str, key: str) -> dict[str, Any] | None:
        self._maybe_slow()
        return self.documents.get((collection, key))

    def set(
        self, plugin_id: str, collection: str, key: str, document: Any
    ) -> None:
        self._maybe_slow()
        self.documents[(collection, key)] = dict(document)

    def delete(self, plugin_id: str, collection: str, key: str) -> bool:
        self._maybe_slow()
        return self.documents.pop((collection, key), None) is not None

    def query(
        self,
        plugin_id: str,
        collection: str,
        filter: Any,
        *,
        limit: int,
        cursor: str | None,
    ) -> tuple[tuple[dict[str, Any], ...], str | None]:
        self._maybe_slow()
        if not 1 <= limit <= 1000:
            raise ValueError("The query limit must be between 1 and 1000")
        keys = sorted(
            k
            for k in self.documents
            if k[0] == collection
            and k[1] > (cursor or "")
            and (
                filter is None
                or all(
                    self.documents[k].get(field) == value
                    for field, value in filter.items()
                )
            )
        )
        selected = keys[:limit]
        items = [dict(self.documents[k]) for k in selected]
        has_more = len(keys) > limit
        return tuple(items), (selected[-1][1] if has_more and selected else None)

    def transaction(self, plugin_id: str):  # type: ignore[no-untyped-def]
        import contextlib

        @contextlib.contextmanager
        def _transaction():  # type: ignore[no-untyped-def]
            if self.in_transaction:
                raise ValueError("Nested KV transactions are not supported")
            self.in_transaction = True
            self.transaction_depth += 1
            snapshot = {key: dict(value) for key, value in self.documents.items()}
            try:
                yield
            except BaseException:
                self.documents.clear()
                self.documents.update(snapshot)
                self.in_transaction = False
                raise
            self.in_transaction = False

        return _transaction()

    def blob_put(self, plugin_id: str, name: str, data: bytes | Path) -> str:
        self._refuse_escape(name)
        self._maybe_slow()
        self.blobs[name] = data if isinstance(data, bytes) else data.read_bytes()
        return name

    def blob_get(self, plugin_id: str, ref: str) -> bytes:
        self._refuse_escape(ref)
        if ref not in self.blobs:
            raise KeyError(f"Unknown blob {ref!r}")
        return self.blobs[ref]

    def blob_path(self, plugin_id: str, ref: str) -> Path:
        self._refuse_escape(ref)
        return Path("/sandboxed") / ref

    def tmp_write(self, plugin_id: str, name: str, data: bytes) -> Path:
        self._refuse_escape(name)
        self.tmp_files[name] = data
        return Path("/sandboxed/tmp") / name

    def tmp_read(self, plugin_id: str, name: str) -> bytes:
        self._refuse_escape(name)
        if name not in self.tmp_files:
            raise KeyError(f"Unknown tmp file {name!r}")
        return self.tmp_files[name]

    def tmp_path(self, plugin_id: str, name: str) -> Path:
        self._refuse_escape(name)
        return Path("/sandboxed/tmp") / name

    def tmp_clear(self, plugin_id: str) -> None:
        self.tmp_files.clear()

    def stop(self, plugin_id: str) -> None:
        self.closed = True


class FakeEventProvider(EventProvider):
    """In-memory bus: synchronous dispatch to the recorded subscriptions."""

    def __init__(self) -> None:
        self.subscribers: list[tuple[str, Any, bool]] = []
        self.published: list[Event] = []

    def publish(self, plugin_id: str, event_type: str, data: Any) -> Event:
        event = Event(
            type=event_type, payload=dict(data), event_id="evt-1", timestamp="now",
            producer=f"plugin.{plugin_id}",
        )
        self.published.append(event)
        return event

    def subscribe(
        self,
        plugin_id: str,
        pattern: str,
        dispatcher: Any,
        *,
        buffered: bool,
    ) -> Unsubscribe:
        entry = (pattern, dispatcher, buffered)
        self.subscribers.append(entry)

        def _unsubscribe() -> None:
            try:
                self.subscribers.remove(entry)
            except ValueError:
                return

        return _unsubscribe

    def deliver(self, event: Event) -> None:
        for _pattern, dispatcher, _buffered in list(self.subscribers):
            result = dispatcher(event)
            if asyncio.iscoroutine(result):
                asyncio.run(result)


class FakeResourceProvider(ResourceProvider):
    """Sandboxed reader rooted at ``root``; the same containment policy as
    the Core provider (STRUCT-003), with journalised refusals."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.journal: list[str] = []

    def _resolve(self, plugin_id: str, relative: str) -> Path:
        from pathlib import PurePosixPath

        candidate = PurePosixPath(relative)
        try:
            if candidate.is_absolute():
                raise PermissionDenied("Absolute paths are refused (STRUCT-003)")
            if ".." in candidate.parts:
                raise PermissionDenied(f"Traversal refused (STRUCT-003): {relative!r}")
            resolved = (self.root / candidate).resolve()
            resolved_root = self.root.resolve()
            if resolved != resolved_root and resolved_root not in resolved.parents:
                raise PermissionDenied(f"Outside assets (STRUCT-003): {relative!r}")
        except PermissionDenied:
            self.journal.append(f"refused:{relative}")
            raise
        return resolved

    def read_bytes(self, plugin_id: str, relative: str) -> bytes:
        return self._resolve(plugin_id, relative).read_bytes()

    def read_text(self, plugin_id: str, relative: str, encoding: str) -> str:
        return self._resolve(plugin_id, relative).read_text(encoding=encoding)

    def exists(self, plugin_id: str, relative: str) -> bool:
        return self._resolve(plugin_id, relative).is_file()

    def stamp(self, plugin_id: str, relative: str) -> int | None:
        path = self._resolve(plugin_id, relative)
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return None


class FakeLifecycleProvider(LifecycleProvider):
    """Records state-change subscriptions; ``fire()`` delivers a change."""

    def __init__(self) -> None:
        self.dispatchers: list[Any] = []

    def subscribe_state(self, plugin_id: str, dispatcher: Any) -> Unsubscribe:
        self.dispatchers.append(dispatcher)

        def _unsubscribe() -> None:
            try:
                self.dispatchers.remove(dispatcher)
            except ValueError:
                return

        return _unsubscribe

    def fire(self, old: str | None, new: str) -> None:
        change = StateChange(old_state=old, new_state=new)
        for dispatcher in list(self.dispatchers):
            dispatcher(change)


class FakePluginStore:
    """A stateful object the fake plugins of the unit tests can mutate to
    verify the SDK-002 invalidation of captured references."""

    lock = threading.Lock()
