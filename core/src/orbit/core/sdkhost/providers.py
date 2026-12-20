"""SDK host providers — the Core-side wiring of ``orbit.sdk`` (prompt 03-01,
ARCH-002 direction reversed: the Core imports the SDK, never the opposite).

Each class implements one provider protocol of ``orbit.sdk._host`` on top of
a Core component (EventBus 01-03, ConfigurationManager 01-04, LoggingSystem
01-05, StorageManager 01-06). The plugin never sees these classes: it only
sees the SDK proxies, which guarantee (arch. 03 §4):

1. **identification** — the verified identity is attached by the proxies;
2. **authorization** — checked here, at every invocation, never cached
   (ARCH-004): since prompt 05-02 the event surfaces go through the
   PermissionManager (arch. 12 §3 policy, audited in the append-only
   AuditLog); the path sandboxes (STOR-001, STRUCT-003) stay enforced here;
3. **encadrement** — timeouts live in the SDK guards (GLOB-003, SDK-003)
   and, for the capability invocations, in the Core invocation pipeline;
4. **audit** — the append-only AuditLog records the authorization decisions
   (access granted/denied) and the quota refusals.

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
from typing import TYPE_CHECKING, Any, cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError as JsonSchemaError

from orbit.core.config.errors import (
    ConfigurationConflictError,
    ConfigurationValidationError,
    ConfigurationWriteError,
)
from orbit.core.config.manager import RESERVED_OVERRIDE_KEYS
from orbit.core.events.bus import EventBusNotRunningError, InvalidEventPayloadError
from orbit.core.events.model import OrbitEvent, UnknownEventTypeError
from orbit.core.events.patterns import parse_event_type, parse_pattern
from orbit.core.logging.context import bind_context, plugin_logger
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.permissions.errors import (
    CapabilityRefError,
    PermissionLayerError,
)
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.permissions.requests import AccessRequestRegistry
from orbit.core.storage.errors import StorageIsolationError
from orbit.core.storage.kv import DocumentStore, KvPage
from orbit.core.ui.bridge import IUiBridge, UiBridgeError
from orbit.sdk._host import (
    ConfigProvider,
    EventProvider,
    LifecycleProvider,
    LoggerProvider,
    PermissionsProvider,
    ResourceProvider,
    SecretsProvider,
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
    ValidationFailed,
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
    "SdkPermissionsProvider",
    "SdkResourceProvider",
    "SdkStorageProvider",
    "SdkUiProvider",
]

logger = logging.getLogger("orbit.core.sdkhost")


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

    def correlation_scope(self, plugin_id: str, invocation_id: str) -> AbstractContextManager[Any]:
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
        permission_manager: PermissionManager | None = None,
    ) -> None:
        self._configuration = configuration
        self._defaults = dict(defaults)
        self._schema_path = schema_path
        self._plugin_id = plugin_id
        self._host_loop = host_loop
        self._permission_manager = permission_manager
        self._validator: Draft202012Validator | None = None
        self._lock = threading.Lock()
        self._watcher: ConfigFileWatcher | None = None
        self._watcher_task: Any | None = None
        self._callbacks: list[Callable[[ConfigChange], None]] = []
        self._last_valid: dict[str, Any] | None = None
        self._unsubscribe_saved: Callable[[], None] | None = (
            configuration.subscribe_plugin_config(plugin_id, self._on_saved_config)
            if configuration is not None
            else None
        )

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
        self._deliver_changes(previous, candidate)

    def _on_saved_config(self, candidate: dict[str, Any]) -> None:
        """A validated save just happened (15-10): deliver the hot change once.

        The file watcher also observes our own atomic write; because
        ``_last_valid`` is updated here, its later poll computes an empty diff
        and never sends a second, inconsistent notification.
        """
        previous = self._last_valid if self._last_valid is not None else {}
        self._last_valid = dict(candidate)
        self._deliver_changes(previous, candidate)

    def _deliver_changes(
        self, previous: Mapping[str, Any], candidate: Mapping[str, Any]
    ) -> None:
        changes = _diff_mappings(previous, candidate)
        if not changes:
            return
        self._last_valid = dict(candidate)
        for callback in list(self._callbacks):
            for change in changes:
                try:
                    callback(change)
                except Exception:
                    logger.exception(
                        "Isolated failure of a plugin config on_change callback (%s)",
                        self._plugin_id,
                    )

    # ------------------------------------------------------------- writes ---

    def _schema(self) -> dict[str, Any] | None:
        validator = self._load_validator()
        if validator is None:
            return None
        schema = validator.schema
        return dict(schema) if isinstance(schema, Mapping) else None

    def _require_writable(self, plugin_id: str) -> ConfigurationManager:
        if plugin_id != self._plugin_id:
            msg = f"Configuration write for {plugin_id!r} outside this provider's plugin"
            raise PermissionDenied(msg)
        if self._configuration is None:
            raise CapabilityUnavailable(
                "The configuration service is not wired in this deployment"
            )
        return self._configuration

    def revision(self, plugin_id: str) -> str:
        configuration = self._require_writable(plugin_id)
        try:
            return configuration.plugin_config_revision(
                plugin_id, schema=self._schema(), defaults=self._defaults
            )
        except ConfigurationValidationError as error:
            raise ValidationFailed(str(error)) from error

    def save(
        self, plugin_id: str, patch: Mapping[str, Any], if_revision: str | None
    ) -> Mapping[str, Any]:
        configuration = self._require_writable(plugin_id)
        if self._permission_manager is not None:
            decision = self._permission_manager.check(
                f"plugin:{plugin_id}", f"config:write:{plugin_id}"
            )
            if not decision.allowed:
                msg = (
                    "Writing the configuration requires the explicit "
                    f"'config:write:{plugin_id}' grant (default deny, PERM-002)"
                )
                raise PermissionDenied(msg)
        try:
            result = configuration.save_plugin_config(
                plugin_id,
                patch,
                principal=f"plugin:{plugin_id}",
                schema=self._schema(),
                defaults=self._defaults,
                if_revision=if_revision,
            )
        except ConfigurationConflictError as error:
            raise ValidationFailed(f"conflict: {error}") from error
        except ConfigurationValidationError as error:
            raise ValidationFailed(str(error)) from error
        except ConfigurationWriteError as error:
            raise SdkError(f"The configuration could not be written: {error}") from error
        return {
            "revision": str(result["revision"]),
            "config": dict(result["config"]),
        }

    def stop(self, plugin_id: str) -> None:
        """Stop the watcher and drop the callbacks (idempotent; Stop teardown)."""
        self._callbacks.clear()
        if self._unsubscribe_saved is not None:
            self._unsubscribe_saved()
            self._unsubscribe_saved = None
        if self._watcher_task is not None:
            self._watcher_task.cancel()
            self._watcher_task = None
        self._watcher = None


def _diff_mappings(previous: Mapping[str, Any], candidate: Mapping[str, Any]) -> list[ConfigChange]:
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

    def set(self, plugin_id: str, collection: str, key: str, document: Mapping[str, Any]) -> None:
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
# events (arch. 07 §3.6, CORE-005, ARCH-004 — authorization by the
# PermissionManager, prompt 05-02)
# --------------------------------------------------------------------------


class SdkEventProvider(EventProvider):
    """Publication/subscription under the PermissionManager policy (prompt
    05-02, arch. 12 §3/§5): the event object ``event:publish:<type>`` /
    ``event:subscribe:<pattern>`` is evaluated at **every** call — the
    plugin's own space is the PERM-001 documented exception, everything else
    requires an active grant (abonnement à autrui = refus par défaut). Every
    decision is audited by the manager (append-only, PERM-007). This
    replaces the TEMPORARY namespace-only perimeter of prompt 03-01."""

    def __init__(self, event_bus: EventBus | None, permission_manager: Any) -> None:
        self._event_bus = event_bus
        self._permission_manager = permission_manager

    def _require_bus(self) -> EventBus:
        if self._event_bus is None:
            msg = "The events service is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        return self._event_bus

    def publish(self, plugin_id: str, event_type: str, data: Mapping[str, Any]) -> Event:
        bus = self._require_bus()
        try:
            parse_event_type(event_type)
        except ValueError as error:
            raise ValueError(f"Invalid event type {event_type!r}: {error}") from error
        # Authorization (prompt 05-02, ARCH-004: verified on every
        # publication, never cached) — the decision is audited by the
        # PermissionManager (PERM-007).
        decision = self._permission_manager.check(
            f"plugin:{plugin_id}", f"event:publish:{event_type}"
        )
        if not decision.allowed:
            raise PermissionDenied(
                f"Publication of {event_type!r} is denied for plugin {plugin_id!r} "
                f"({decision.cause.value}): the plugin's own space is "
                f"event.{plugin_id}.* (arch. 12 §3)"
            )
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
            parse_pattern(pattern)
        except ValueError as error:
            raise ValueError(f"Invalid subscription pattern {pattern!r}: {error}") from error
        # Authorization (prompt 05-02): subscription outside the plugin's
        # own space is refused by default (arch. 12 §3) unless a grant
        # covers the event object; the decision is audited.
        decision = self._permission_manager.check(
            f"plugin:{plugin_id}", f"event:subscribe:{pattern}"
        )
        if not decision.allowed:
            raise PermissionDenied(
                f"Subscription {pattern!r} is denied for plugin {plugin_id!r} "
                f"({decision.cause.value}): subscribing to the events of others is "
                "refused by default (arch. 12 §3)"
            )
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
    """Adapter keeping Core ``UiBridge`` errors behind the SDK boundary.

    Prompt 09-01: the same provider exposes ``ctx.ui.notify``; the
    notification ``source`` is stamped from the verified ``plugin_id``
    (CUI-1301) and never read from the emitter payload.
    """

    def __init__(
        self,
        bridge: IUiBridge,
        notification_center: Any = None,
        action_requests: Any = None,
        view_actions: Any = None,
        descriptor_registry: Any = None,
    ) -> None:
        self._bridge = bridge
        self._notification_center = notification_center
        self._action_requests = action_requests
        #: Prompt 15-06: the Core ``ViewActionRegistry`` behind
        #: ``ctx.ui.register_action``. ``None`` keeps the surface closed.
        self._view_actions = view_actions
        #: Prompt 15-07: the Core ``ViewDescriptorRegistry`` behind
        #: ``ctx.ui.publish_view``. ``None`` keeps the surface closed.
        self._descriptors = descriptor_registry

    def register_view(self, plugin_id: str, view: NavigationView) -> str:
        try:
            return self._bridge.register_view(plugin_id, view)
        except UiBridgeError as error:
            logger.warning("UI registration refused for plugin %r: %s (CUI-1503)", plugin_id, error)
            raise UiRegistrationError(str(error)) from error

    def unregister_view(self, plugin_id: str, view_id: str) -> None:
        # Undo callbacks are Core-owned and therefore do not expose a Core
        # exception to plugin code.  The lifecycle compensation isolates any
        # unexpected failure through ActivationLedger.
        self._bridge.unregister_view(plugin_id, view_id)

    def register_action(
        self,
        plugin_id: str,
        name: str,
        handler: Any,
        *,
        source: str = "in-process",
    ) -> str:
        """Register one view-action handler under the verified identity.

        The ``plugin_id`` is the Core-verified identity (PERM-004), never a
        plugin-supplied value. A registration error crosses the SDK boundary
        as the canonical ``UiRegistrationError``.
        """
        from orbit.core.ui.view_actions import ViewActionError
        from orbit.sdk.errors import UiRegistrationError

        if self._view_actions is None:
            raise CapabilityUnavailable("The view action service is not wired in this deployment")
        try:
            return str(self._view_actions.register(plugin_id, name, handler, source=source))
        except ViewActionError as error:
            logger.warning("View action registration refused for plugin %r: %s", plugin_id, error)
            raise UiRegistrationError(str(error)) from error

    def unregister_action(self, plugin_id: str, name: str) -> None:
        """Withdraw one view-action handler (LC-006, idempotent)."""
        if self._view_actions is None:
            return
        self._view_actions.unregister(plugin_id, name)

    def publish_view(
        self, plugin_id: str, view_id: str, descriptor: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Publish one descriptor through the Core registry (15-07).

        The ``plugin_id`` is the Core-verified identity (PERM-004); the Core
        allocates the revision atomically and answers
        ``{"view_id", "revision"}``. A registry refusal crosses the SDK
        boundary as the canonical ``ValidationFailed``.
        """
        from orbit.core.ui.descriptors import ViewDescriptorError

        if self._descriptors is None:
            raise CapabilityUnavailable(
                "The view publication service is not wired in this deployment"
            )
        try:
            return cast(
                "dict[str, Any]",
                self._descriptors.publish_from_plugin(plugin_id, view_id, dict(descriptor)),
            )
        except ViewDescriptorError as error:
            logger.warning("View publication refused for plugin %r: %s", plugin_id, error)
            raise ValidationFailed(str(error)) from error

    def notify(self, plugin_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Deliver one notification with the **verified** source (CUI-1301).

        The emitter payload can never carry ``source``: the SDK proxy already
        rejects it, and this provider stamps ``plugin:<plugin_id>`` again as
        defence in depth. Core-internal validation failures cross back as
        canonical SDK errors (GLOB-003).
        """
        from orbit.core.notifications.model import (
            NotificationAction,
            NotificationCategory,
            NotificationLevel,
            NotificationPriority,
            NotificationRequestState,
        )

        if not plugin_id:
            logger.warning("CUI-1301: notification refused — no verified plugin identity")
            raise PermissionDenied("A notification requires a verified plugin identity")
        if "source" in payload and payload["source"] is not None:
            logger.warning(
                "CUI-1301: notification source spoofing rejected for plugin %r "
                "(requested source=%r)",
                plugin_id,
                payload.get("source"),
            )
            raise PermissionDenied("The notification source is injected by the Core (CUI-1301)")
        center = self._notification_center
        if center is None:
            raise CapabilityUnavailable("The notification service is not wired in this deployment")
        try:
            notification = center.emit(
                source=f"plugin:{plugin_id}",
                title=str(payload.get("title", "")),
                body=str(payload.get("body", "")),
                category=NotificationCategory(str(payload.get("category", "informative"))),
                level=NotificationLevel(str(payload.get("level", "info"))),
                priority=NotificationPriority(str(payload.get("priority", "normal"))),
                actions=tuple(
                    NotificationAction.from_dict(dict(action))
                    for action in payload.get("actions", ())
                ),
                expires_at=payload.get("expires_at"),
                context=dict(payload.get("context") or {}),
                request_state=(
                    NotificationRequestState(str(payload["request_state"]))
                    if payload.get("request_state")
                    else None
                ),
            )
        except ValueError as error:
            raise ValidationFailed(str(error)) from error
        return cast("dict[str, Any]", notification.as_dict())

    def notify_request(self, plugin_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Create one action request with the **verified** source (09-02).

        The lifecycle is Core-owned: this provider never executes the chosen
        action, it only persists the request and returns its identifier. The
        human answer is relayed later on the emitter's own event space.
        """
        from orbit.core.notifications.model import NotificationLevel, NotificationPriority
        from orbit.core.notifications.requests import ActionRequestError

        if not plugin_id:
            logger.warning("CUI-1301: request refused — no verified plugin identity")
            raise PermissionDenied("An action request requires a verified plugin identity")
        if "source" in payload and payload["source"] is not None:
            logger.warning("CUI-1301: request source spoofing rejected for plugin %r", plugin_id)
            raise PermissionDenied("The notification source is injected by the Core (CUI-1301)")
        manager = self._action_requests
        if manager is None:
            raise CapabilityUnavailable(
                "The action-request service is not wired in this deployment"
            )
        try:
            notification = manager.create(
                source=f"plugin:{plugin_id}",
                title=str(payload.get("title", "")),
                body=str(payload.get("body", "")),
                actions=tuple(dict(action) for action in payload.get("actions") or ()),
                priority=NotificationPriority(str(payload.get("priority", "normal"))),
                level=NotificationLevel(str(payload.get("level", "info"))),
                expires_at=payload.get("expires_at"),
                context=dict(payload.get("context") or {}),
            )
        except (ValueError, ActionRequestError) as error:
            raise ValidationFailed(str(error)) from error
        return {**notification.as_dict(), "request_id": notification.id}

    def cancel_request(self, plugin_id: str, request_id: str) -> dict[str, Any]:
        """Cancel a pending request of the verified emitter only (CUI-1310)."""
        from orbit.core.notifications.requests import (
            ActionRequestForbiddenError,
            ActionRequestNotFoundError,
            ActionRequestStateError,
        )

        if not plugin_id:
            raise PermissionDenied("A cancellation requires a verified plugin identity")
        manager = self._action_requests
        if manager is None:
            raise CapabilityUnavailable(
                "The action-request service is not wired in this deployment"
            )
        try:
            resolution = manager.cancel(request_id, plugin_id=plugin_id)
        except ActionRequestForbiddenError as error:
            raise PermissionDenied(str(error)) from error
        except ActionRequestNotFoundError as error:
            raise CapabilityNotFound(str(error)) from error
        except ActionRequestStateError as error:
            raise ValidationFailed(str(error)) from error
        return cast("dict[str, Any]", resolution.as_dict())


class SdkPermissionsProvider(PermissionsProvider):
    """Core-side consultation view of the caller's own authorization
    (prompt 05-03 task 5, arch. 07 §3.9, SDK-004).

    Strictly **read-side**: ``my_grants`` projects the grants of the
    verified ``plugin:<id>`` principal from the AuthorizationRegistry,
    ``is_authorized`` is the point-in-time consultation (CAP-005: fresh
    evaluation on every call, creates and modifies nothing) and
    ``request_access`` delegates to the non-blocking access request
    (CAP-003) — the same Core surface as ``ctx.capabilities.request_access``
    (arch. 07 §3.9 alias). **No mutation method exists**: a grant is created
    only by a human decision through the administration (PERM-002,
    DEC-V11).

    Core-internal failures are converted into canonical SDK errors
    (GLOB-003).
    """

    def __init__(
        self,
        *,
        authorization_registry: AuthorizationRegistry,
        permission_manager: PermissionManager,
        request_registry: AccessRequestRegistry,
    ) -> None:
        self._authorization = authorization_registry
        self._manager = permission_manager
        self._requests = request_registry

    def my_grants(self, *, plugin_id: str) -> list[dict[str, Any]]:
        """The grants of the verified caller (all states, CUI-801: nothing
        disappears silently — the plugin reads the ``state`` field)."""
        consumer = f"plugin:{plugin_id}"
        try:
            grants = self._authorization.list(consumer=consumer)
        except PermissionLayerError as error:
            raise SdkError(f"The grant consultation of {consumer!r} failed: {error}") from error
        return [
            {
                "grant_id": grant.grant_id,
                "capability": grant.capability,
                "provider": grant.provider,
                "state": grant.state.value,
                "granted_by": grant.granted_by,
                "granted_at": grant.granted_at,
                "reason": grant.reason,
                "scope": grant.scope,
            }
            for grant in grants
        ]

    def is_authorized(self, *, plugin_id: str, capability: str) -> bool:
        """Point-in-time consultation (CAP-005). A malformed reference is
        the canonical ``CapabilityNotFound`` (consistent with the
        invocation pipeline); a well-formed unknown capability simply
        answers ``False``."""
        try:
            ref = parse_capability_ref(capability)
        except CapabilityRefError as error:
            raise CapabilityNotFound(f"Unknown capability reference {capability!r}") from error
        return self._manager.evaluate(f"plugin:{plugin_id}", ref).allowed

    def request_access(self, *, plugin_id: str, capability: str, reason: str) -> dict[str, Any]:
        """The non-blocking access request (CAP-003) — the alias target of
        ``ctx.permissions.request`` (arch. 07 §3.9)."""
        consumer = f"plugin:{plugin_id}"
        try:
            request = self._requests.create(consumer, capability, reason)
        except CapabilityRefError as error:
            raise CapabilityNotFound(f"Unknown capability reference {capability!r}") from error
        except PermissionLayerError as error:
            raise SdkError(f"The access request of {consumer!r} failed: {error}") from error
        return {
            "request_id": request.request_id,
            "capability": request.capability,
            "reason": request.reason,
            "state": request.state.value,
            "created_at": request.created_at,
        }


class SdkSecretsProvider(SecretsProvider):
    """Core-side ``ctx.secrets`` provider (prompt 08-02, OQ-07/DEC-V25).

    Forwards to the :class:`~orbit.core.secrets.manager.SecretsManager`:
    values are encrypted at rest in the plugin's data space and never logged.
    A ``None`` manager keeps the surface closed (``CapabilityUnavailable``).
    """

    def __init__(self, manager: Any) -> None:
        self._manager = manager

    def _require(self) -> Any:
        if self._manager is None:
            raise CapabilityUnavailable("The secrets service is not wired in this deployment")
        return self._manager

    def set(self, plugin_id: str, name: str, value: str) -> None:
        from orbit.core.secrets.manager import SecretsError

        try:
            self._require().set(plugin_id, name, value)
        except SecretsError as error:
            raise SdkError(f"The secret {name!r} could not be stored: {error}") from error

    def get(self, plugin_id: str, name: str) -> str | None:
        from orbit.core.secrets.manager import SecretsError

        try:
            value: str | None = self._require().get(plugin_id, name)
            return value
        except SecretsError as error:
            raise SdkError(f"The secret {name!r} could not be read: {error}") from error

    def delete(self, plugin_id: str, name: str) -> bool:
        from orbit.core.secrets.manager import SecretsError

        try:
            deleted: bool = self._require().delete(plugin_id, name)
            return deleted
        except SecretsError as error:
            raise SdkError(f"The secret {name!r} could not be deleted: {error}") from error
