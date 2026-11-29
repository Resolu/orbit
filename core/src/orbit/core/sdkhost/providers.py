"""SDK host providers — the Core-side wiring of ``orbit.sdk`` (prompt 03-01,
ARCH-002 direction reversed: the Core imports the SDK, never the opposite).

Each class implements one provider protocol of ``orbit.sdk._host`` on top of
a Core component (EventBus 01-03, ConfigurationManager 01-04, LoggingSystem
01-05, StorageManager 01-06). The plugin never sees these classes: it only
sees the SDK proxies, which guarantee (arch. 03 §4):

1. **identification** — the verified identity is attached by the proxies;
2. **authorization** — checked here, at every invocation, never cached
   (ARCH-004): v1 covers the event namespace (temporary, phase 05 will
   replace it) and the path sandboxes (STOR-001, STRUCT-003);
3. **encadrement** — timeouts live in the SDK guards (GLOB-003, SDK-003);
4. **audit** — the append-only AuditLog arrives in phase 05; refusals are
   journalised in the diagnostic logs meanwhile.

Core-internal exceptions never cross to the plugin: every provider converts
them into SDK canonical errors or plain builtins (GLOB-003).
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import sqlite3
import threading
import tomllib
from collections.abc import Mapping
from contextlib import AbstractContextManager, contextmanager, suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError as JsonSchemaError

from orbit.core.config.manager import RESERVED_OVERRIDE_KEYS
from orbit.core.events.bus import EventBusNotRunningError, InvalidEventPayloadError
from orbit.core.events.model import OrbitEvent, UnknownEventTypeError
from orbit.core.events.patterns import parse_event_type, parse_pattern
from orbit.core.logging.context import bind_context, plugin_logger
from orbit.core.storage.errors import StorageIsolationError
from orbit.core.storage.kv import DocumentStore, KvPage
from orbit.core.ui.bridge import IUiBridge, UiBridgeError
from orbit.sdk._host import (
    ConfigProvider,
    EventProvider,
    LifecycleProvider,
    LoggerProvider,
    ResourceProvider,
    StorageProvider,
    UiProvider,
)
from orbit.sdk.contracts import ConfigChange, Event, StateChange, Unsubscribe
from orbit.sdk.errors import (
    CapabilityNotFound,
    CapabilityUnavailable,
    PermissionDenied,
    SdkError,
    UiRegistrationError,
)
from orbit.sdk.ui import NavigationView

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from orbit.core.config.manager import ConfigurationManager
    from orbit.core.config.watch import ConfigFileWatcher
    from orbit.core.events.bus import EventBus
    from orbit.core.logging.system import LoggingSystem
    from orbit.core.storage.manager import StorageManager

__all__ = [
    "SdkConfigProvider",
    "SdkEventProvider",
    "SdkLifecycleProvider",
    "SdkLoggerProvider",
    "SdkResourceProvider",
    "SdkStorageProvider",
    "SdkUiProvider",
]

logger = logging.getLogger("orbit.core.sdkhost")

#: Name pattern of the plugin event namespace (temporary authorization
#: perimeter until phase 05 — arch. 07 §3.6 note, prompt 03-01 task 10).
_PLUGIN_EVENT_PRODUCER_PREFIX: str = "plugin."


def _deep_merge(base: Mapping[str, Any], overlay: Mapping[str, Any]) -> dict[str, Any]:
    """Merge nested plugin configuration mappings without sharing mutable data."""
    merged = dict(base)
    for key, value in overlay.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, Mapping):
            merged[key] = _deep_merge(current, value)
        else:
            merged[key] = value
    return merged


def _validate_safe_name(kind: str, name: str) -> str:
    """Validate a single-path-segment name (blob / tmp file names)."""
    if (
        not name
        or "/" in name
        or "\\" in name
        or name in (".", "..")
        or len(name) > 128
        or any(character in name for character in '\0:"*?<>|')
    ):
        msg = f"Invalid {kind} name {name!r}: a single path segment is expected"
        raise ValueError(msg)
    return name


# --------------------------------------------------------------------------
# logger (arch. 03 §6, arch. 07 §3.1)
# --------------------------------------------------------------------------


class SdkLoggerProvider(LoggerProvider):
    """Hands the plugin the Core-controlled logger namespace and binds the
    correlation fields Core-side (the plugin cannot forge them)."""

    def __init__(self, logging_system: LoggingSystem | None) -> None:
        self._logging_system = logging_system

    def get_logger(self, plugin_id: str) -> logging.Logger:
        if self._logging_system is not None:
            return self._logging_system.plugin_logger(plugin_id)
        return plugin_logger(plugin_id)

    def correlation_scope(
        self, plugin_id: str, invocation_id: str
    ) -> AbstractContextManager[Any]:
        return bind_context(plugin_id=plugin_id, invocation_id=invocation_id)


# --------------------------------------------------------------------------
# config (arch. 07 §3.2, arch. 15 §2.2-2.3, CFG-001/002)
# --------------------------------------------------------------------------


class SdkConfigProvider(ConfigProvider):
    """Merged, schema-validated plugin configuration with hot-change
    callbacks (CFG-002: an invalid change keeps the previous values and
    journalises the error — no callback fires)."""

    def __init__(
        self,
        configuration: ConfigurationManager | None,
        *,
        defaults: Mapping[str, Any],
        schema_path: Path | None,
        plugin_id: str,
        host_loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self._configuration = configuration
        self._defaults = dict(defaults)
        self._schema_path = schema_path
        self._plugin_id = plugin_id
        self._host_loop = host_loop
        self._validator: Draft202012Validator | None = None
        self._lock = threading.Lock()
        self._watcher: ConfigFileWatcher | None = None
        self._watcher_task: Any | None = None
        self._callbacks: list[Callable[[ConfigChange], None]] = []
        self._last_valid: dict[str, Any] | None = None

    # ------------------------------------------------------------- reads ---

    def _read_plugin_file(self) -> dict[str, Any] | None:
        """Read ``data/plugins/<id>/config.toml`` when present."""
        if self._configuration is None:
            return None
        path = self._configuration.plugin_config_path(self._plugin_id)
        if not path.is_file():
            return None
        try:
            with path.open("rb") as handle:
                return tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError) as error:
            msg = f"Cannot read the plugin configuration file {path.name!r}: {error}"
            raise ValueError(msg) from error

    def _read_overrides(self) -> dict[str, Any]:
        """Global override entries of this plugin (Core-reserved keys excluded)."""
        if self._configuration is None:
            return {}
        overrides = self._configuration.get_global().plugins.overrides.get(self._plugin_id)
        if overrides is None:
            return {}
        raw = overrides.model_dump(mode="json", exclude_none=True)
        return {key: value for key, value in raw.items() if key not in RESERVED_OVERRIDE_KEYS}

    def _load_validator(self) -> Draft202012Validator | None:
        if self._schema_path is None or not self._schema_path.is_file():
            return None
        if self._validator is None:
            try:
                schema = json.loads(self._schema_path.read_text(encoding="utf-8"))
                Draft202012Validator.check_schema(schema)
                self._validator = Draft202012Validator(schema)
            except (OSError, json.JSONDecodeError, JsonSchemaError) as error:
                msg = f"Cannot use the configuration schema {self._schema_path.name!r}: {error}"
                raise ValueError(msg) from error
        return self._validator

    def merged_values(self, plugin_id: str) -> dict[str, Any]:
        """Merge defaults < plugin file < overrides, then validate (CFG-001)."""
        if plugin_id != self._plugin_id:  # defence in depth; the proxies pass identity
            msg = f"Configuration requested for {plugin_id!r} outside this provider's plugin"
            raise PermissionDenied(msg)
        with self._lock:
            layers: dict[str, Any] = {}
            if self._defaults:
                layers = _deep_merge(layers, self._defaults)
            file_raw = self._read_plugin_file()
            if file_raw:
                layers = _deep_merge(layers, file_raw)
            override_raw = self._read_overrides()
            if override_raw:
                layers = _deep_merge(layers, override_raw)
            validator = self._load_validator()
            if validator is not None:
                errors = sorted(validator.iter_errors(layers), key=lambda e: list(e.path))
                if errors:
                    details = "; ".join(
                        f"{'.'.join(str(part) for part in error.path) or '<root>'}: {error.message}"
                        for error in errors
                    )
                    msg = f"Invalid plugin configuration ({self._plugin_id!r}): {details}"
                    raise ValueError(msg)
            self._last_valid = layers
            return layers

    # --------------------------------------------------------- on_change ---

    def subscribe_changes(
        self, plugin_id: str, callback: Callable[[ConfigChange], None]
    ) -> Unsubscribe:
        if plugin_id != self._plugin_id:
            msg = f"Configuration subscription for {plugin_id!r} outside this provider's plugin"
            raise PermissionDenied(msg)
        self._callbacks.append(callback)
        self._ensure_watcher()

        def _unsubscribe() -> None:
            try:
                self._callbacks.remove(callback)
            except ValueError:
                return  # idempotent

        return _unsubscribe

    def _ensure_watcher(self) -> None:
        """Start (once, lazily) the hot-change watcher of the plugin file."""
        if self._watcher is not None or self._configuration is None:
            return
        from orbit.core.config.watch import ConfigFileWatcher

        path = self._configuration.plugin_config_path(self._plugin_id)
        watcher = ConfigFileWatcher(path, self._on_file_changed)
        self._watcher = watcher
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError as error:
            host_loop = self._host_loop
            if host_loop is None or host_loop.is_closed():
                msg = "Subscribing to configuration changes requires a running Core event loop"
                self._watcher = None
                raise SdkError(msg) from error
            self._watcher_task = asyncio.run_coroutine_threadsafe(watcher.start(), host_loop)
        else:
            self._watcher_task = running_loop.create_task(
                watcher.start(), name=f"orbit-sdk-config-watch-{self._plugin_id}"
            )

    def _on_file_changed(self) -> None:
        """Hot change (CFG-002): revalidate; invalid → keep old, journalise,
        no callback; valid → deliver one ``ConfigChange`` per changed value."""
        previous = self._last_valid if self._last_valid is not None else {}
        try:
            candidate = self.merged_values(self._plugin_id)
        except ValueError as error:
            logger.warning(
                "CFG-002: the plugin configuration of %r revalidated invalid after a "
                "hot change; the previous values stay active: %s",
                self._plugin_id,
                error,
            )
            return
        changes = _diff_mappings(previous, candidate)
        if not changes:
            return
        self._last_valid = candidate
        for callback in list(self._callbacks):
            for change in changes:
                try:
                    callback(change)
                except Exception:
                    logger.exception(
                        "Isolated failure of a plugin config on_change callback (%s)",
                        self._plugin_id,
                    )

    def stop(self, plugin_id: str) -> None:
        """Stop the watcher and drop the callbacks (idempotent; Stop teardown)."""
        self._callbacks.clear()
        if self._watcher_task is not None:
            self._watcher_task.cancel()
            self._watcher_task = None
        self._watcher = None


def _diff_mappings(
    previous: Mapping[str, Any], candidate: Mapping[str, Any]
) -> list[ConfigChange]:
    """One :class:`ConfigChange` per changed value (dotted paths)."""
    changes: list[ConfigChange] = []
    for key in sorted(set(previous) | set(candidate)):
        old, new = previous.get(key), candidate.get(key)
        if isinstance(old, dict) and isinstance(new, dict):
            for change in _diff_mappings(old, new):
                changes.append(
                    ConfigChange(path=f"{key}.{change.path}", old=change.old, new=change.new)
                )
            continue
        if old != new:
            changes.append(ConfigChange(path=key, old=old, new=new))
    return changes


# --------------------------------------------------------------------------
# storage (arch. 07 §3.3, arch. 15 §3, DEC-P05, STOR-001..004)
# --------------------------------------------------------------------------


class SdkStorageProvider(StorageProvider):
    """Document/KV store of one plugin, delegated to the StorageManager
    (01-06): one SQLite file per plugin, opened by the Core only (STOR-002),
    isolated to ``data/plugins/<id>/`` (STOR-001)."""

    def __init__(self, storage_manager: StorageManager | None) -> None:
        self._storage_manager = storage_manager
        self._stores: dict[str, _PluginStore] = {}
        self._lock = threading.Lock()

    def _store(self, plugin_id: str) -> _PluginStore:
        with self._lock:
            store = self._stores.get(plugin_id)
            if store is None:
                if self._storage_manager is None:
                    msg = "The storage service is not wired in this deployment"
                    raise CapabilityUnavailable(msg)
                store = _PluginStore(self._storage_manager, plugin_id)
                self._stores[plugin_id] = store
            return store

    def _isolate(self, plugin_id: str, relative: str | Path) -> Path:
        """Resolve a path inside the plugin space (STOR-001, journalised)."""
        if self._storage_manager is None:
            msg = "The storage service is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        try:
            return self._storage_manager.resolve_plugin_path(plugin_id, relative)
        except StorageIsolationError as error:
            raise PermissionDenied(str(error)) from error

    def _contain_source(self, plugin_id: str, source: Path) -> Path:
        """Sandbox a blob **source** path (STOR-001): absolute paths inside
        the plugin space are accepted (the SDK hands back sandboxed absolute
        paths); anything escaping the space is refused and journalised."""
        storage_manager = self._storage_manager
        if storage_manager is None:
            msg = "The storage service is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        space_root = self._isolate(plugin_id, ".")
        resolved = source.resolve()
        if resolved != space_root and space_root not in resolved.parents:
            storage_manager._journalise_escape_attempt(
                plugin_id, source, "blob source outside the plugin data space"
            )
            msg = (
                f"Blob source {str(source)!r} is outside the data space of plugin "
                f"{plugin_id!r} (STOR-001)"
            )
            raise PermissionDenied(msg)
        return resolved

    # ------------------------------------------------------------- KV ----

    def get(self, plugin_id: str, collection: str, key: str) -> dict[str, Any] | None:
        return self._store(plugin_id).get(collection, key)

    def set(
        self, plugin_id: str, collection: str, key: str, document: Mapping[str, Any]
    ) -> None:
        self._store(plugin_id).set(collection, key, document)

    def delete(self, plugin_id: str, collection: str, key: str) -> bool:
        return self._store(plugin_id).delete(collection, key)

    def query(
        self,
        plugin_id: str,
        collection: str,
        filter: Mapping[str, Any] | None,
        *,
        limit: int,
        cursor: str | None,
    ) -> tuple[tuple[dict[str, Any], ...], str | None]:
        page = self._store(plugin_id).query(collection, filter, limit=limit, cursor=cursor)
        return tuple(entry.document for entry in page.items), page.next_cursor

    def transaction(self, plugin_id: str) -> AbstractContextManager[None]:
        return self._store(plugin_id).transaction()

    # --------------------------------------------------------- blobs/tmp ----

    def blob_put(self, plugin_id: str, name: str, data: bytes | Path) -> str:
        _validate_safe_name("blob", name)
        target_dir = self._isolate(plugin_id, "blobs")
        target_dir.mkdir(parents=True, exist_ok=True)
        target = self._isolate(plugin_id, f"blobs/{name}")
        if isinstance(data, Path):
            payload = self._contain_source(plugin_id, data).read_bytes()
        else:
            payload = data
        target.write_bytes(payload)
        return name

    def blob_get(self, plugin_id: str, ref: str) -> bytes:
        _validate_safe_name("blob", ref)
        path = self._isolate(plugin_id, f"blobs/{ref}")
        if not path.is_file():
            msg = f"Unknown blob {ref!r}"
            raise CapabilityNotFound(msg)
        return path.read_bytes()

    def blob_path(self, plugin_id: str, ref: str) -> Path:
        _validate_safe_name("blob", ref)
        return self._isolate(plugin_id, f"blobs/{ref}")

    def tmp_write(self, plugin_id: str, name: str, data: bytes) -> Path:
        _validate_safe_name("tmp file", name)
        path = self._isolate(plugin_id, f"tmp/{name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def tmp_read(self, plugin_id: str, name: str) -> bytes:
        _validate_safe_name("tmp file", name)
        path = self._isolate(plugin_id, f"tmp/{name}")
        if not path.is_file():
            msg = f"Unknown tmp file {name!r}"
            raise CapabilityNotFound(msg)
        return path.read_bytes()

    def tmp_path(self, plugin_id: str, name: str) -> Path:
        _validate_safe_name("tmp file", name)
        return self._isolate(plugin_id, f"tmp/{name}")

    def tmp_clear(self, plugin_id: str) -> None:
        tmp_dir = self._isolate(plugin_id, "tmp")
        if tmp_dir.is_dir():
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def stop(self, plugin_id: str) -> None:
        with self._lock:
            store = self._stores.pop(plugin_id, None)
        if store is not None:
            store.close()


class _PluginStore:
    """One open plugin store: the plugin's SQLite file (``storage.db``)
    opened by the Core, thread-safe (STOR-002), document/KV only."""

    def __init__(self, storage_manager: StorageManager, plugin_id: str) -> None:
        space = storage_manager.provision(plugin_id)
        connection = sqlite3.connect(
            space.storage_db_path, isolation_level=None, check_same_thread=False
        )
        DocumentStore.create_schema(connection)
        self._store = DocumentStore(connection)
        self._connection = connection
        self._lock = threading.Lock()

    def get(self, collection: str, key: str) -> dict[str, Any] | None:
        with self._lock:
            return self._store.get(collection, key)

    def set(self, collection: str, key: str, document: Mapping[str, Any]) -> None:
        with self._lock:
            self._store.set(collection, key, document)

    def delete(self, collection: str, key: str) -> bool:
        with self._lock:
            return self._store.delete(collection, key)

    def query(
        self,
        collection: str,
        filter: Mapping[str, Any] | None,
        *,
        limit: int,
        cursor: str | None,
    ) -> KvPage:
        with self._lock:
            return self._store.query(collection, filter, limit=limit, cursor=cursor)

    def transaction(self) -> AbstractContextManager[None]:
        @contextmanager
        def _transaction() -> Iterator[None]:
            with self._lock, self._store.transaction():
                yield

        return _transaction()

    def close(self) -> None:
        with self._lock, suppress(sqlite3.Error):
            self._connection.close()


# --------------------------------------------------------------------------
# events (arch. 07 §3.6, CORE-005, ARCH-004 — TEMPORARY perimeter)
# --------------------------------------------------------------------------


class SdkEventProvider(EventProvider):
    """Publication/subscription with the **temporary** namespace check:
    ``event.<plugin_id>.*`` only (phase 05 replaces it with the full
    PermissionManager model — prompt 03-01 task 10)."""

    def __init__(self, event_bus: EventBus | None) -> None:
        self._event_bus = event_bus

    def _require_bus(self) -> EventBus:
        if self._event_bus is None:
            msg = "The events service is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        return self._event_bus

    @staticmethod
    def _in_namespace(plugin_id: str, segments: tuple[str, ...]) -> bool:
        return (
            len(segments) >= 3
            and segments[0] == "event"
            and segments[1] == plugin_id
        )

    def publish(self, plugin_id: str, event_type: str, data: Mapping[str, Any]) -> Event:
        bus = self._require_bus()
        try:
            segments = parse_event_type(event_type)
        except ValueError as error:
            raise ValueError(f"Invalid event type {event_type!r}: {error}") from error
        if not self._in_namespace(plugin_id, segments):
            # TEMPORARY authorization check (ARCH-004: verified on every
            # publication, never cached) — phase 05 replaces it.
            logger.warning(
                "TEMPORARY events perimeter: publication of %r refused outside the "
                "namespace of plugin %r (event.%s.*); the full permission model "
                "arrives in phase 05",
                event_type,
                plugin_id,
                plugin_id,
            )
            msg = (
                f"Publication of {event_type!r} is outside the event namespace of "
                f"plugin {plugin_id!r} (event.{plugin_id}.* — temporary perimeter "
                "until phase 05)"
            )
            raise PermissionDenied(msg)
        try:
            published = bus.publish(
                event_type, dict(data), producer=bus.create_producer(f"plugin.{plugin_id}")
            )
        except EventBusNotRunningError as error:
            msg = "The event bus is not running"
            raise CapabilityUnavailable(msg) from error
        except UnknownEventTypeError as error:
            msg = f"Event type {event_type!r} is not declared in the Core catalogue"
            raise CapabilityNotFound(msg) from error
        except InvalidEventPayloadError as error:
            msg = f"Invalid payload for event type {event_type!r}: {error.cause}"
            raise ValueError(msg) from error
        return _to_sdk_event(published)

    def subscribe(
        self,
        plugin_id: str,
        pattern: str,
        dispatcher: Callable[[Event], Any],
        *,
        buffered: bool,
    ) -> Unsubscribe:
        bus = self._require_bus()
        try:
            parsed = parse_pattern(pattern)
        except ValueError as error:
            raise ValueError(f"Invalid subscription pattern {pattern!r}: {error}") from error
        if not self._in_namespace(plugin_id, parsed.segments):
            # TEMPORARY authorization check (ARCH-004) — phase 05 replaces it.
            logger.warning(
                "TEMPORARY events perimeter: subscription %r refused outside the "
                "namespace of plugin %r (event.%s.*); the full permission model "
                "arrives in phase 05",
                pattern,
                plugin_id,
                plugin_id,
            )
            msg = (
                f"Subscription {pattern!r} is outside the event namespace of plugin "
                f"{plugin_id!r} (event.{plugin_id}.* — temporary perimeter until phase 05)"
            )
            raise PermissionDenied(msg)
        try:
            async def _dispatch(event: OrbitEvent) -> None:
                # The wrapper is deliberately async so EventBus delivers it
                # on its drain task instead of sending the SDK proxy through
                # the default executor. The proxy keeps the plugin callback
                # isolated and schedules an async callback on this loop.
                result = dispatcher(_to_sdk_event(event))
                if asyncio.iscoroutine(result):
                    await result

            unsubscribe = bus.subscribe(
                pattern,
                _dispatch,
                consumer=f"plugin.{plugin_id}",
            )
        except EventBusNotRunningError as error:
            msg = "The event bus is not running"
            raise CapabilityUnavailable(msg) from error
        # v1 note: the Core bus always buffers per subscriber (CORE-005); the
        # ``buffered`` flag is accepted for API stability (arch. 07 §3.6).
        _ = buffered
        return unsubscribe


def _to_sdk_event(event: OrbitEvent) -> Event:
    """Translate a Core bus event into the SDK value object (the Core pydantic
    model never crosses to the plugin)."""
    return Event(
        type=event.type,
        payload=dict(event.data),
        event_id=event.meta.event_id,
        timestamp=event.meta.timestamp.isoformat(),
        producer=event.meta.producer,
    )


# --------------------------------------------------------------------------
# resources (arch. 04 §4, STRUCT-003)
# --------------------------------------------------------------------------


class SdkResourceProvider(ResourceProvider):
    """Sandboxed reader of the plugin ``assets/`` folder: resolution and
    containment are enforced Core-side (STRUCT-003); escapes are refused
    **and** journalised."""

    def __init__(self, plugin_folder: Path) -> None:
        self._assets = plugin_folder / "assets"

    def _resolve(self, plugin_id: str, relative: str) -> Path:
        candidate = Path(relative)
        try:
            if candidate.is_absolute():
                raise PermissionDenied(
                    f"Absolute paths are refused in the assets of plugin {plugin_id!r} (STRUCT-003)"
                )
            if ".." in candidate.parts:
                raise PermissionDenied(
                    f"Parent-directory traversal is refused in the assets of plugin "
                    f"{plugin_id!r} (STRUCT-003): {relative!r}"
                )
            resolved = (self._assets / candidate).resolve()
            resolved_assets = self._assets.resolve()
            if resolved != resolved_assets and resolved_assets not in resolved.parents:
                raise PermissionDenied(
                    f"Path resolves outside the assets folder of plugin {plugin_id!r} "
                    f"(STRUCT-003): {relative!r}"
                )
        except PermissionDenied as error:
            logger.warning(
                "STRUCT-003: refused asset path escape attempt for plugin %r "
                "(requested path: %r): %s",
                plugin_id,
                relative,
                error,
            )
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


# --------------------------------------------------------------------------
# lifecycle state source (arch. 07 §4, LC-004)
# --------------------------------------------------------------------------


class SdkLifecycleProvider(LifecycleProvider):
    """Translates the Core ``plugin.<id>.state.changed`` events into SDK
    :class:`~orbit.sdk.contracts.StateChange` values."""

    def __init__(self, event_bus: EventBus | None) -> None:
        self._event_bus = event_bus

    def subscribe_state(
        self, plugin_id: str, dispatcher: Callable[[StateChange], None]
    ) -> Unsubscribe:
        if self._event_bus is None:
            msg = "The lifecycle service is not wired in this deployment"
            raise CapabilityUnavailable(msg)

        async def handler(event: OrbitEvent) -> None:
            data = event.data
            dispatcher(
                StateChange(
                    old_state=data.get("old_state"),
                    new_state=str(data.get("new_state", "")),
                )
            )

        return self._event_bus.subscribe(
            f"plugin.{plugin_id}.state.changed",
            handler,
            consumer=f"plugin.{plugin_id}",
        )


# --------------------------------------------------------------------------
# UI navigation (prompt 03-02, CUI-1501..1503)
# --------------------------------------------------------------------------


class SdkUiProvider(UiProvider):
    """Adapter keeping Core ``UiBridge`` errors behind the SDK boundary."""

    def __init__(self, bridge: IUiBridge) -> None:
        self._bridge = bridge

    def register_view(self, plugin_id: str, view: NavigationView) -> str:
        try:
            return self._bridge.register_view(plugin_id, view)
        except UiBridgeError as error:
            logger.warning(
                "UI registration refused for plugin %r: %s (CUI-1503)", plugin_id, error
            )
            raise UiRegistrationError(str(error)) from error

    def unregister_view(self, plugin_id: str, view_id: str) -> None:
        # Undo callbacks are Core-owned and therefore do not expose a Core
        # exception to plugin code.  The lifecycle compensation isolates any
        # unexpected failure through ActivationLedger.
        self._bridge.unregister_view(plugin_id, view_id)
