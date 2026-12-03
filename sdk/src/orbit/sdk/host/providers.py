"""IPC-backed implementations of the SDK host provider protocols (RT-004).

A subprocess plugin still receives the very same :class:`~orbit.sdk.PluginContext`
as an in-process plugin (DEC-V03). Only the providers behind the public
proxies change: every call becomes an ``sdk/*`` or ``registry/*`` request over
``orbit.ipc/1``. The plugin never opens the Core SQLite file and never talks to
the Core directly (STOR-002, ARCH-002).
"""

from __future__ import annotations

import base64
import itertools
import logging
from collections.abc import Callable, Mapping
from contextlib import contextmanager, nullcontext, suppress
from dataclasses import asdict
from pathlib import Path
from typing import Any, ClassVar, cast

from orbit.ipc.connection import IpcConnection
from orbit.ipc.messages import canonical_to_sdk_error
from orbit.sdk._host import (
    CapabilitiesProvider,
    ConfigProvider,
    EventProvider,
    LifecycleProvider,
    LoggerProvider,
    PermissionsProvider,
    ResourceProvider,
    SdkProviders,
    StorageProvider,
    UiProvider,
)
from orbit.sdk._state import ContextState
from orbit.sdk.contracts import ConfigChange, Event, StateChange, Unsubscribe
from orbit.sdk.errors import CapabilityUnavailable
from orbit.sdk.ui import NavigationView

__all__ = ["IpcProviders"]


def _encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _decode(payload: str) -> bytes:
    return base64.b64decode(payload.encode("ascii"), validate=True)


class _IdentityFilter(logging.Filter):
    """Stamp Core-controlled identity fields on the plugin's log records."""

    def __init__(self, plugin_id: str, instance_id: str) -> None:
        super().__init__()
        self._plugin_id = plugin_id
        self._instance_id = instance_id

    def filter(self, record: logging.LogRecord) -> bool:
        """Add identity fields; a plugin cannot set them itself."""
        record.plugin_id = self._plugin_id
        record.instance_id = self._instance_id
        return True


class _IpcLogHandler(logging.Handler):
    """Bridge the plugin's stdlib logger to ``log/emit`` notifications."""

    _LEVELS: ClassVar[dict[int, str]] = {
        logging.DEBUG: "debug",
        logging.INFO: "info",
        logging.WARNING: "warning",
        logging.ERROR: "error",
        logging.CRITICAL: "error",
    }

    def __init__(self, connection: IpcConnection, plugin_id: str) -> None:
        super().__init__(level=logging.DEBUG)
        self._connection = connection
        self._plugin_id = plugin_id

    def emit(self, record: logging.LogRecord) -> None:
        """Forward one record with Core-controlled identity fields."""
        reserved = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__)
        fields = {
            key: value
            for key, value in record.__dict__.items()
            if key not in reserved and not key.startswith("_")
        }
        fields["plugin_id"] = self._plugin_id
        with suppress(Exception):
            self._connection.notify(
                "log/emit",
                {
                    "level": self._LEVELS.get(record.levelno, "info"),
                    "message": record.getMessage(),
                    "fields": fields,
                },
            )


class _IpcProvider:
    """Common request helper: apply the shared timeout and error mapping."""

    def __init__(self, connection: IpcConnection, state: ContextState, timeout_ms: int) -> None:
        self._connection = connection
        self._state = state
        self._timeout_ms = timeout_ms

    def _call(self, method: str, **params: Any) -> Any:
        self._state.require_alive()
        try:
            return self._connection.request(method, params, timeout_ms=self._timeout_ms)
        except Exception as error:
            from orbit.ipc.messages import RpcError

            if isinstance(error, RpcError):
                raise canonical_to_sdk_error(error) from error
            raise

    def _notify(self, method: str, **params: Any) -> None:
        self._state.require_alive()
        self._connection.notify(method, params)


class IpcLoggerProvider(_IpcProvider, LoggerProvider):
    """Sends ``log/emit`` notifications; identity is injected Core-side."""

    def __init__(
        self,
        connection: IpcConnection,
        state: ContextState,
        timeout_ms: int,
        *,
        plugin_id: str,
        instance_id: str,
    ) -> None:
        super().__init__(connection, state, timeout_ms)
        self._logger = logging.getLogger(f"orbit.plugins.{plugin_id}")
        self._logger.setLevel(logging.DEBUG)
        self._logger.addFilter(_IdentityFilter(plugin_id, instance_id))
        self._logger.addHandler(_IpcLogHandler(connection, plugin_id))

    def get_logger(self, plugin_id: str) -> logging.Logger:
        """Return the stdlib logger whose records carry the verified identity."""
        return self._logger

    def correlation_scope(self, plugin_id: str, invocation_id: str) -> Any:
        """Correlation is stamped by the Core on the ``log/emit`` message."""
        return nullcontext()

    def emit(self, level: str, message: str, fields: Mapping[str, Any]) -> None:
        """Forward one structured log record to the Core."""
        self._notify("log/emit", level=level, message=message, fields=dict(fields))


class IpcConfigProvider(_IpcProvider, ConfigProvider):
    """Merged values read from the Core; hot changes arrive as notifications."""

    def __init__(self, connection: IpcConnection, state: ContextState, timeout_ms: int) -> None:
        super().__init__(connection, state, timeout_ms)
        self._callbacks: dict[str, Callable[[ConfigChange], None]] = {}
        self._ids = itertools.count(1)

    def merged_values(self, plugin_id: str) -> Mapping[str, Any]:
        """Request the schema-validated merged configuration from the Core."""
        return dict(self._call("sdk/config.values")["values"])

    def subscribe_changes(
        self, plugin_id: str, callback: Callable[[ConfigChange], None]
    ) -> Unsubscribe:
        """Register a local callback for ``sdk/config.changed`` deliveries."""
        key = f"cfg-{next(self._ids)}"
        self._callbacks[key] = callback

        def _unsubscribe() -> None:
            self._callbacks.pop(key, None)

        return _unsubscribe

    def changed(self, path: str, old: Any, new: Any) -> None:
        """Dispatch one Core-stamped hot change to the local callbacks."""
        change = ConfigChange(path=path, old=old, new=new)
        for callback in list(self._callbacks.values()):
            callback(change)

    def stop(self, plugin_id: str) -> None:
        """Drop local callbacks (the Core stops its watcher at Stop)."""
        self._callbacks.clear()


class IpcStorageProvider(_IpcProvider, StorageProvider):
    """Every storage operation is proxied through ``sdk/storage.*``."""

    def __init__(self, connection: IpcConnection, state: ContextState, timeout_ms: int) -> None:
        super().__init__(connection, state, timeout_ms)
        self._in_transaction = False

    def get(self, plugin_id: str, collection: str, key: str) -> dict[str, Any] | None:
        """Read one document through the Core (never from a local SQLite file)."""
        document = self._call("sdk/storage.get", collection=collection, key=key)["document"]
        return cast("dict[str, Any] | None", document)

    def set(self, plugin_id: str, collection: str, key: str, document: Mapping[str, Any]) -> None:
        """Write one document through the Core."""
        self._call("sdk/storage.set", collection=collection, key=key, document=dict(document))

    def delete(self, plugin_id: str, collection: str, key: str) -> bool:
        """Delete one document through the Core."""
        return bool(self._call("sdk/storage.delete", collection=collection, key=key)["deleted"])

    def query(
        self,
        plugin_id: str,
        collection: str,
        filter: Mapping[str, Any] | None,
        *,
        limit: int,
        cursor: str | None,
    ) -> tuple[tuple[dict[str, Any], ...], str | None]:
        """Query one page through the Core."""
        result = self._call(
            "sdk/storage.query",
            collection=collection,
            filter=dict(filter) if filter is not None else None,
            limit=limit,
            cursor=cursor,
        )
        return tuple(result["items"]), result["next_cursor"]

    def transaction(self, plugin_id: str) -> Any:
        """Begin a Core-side atomic transaction, commit on success."""
        provider = self

        @contextmanager
        def _transaction() -> Any:
            if provider._in_transaction:
                msg = "Nested KV transactions are not supported over orbit.ipc/1"
                raise CapabilityUnavailable(msg)
            tx_id = provider._call("sdk/storage.tx_begin")["tx_id"]
            provider._in_transaction = True
            operation = "tx_commit"
            try:
                yield
            except BaseException:
                operation = "tx_rollback"
                raise
            finally:
                provider._call(f"sdk/storage.{operation}", tx_id=tx_id)
                provider._in_transaction = False

        return _transaction()

    def blob_put(self, plugin_id: str, name: str, data: bytes | Path) -> str:
        """Store a blob through the Core (bytes are base64-encoded on the wire)."""
        payload = data.read_bytes() if isinstance(data, Path) else data
        return str(self._call("sdk/storage.blob_put", name=name, data_b64=_encode(payload))["ref"])

    def blob_get(self, plugin_id: str, ref: str) -> bytes:
        """Read a blob through the Core."""
        return _decode(self._call("sdk/storage.blob_get", ref=ref)["data_b64"])

    def blob_path(self, plugin_id: str, ref: str) -> Path:
        """Return the Core-confined path handle (no direct file access)."""
        return Path(self._call("sdk/storage.blob_path", ref=ref)["path"])

    def tmp_write(self, plugin_id: str, name: str, data: bytes) -> Path:
        """Write a tmp file through the Core."""
        return Path(self._call("sdk/storage.tmp_write", name=name, data_b64=_encode(data))["path"])

    def tmp_read(self, plugin_id: str, name: str) -> bytes:
        """Read a tmp file through the Core."""
        return _decode(self._call("sdk/storage.tmp_read", name=name)["data_b64"])

    def tmp_path(self, plugin_id: str, name: str) -> Path:
        """Return the Core-confined tmp path handle."""
        return Path(self._call("sdk/storage.tmp_path", name=name)["path"])

    def tmp_clear(self, plugin_id: str) -> None:
        """Purge the tmp space through the Core."""
        self._call("sdk/storage.tmp_clear")

    def stop(self, plugin_id: str) -> None:
        """Ask the Core to close this plugin's store connection."""
        self._call("sdk/storage.stop")


class IpcEventProvider(_IpcProvider, EventProvider):
    """Publication goes to the Core; deliveries arrive as notifications."""

    def __init__(self, connection: IpcConnection, state: ContextState, timeout_ms: int) -> None:
        super().__init__(connection, state, timeout_ms)
        self._callbacks: dict[str, Callable[[Event], Any]] = {}
        self._ids = itertools.count(1)

    def publish(self, plugin_id: str, event_type: str, data: Mapping[str, Any]) -> Event:
        """Publish through the Core's guarded bus."""
        result = self._call("sdk/events.publish", event_type=event_type, payload=dict(data))
        return Event(**result["event"])

    def subscribe(
        self,
        plugin_id: str,
        pattern: str,
        dispatcher: Callable[[Event], Any],
        *,
        buffered: bool,
    ) -> Unsubscribe:
        """Subscribe through the Core and dispatch delivered events locally."""
        _ = buffered  # Core bus always buffers in v1 (arch. 07 §3.6)
        key = f"evt-{next(self._ids)}"
        self._callbacks[key] = dispatcher
        self._call("sdk/events.subscribe", subscription_id=key, pattern=pattern)

        def _unsubscribe() -> None:
            self._callbacks.pop(key, None)
            with suppress(Exception):  # unsubscribe is idempotent by contract
                self._call("sdk/events.unsubscribe", subscription_id=key)

        return _unsubscribe

    def deliver(self, event: Mapping[str, Any]) -> None:
        """Dispatch one Core-stamped event to local subscribers."""
        value = Event(**dict(event))
        for callback in list(self._callbacks.values()):
            callback(value)


class IpcResourceProvider(_IpcProvider, ResourceProvider):
    """Read-only asset access proxied through ``sdk/resource.*``."""

    def read_bytes(self, plugin_id: str, relative: str) -> bytes:
        """Read asset bytes through the Core."""
        return _decode(self._call("sdk/resource.read_bytes", relative=relative)["data_b64"])

    def read_text(self, plugin_id: str, relative: str, encoding: str) -> str:
        """Read asset text through the Core."""
        return str(
            self._call("sdk/resource.read_text", relative=relative, encoding=encoding)["text"]
        )

    def exists(self, plugin_id: str, relative: str) -> bool:
        """Check an asset through the Core."""
        return bool(self._call("sdk/resource.exists", relative=relative)["exists"])

    def stamp(self, plugin_id: str, relative: str) -> int | None:
        """Read a cheap change stamp through the Core."""
        return cast("int | None", self._call("sdk/resource.stamp", relative=relative)["stamp"])


class IpcLifecycleProvider(_IpcProvider, LifecycleProvider):
    """State changes are delivered by the Core as notifications."""

    def __init__(self, connection: IpcConnection, state: ContextState, timeout_ms: int) -> None:
        super().__init__(connection, state, timeout_ms)
        self._callbacks: dict[int, Callable[[StateChange], None]] = {}
        self._ids = itertools.count(1)

    def subscribe_state(
        self, plugin_id: str, dispatcher: Callable[[StateChange], None]
    ) -> Unsubscribe:
        """Register a local state-change callback."""
        key = next(self._ids)
        self._callbacks[key] = dispatcher

        def _unsubscribe() -> None:
            self._callbacks.pop(key, None)

        return _unsubscribe

    def state_change(self, change: Mapping[str, Any]) -> None:
        """Dispatch one Core-stamped state change."""
        value = StateChange(**dict(change))
        for callback in list(self._callbacks.values()):
            callback(value)


class IpcUiProvider(_IpcProvider, UiProvider):
    """Navigation registrations are relayed as ``registry/*`` messages."""

    def __init__(
        self,
        connection: IpcConnection,
        state: ContextState,
        timeout_ms: int,
    ) -> None:
        super().__init__(connection, state, timeout_ms)
        self._views: dict[str, str] = {}

    def register_view(self, plugin_id: str, view: Any) -> str:
        """Relay ``ctx.ui.register_view`` to the Core and return its id."""
        if not isinstance(view, NavigationView):
            msg = "The IPC UI provider expects a NavigationView"
            raise CapabilityUnavailable(msg)
        registration_id = f"{plugin_id}.{view.id}"
        result = self._call(
            "registry/registerView",
            registration_id=registration_id,
            kind="view",
            descriptor=asdict(view),
        )
        confirmed = str(result["id"])
        self._views[confirmed] = registration_id
        # UiAccess records the reversible registration through the context;
        # recording it twice here would send a duplicate unregister at Stop.
        return confirmed

    def unregister_view(self, plugin_id: str, view_id: str) -> None:
        """Withdraw one navigation registration from the Core."""
        registration_id = self._views.pop(view_id, view_id)
        self._call("registry/unregister", registration_id=registration_id, kind="view")


class IpcCapabilitiesProvider(_IpcProvider, CapabilitiesProvider):
    """Capability surface over ``orbit.ipc/1`` (prompt 05-02, arch. 03 §4).

    The invocation is proxied to the Core (``sdk/capabilities.invoke``),
    where the full CORE-006 sequence runs — the Host Agent never resolves,
    authorizes or executes anything locally. The canonical SDK errors
    (``PermissionDenied``, ``QuotaExceeded``...) are rebuilt from the
    channel errors. Exposure over IPC is **not** supported in v1: the
    in-process provider registers the runtime handler against the Core
    registry, which has no IPC channel counterpart yet — the call stays
    refused with :class:`~orbit.sdk.errors.CapabilityUnavailable` (same
    behaviour as an unwired service, no silent capability).
    """

    def expose_capability(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        handler: Callable[[Mapping[str, Any]], Any],
    ) -> str:
        msg = (
            "ctx.capabilities.expose is not supported over orbit.ipc/1 in v1 "
            "(the runtime handler has no IPC counterpart)"
        )
        raise CapabilityUnavailable(msg)

    def withdraw_capability(self, plugin_id: str, ref: str) -> None:
        # Nothing was registered over IPC: the withdrawal is a no-op (the
        # exposure itself is refused, see above).
        _ = (plugin_id, ref)

    def invoke_capability(self, *, plugin_id: str, ref: str, payload: Mapping[str, Any]) -> Any:
        """Invoke through the Core: the authorization and the encadrement
        are applied Core-side, identically to the in-process mode."""
        _ = plugin_id  # the Core derives the verified principal itself
        result = self._call("sdk/capabilities.invoke", ref=ref, payload=dict(payload))
        return result["result"]

    def discover_capabilities(
        self, *, plugin_id: str, kind: str | None = None
    ) -> list[dict[str, Any]]:
        """Discovery proxied to the Core (prompt 05-03, CAP-001): the
        authorization state is computed Core-side, per call, never cached."""
        _ = plugin_id
        result = self._call("sdk/capabilities.discover", kind=kind)
        return list(result["capabilities"])

    def request_access(self, *, plugin_id: str, capability: str, reason: str) -> dict[str, Any]:
        """Non-blocking access request proxied to the Core (CAP-003): the
        pending request is persisted Core-side and returned immediately."""
        _ = plugin_id
        return dict(
            self._call("sdk/capabilities.requestAccess", capability=capability, reason=reason)[
                "request"
            ]
        )

    def is_authorized(self, *, plugin_id: str, capability: str) -> bool:
        """Point-in-time consultation proxied to the Core (CAP-005: no
        cache, evaluated at every call Core-side)."""
        _ = plugin_id
        return bool(
            self._call("sdk/capabilities.isAuthorized", capability=capability)["authorized"]
        )


class IpcPermissionsProvider(_IpcProvider, PermissionsProvider):
    """Consultation view of the caller's own authorization over
    ``orbit.ipc/1`` (prompt 05-03 task 5, arch. 07 §3.9, SDK-004: strictly
    read-side — the channel exposes no mutation of the grants)."""

    def my_grants(self, *, plugin_id: str) -> list[dict[str, Any]]:
        """The verified caller's grants, read Core-side."""
        _ = plugin_id
        return list(self._call("sdk/permissions.myGrants")["grants"])

    def is_authorized(self, *, plugin_id: str, capability: str) -> bool:
        """Point-in-time consultation proxied to the Core (CAP-005)."""
        _ = plugin_id
        return bool(self._call("sdk/permissions.isAuthorized", capability=capability)["authorized"])

    def request_access(self, *, plugin_id: str, capability: str, reason: str) -> dict[str, Any]:
        """The non-blocking access request (CAP-003) — same Core surface
        as ``ctx.capabilities.request_access`` (arch. 07 §3.9 alias)."""
        _ = plugin_id
        return dict(
            self._call("sdk/permissions.request", capability=capability, reason=reason)["request"]
        )


class IpcProviders:
    """Bundle of IPC-backed providers plus notification dispatch."""

    def __init__(
        self,
        connection: IpcConnection,
        *,
        plugin_id: str,
        instance_id: str,
        state: ContextState,
        timeout_ms: int,
    ) -> None:
        self.logger = IpcLoggerProvider(
            connection,
            state,
            timeout_ms,
            plugin_id=plugin_id,
            instance_id=instance_id,
        )
        self.config = IpcConfigProvider(connection, state, timeout_ms)
        self.storage = IpcStorageProvider(connection, state, timeout_ms)
        self.events = IpcEventProvider(connection, state, timeout_ms)
        self.resources = IpcResourceProvider(connection, state, timeout_ms)
        self.lifecycle = IpcLifecycleProvider(connection, state, timeout_ms)
        self.ui = IpcUiProvider(connection, state, timeout_ms)
        self.capabilities = IpcCapabilitiesProvider(connection, state, timeout_ms)
        self.permissions = IpcPermissionsProvider(connection, state, timeout_ms)

    def rebind_state(self, state: ContextState) -> None:
        """Point every provider at the context's single liveness guard.

        :class:`~orbit.sdk.PluginContext` creates its own ``ContextState``.
        Rebinding it here makes Destroy invalidate all proxies at once
        (SDK-002), including ones captured during ``on_initialize``.
        """
        for provider in (
            self.logger,
            self.config,
            self.storage,
            self.events,
            self.resources,
            self.lifecycle,
            self.ui,
            self.capabilities,
            self.permissions,
        ):
            provider._state = state

    def as_sdk_providers(self) -> SdkProviders:
        """Return the bundle consumed by :class:`~orbit.sdk.PluginContext`."""
        return SdkProviders(
            logger=self.logger,
            config=self.config,
            storage=self.storage,
            events=self.events,
            resources=self.resources,
            lifecycle=self.lifecycle,
            ui=self.ui,
            capabilities=self.capabilities,
            permissions=self.permissions,
        )

    def notification(self, method: str, params: Mapping[str, Any]) -> None:
        """Deliver a Core→plugin notification to the right provider."""
        if method == "sdk/config.changed":
            self.config.changed(params["path"], params.get("old"), params.get("new"))
        elif method == "sdk/events.deliver":
            self.events.deliver(params["event"])
        elif method == "sdk/lifecycle.state":
            self.lifecycle.state_change(params["change"])
