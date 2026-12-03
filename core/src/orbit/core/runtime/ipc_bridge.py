"""Core side of ``orbit.ipc/1`` for one Host Agent (prompt 03-05).

The lifecycle dialogue stays in the :class:`~orbit.core.plugins.lifecycle.manager.LifecycleManager`;
this module only answers the plugin→Core requests that the 03-04 Host Agent
proxies (registry, SDK services, health, log). Every operation is delegated to
the same Core providers as in-process activations (ARCH-002/ARCH-003): a
subprocess plugin gains no private permission path and no direct Core handle.
"""

from __future__ import annotations

import base64
import logging
from collections.abc import Mapping
from contextlib import AbstractContextManager, suppress
from typing import Any, ClassVar

from orbit.core.events.bus import EventBus
from orbit.ipc.connection import IpcConnection, RpcMessage
from orbit.ipc.messages import RpcError
from orbit.sdk._host import SdkProviders
from orbit.sdk.contracts import ConfigChange, Event
from orbit.sdk.errors import SdkError
from orbit.sdk.ui import NavigationView

__all__ = ["HostAgentBridge"]

logger = logging.getLogger("orbit.core.runtime.ipc")


def _error(error: Exception) -> RpcError:
    """Translate a Core/SDK exception into a canonical IPC error (no traceback)."""
    if isinstance(error, RpcError):
        return error
    canonical = type(error).__name__
    if canonical not in {
        "OperationTimeout",
        "PluginUnloadedError",
        "PermissionDenied",
        "CapabilityNotFound",
        "CapabilityUnavailable",
        "QuotaExceeded",
        "SdkError",
        "PluginImportFailed",
        "PluginInitializationFailed",
        "IdentityMismatch",
    }:
        canonical = "InternalError"
    return RpcError(canonical, " ".join(str(error).split())[:300])


def _event_mapping(event: Event) -> dict[str, Any]:
    return {
        "type": event.type,
        "payload": dict(event.payload),
        "event_id": event.event_id,
        "timestamp": event.timestamp,
        "producer": event.producer,
    }


def _json_ready_result(result: Any) -> Any:
    """Guard the IPC boundary: a capability result must be JSON-ready
    (the invocation pipeline enforces it; this is defence in depth)."""
    import json

    try:
        json.dumps(result, ensure_ascii=False)
    except (TypeError, ValueError) as error:
        raise SdkError(f"The capability result must be JSON-ready: {error}") from error
    return result


class HostAgentBridge:
    """Answers one plugin's IPC requests using the Core SDK providers."""

    def __init__(
        self,
        connection: IpcConnection,
        *,
        plugin_id: str,
        providers: SdkProviders,
        event_bus: EventBus,
        registration_observer: Any,
    ) -> None:
        self._connection = connection
        self._plugin_id = plugin_id
        self._providers = providers
        self._event_bus = event_bus
        self._registration_observer = registration_observer
        self._transactions: dict[str, AbstractContextManager[None]] = {}
        self._unsubscribe_events: list[Any] = []
        self._unsubscribe_config: list[Any] = []

    def handle(self, message: RpcMessage) -> Any:
        """Dispatch one validated inbound request."""
        method = message.method
        params = dict(message.params)
        try:
            if method.startswith("registry/register"):
                return self._register(method, params)
            if method == "registry/unregister":
                return self._unregister(params)
            if method == "sdk/storage.tx_begin":
                return self._tx_begin()
            if method in {"sdk/storage.tx_commit", "sdk/storage.tx_rollback"}:
                return self._tx_end(method, params)
            if method == "sdk/events.subscribe":
                return self._subscribe_event(params)
            if method == "sdk/events.unsubscribe":
                return self._unsubscribe_event(params)
            handler = self._METHODS.get(method)
            if handler is None:
                raise RpcError("InvalidRequest", f"Unexpected plugin→Core IPC method {method!r}")
            return handler(self, params)
        except RpcError:
            raise
        except Exception as error:  # no raw traceback crosses the channel
            raise _error(error) from error

    # --- registry ---------------------------------------------------------

    def _register(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        registration_id = str(params["registration_id"])
        kind = str(params["kind"])
        descriptor = dict(params.get("descriptor", {}))
        if kind == "view" and self._providers.ui is not None:
            view = NavigationView(**descriptor)
            confirmed = self._providers.ui.register_view(self._plugin_id, view)
        else:
            confirmed = registration_id
        outcome = self._registration_observer(params)
        if isinstance(outcome, Mapping):
            return dict(outcome)
        _ = method
        return {"id": confirmed}

    def _unregister(self, params: Mapping[str, Any]) -> dict[str, Any]:
        registration_id = str(params["registration_id"])
        kind = str(params.get("kind", ""))
        if kind == "view" and self._providers.ui is not None:
            self._providers.ui.unregister_view(self._plugin_id, registration_id)
        observer_params = dict(params)
        observer_params["removed"] = True
        outcome = self._registration_observer(observer_params)
        if isinstance(outcome, Mapping):
            return dict(outcome)
        return {"removed": True}

    # --- storage transactions ---------------------------------------------

    def _tx_begin(self) -> dict[str, Any]:
        import uuid

        storage = self._require_storage()
        tx_id = f"tx-{uuid.uuid4().hex}"
        context = storage.transaction(self._plugin_id)
        context.__enter__()
        self._transactions[tx_id] = context
        return {"tx_id": tx_id}

    def _tx_end(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        tx_id = str(params["tx_id"])
        context = self._transactions.pop(tx_id, None)
        if context is None:
            raise RpcError("InvalidRequest", f"Unknown transaction {tx_id!r}")
        if method.endswith("commit"):
            context.__exit__(None, None, None)
        else:
            context.__exit__(Exception, Exception("rolled back"), None)
        return {"ok": True}

    def _require_storage(self) -> Any:
        storage = self._providers.storage
        if storage is None:
            raise SdkError("The storage service is not wired in this deployment")
        return storage

    # --- events -----------------------------------------------------------

    def _subscribe_event(self, params: Mapping[str, Any]) -> dict[str, Any]:
        subscription_id = str(params["subscription_id"])
        pattern = str(params["pattern"])

        def _dispatch(event: Event) -> None:
            try:
                self._connection.notify("sdk/events.deliver", {"event": _event_mapping(event)})
            except Exception:  # pragma: no cover - channel already gone
                logger.debug("Cannot deliver event to plugin %r", self._plugin_id, exc_info=True)

        events = self._providers.events
        if events is None:
            raise SdkError("The events service is not wired in this deployment")
        unsubscribe = events.subscribe(self._plugin_id, pattern, _dispatch, buffered=True)
        self._unsubscribe_events.append((subscription_id, unsubscribe))
        return {"ok": True}

    def _unsubscribe_event(self, params: Mapping[str, Any]) -> dict[str, Any]:
        subscription_id = str(params["subscription_id"])
        for index in range(len(self._unsubscribe_events) - 1, -1, -1):
            key, unsubscribe = self._unsubscribe_events[index]
            if key == subscription_id:
                unsubscribe()
                self._unsubscribe_events.pop(index)
                break
        return {"ok": True}

    # --- SDK service proxies ----------------------------------------------

    def _storage_get(self, params: Mapping[str, Any]) -> dict[str, Any]:
        storage = self._require_storage()
        document = storage.get(self._plugin_id, str(params["collection"]), str(params["key"]))
        return {"document": document}

    def _storage_set(self, params: Mapping[str, Any]) -> dict[str, Any]:
        storage = self._require_storage()
        storage.set(
            self._plugin_id,
            str(params["collection"]),
            str(params["key"]),
            dict(params["document"]),
        )
        return {"ok": True}

    def _storage_delete(self, params: Mapping[str, Any]) -> dict[str, Any]:
        storage = self._require_storage()
        deleted = storage.delete(self._plugin_id, str(params["collection"]), str(params["key"]))
        return {"deleted": deleted}

    def _storage_query(self, params: Mapping[str, Any]) -> dict[str, Any]:
        storage = self._require_storage()
        items, cursor = storage.query(
            self._plugin_id,
            str(params["collection"]),
            dict(params["filter"]) if params.get("filter") is not None else None,
            limit=int(params["limit"]),
            cursor=params.get("cursor"),
        )
        return {"items": [dict(item) for item in items], "next_cursor": cursor}

    def _storage_blob_put(self, params: Mapping[str, Any]) -> dict[str, Any]:
        storage = self._require_storage()
        ref = storage.blob_put(
            self._plugin_id,
            str(params["name"]),
            base64.b64decode(str(params["data_b64"])),
        )
        return {"ref": ref}

    def _storage_blob_get(self, params: Mapping[str, Any]) -> dict[str, Any]:
        storage = self._require_storage()
        data = storage.blob_get(self._plugin_id, str(params["ref"]))
        return {"data_b64": base64.b64encode(data).decode("ascii")}

    def _storage_blob_path(self, params: Mapping[str, Any]) -> dict[str, Any]:
        storage = self._require_storage()
        return {"path": str(storage.blob_path(self._plugin_id, str(params["ref"])))}

    def _storage_tmp_write(self, params: Mapping[str, Any]) -> dict[str, Any]:
        storage = self._require_storage()
        path = storage.tmp_write(
            self._plugin_id,
            str(params["name"]),
            base64.b64decode(str(params["data_b64"])),
        )
        return {"path": str(path)}

    def _storage_tmp_read(self, params: Mapping[str, Any]) -> dict[str, Any]:
        storage = self._require_storage()
        data = storage.tmp_read(self._plugin_id, str(params["name"]))
        return {"data_b64": base64.b64encode(data).decode("ascii")}

    def _storage_tmp_path(self, params: Mapping[str, Any]) -> dict[str, Any]:
        storage = self._require_storage()
        return {"path": str(storage.tmp_path(self._plugin_id, str(params["name"])))}

    def _storage_tmp_clear(self, params: Mapping[str, Any]) -> dict[str, Any]:
        _ = params
        self._require_storage().tmp_clear(self._plugin_id)
        return {"ok": True}

    def _storage_stop(self, params: Mapping[str, Any]) -> dict[str, Any]:
        _ = params
        self._require_storage().stop(self._plugin_id)
        return {"ok": True}

    def _config_values(self, params: Mapping[str, Any]) -> dict[str, Any]:
        _ = params
        config = self._providers.config
        if config is None:
            raise SdkError("The configuration service is not wired in this deployment")
        return {"values": dict(config.merged_values(self._plugin_id))}

    def _config_get(self, params: Mapping[str, Any]) -> dict[str, Any]:
        values = self._config_values(params)["values"]
        key = str(params["key"])
        return {"value": values.get(key, params.get("default"))}

    def _config_changed(self, params: Mapping[str, Any]) -> dict[str, Any]:
        _ = params  # outbound notification from the Core, never a request
        raise RpcError("InvalidRequest", "sdk/config.changed is Core→Host only")

    def _events_publish(self, params: Mapping[str, Any]) -> dict[str, Any]:
        events = self._providers.events
        if events is None:
            raise SdkError("The events service is not wired in this deployment")
        event = events.publish(self._plugin_id, str(params["event_type"]), dict(params["payload"]))
        return {"event": _event_mapping(event)}

    def _capabilities_invoke(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Proxy one capability invocation to the Core providers (prompt
        05-02, arch. 03 §4): the CORE-006 sequence — identification (the
        principal is this plugin's verified identity, never a message
        field), authorization, encadrement, audit — runs **Core-side**, so
        an IPC-proxied call can never short-circuit the check."""
        capabilities = self._providers.capabilities
        if capabilities is None:
            raise SdkError("The capabilities service is not wired in this deployment")
        result = capabilities.invoke_capability(
            plugin_id=self._plugin_id,
            ref=str(params["ref"]),
            payload=dict(params["payload"]),
        )
        return {"result": _json_ready_result(result)}

    def _capabilities_discover(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Proxy the capability discovery (prompt 05-03 task 2, CAP-001):
        the authorization state is computed Core-side, per call, from the
        verified identity of this plugin (PERM-004)."""
        capabilities = self._providers.capabilities
        if capabilities is None:
            raise SdkError("The capabilities service is not wired in this deployment")
        kind = params.get("kind")
        rows = capabilities.discover_capabilities(
            plugin_id=self._plugin_id, kind=str(kind) if kind is not None else None
        )
        return {"capabilities": rows}

    def _capabilities_request_access(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Proxy the non-blocking access request (prompt 05-03 task 1,
        CAP-003): the pending request is persisted Core-side."""
        capabilities = self._providers.capabilities
        if capabilities is None:
            raise SdkError("The capabilities service is not wired in this deployment")
        request = capabilities.request_access(
            plugin_id=self._plugin_id,
            capability=str(params["capability"]),
            reason=str(params["reason"]),
        )
        return {"request": request}

    def _capabilities_is_authorized(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Proxy the point-in-time consultation (prompt 05-03, CAP-005):
        evaluated Core-side at every call, never cached."""
        capabilities = self._providers.capabilities
        if capabilities is None:
            raise SdkError("The capabilities service is not wired in this deployment")
        return {
            "authorized": capabilities.is_authorized(
                plugin_id=self._plugin_id, capability=str(params["capability"])
            )
        }

    def _permissions_my_grants(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Proxy the grant consultation (prompt 05-03 task 5, arch. 07
        §3.9): the verified caller's grants, read Core-side (SDK-004)."""
        permissions = self._providers.permissions
        if permissions is None:
            raise SdkError("The permissions service is not wired in this deployment")
        return {"grants": permissions.my_grants(plugin_id=self._plugin_id)}

    def _permissions_is_authorized(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Proxy the point-in-time consultation through ``ctx.permissions``
        (CAP-005)."""
        permissions = self._providers.permissions
        if permissions is None:
            raise SdkError("The permissions service is not wired in this deployment")
        return {
            "authorized": permissions.is_authorized(
                plugin_id=self._plugin_id, capability=str(params["capability"])
            )
        }

    def _permissions_request(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Proxy the non-blocking access request through ``ctx.permissions``
        (arch. 07 §3.9 alias of ``request_access``, CAP-003)."""
        permissions = self._providers.permissions
        if permissions is None:
            raise SdkError("The permissions service is not wired in this deployment")
        request = permissions.request_access(
            plugin_id=self._plugin_id,
            capability=str(params["capability"]),
            reason=str(params["reason"]),
        )
        return {"request": request}

    def _resource_read_bytes(self, params: Mapping[str, Any]) -> dict[str, Any]:
        resources = self._require_resources()
        data = resources.read_bytes(self._plugin_id, str(params["relative"]))
        return {"data_b64": base64.b64encode(data).decode("ascii")}

    def _resource_read_text(self, params: Mapping[str, Any]) -> dict[str, Any]:
        resources = self._require_resources()
        return {
            "text": resources.read_text(
                self._plugin_id, str(params["relative"]), str(params["encoding"])
            )
        }

    def _resource_exists(self, params: Mapping[str, Any]) -> dict[str, Any]:
        resources = self._require_resources()
        return {"exists": resources.exists(self._plugin_id, str(params["relative"]))}

    def _resource_stamp(self, params: Mapping[str, Any]) -> dict[str, Any]:
        resources = self._require_resources()
        return {"stamp": resources.stamp(self._plugin_id, str(params["relative"]))}

    def _require_resources(self) -> Any:
        resources = self._providers.resources
        if resources is None:
            raise SdkError("The resource service is not wired in this deployment")
        return resources

    def _health(self, params: Mapping[str, Any]) -> dict[str, Any]:
        if params.get("incident"):
            logger.error(
                "Host Agent incident of plugin %r: %s (%s)",
                self._plugin_id,
                " ".join(str(params.get("message", "")).split())[:200],
                dict(params.get("details", {})),
            )
        return {"ok": True}

    def _log(self, params: Mapping[str, Any]) -> dict[str, Any]:
        logger.log(
            getattr(logging, str(params["level"]).upper(), logging.INFO),
            "plugin[%s] %s",
            self._plugin_id,
            str(params["message"]),
            extra=dict(params.get("fields", {})),
        )
        return {"ok": True}

    _METHODS: ClassVar[dict[str, Any]] = {
        "sdk/storage.get": _storage_get,
        "sdk/storage.set": _storage_set,
        "sdk/storage.delete": _storage_delete,
        "sdk/storage.query": _storage_query,
        "sdk/storage.blob_put": _storage_blob_put,
        "sdk/storage.blob_get": _storage_blob_get,
        "sdk/storage.blob_path": _storage_blob_path,
        "sdk/storage.tmp_write": _storage_tmp_write,
        "sdk/storage.tmp_read": _storage_tmp_read,
        "sdk/storage.tmp_path": _storage_tmp_path,
        "sdk/storage.tmp_clear": _storage_tmp_clear,
        "sdk/storage.stop": _storage_stop,
        "sdk/config.values": _config_values,
        "sdk/config.get": _config_get,
        "sdk/config.changed": _config_changed,
        "sdk/events.publish": _events_publish,
        "sdk/capabilities.invoke": _capabilities_invoke,
        "sdk/capabilities.discover": _capabilities_discover,
        "sdk/capabilities.requestAccess": _capabilities_request_access,
        "sdk/capabilities.isAuthorized": _capabilities_is_authorized,
        "sdk/permissions.myGrants": _permissions_my_grants,
        "sdk/permissions.isAuthorized": _permissions_is_authorized,
        "sdk/permissions.request": _permissions_request,
        "sdk/resource.read_bytes": _resource_read_bytes,
        "sdk/resource.read_text": _resource_read_text,
        "sdk/resource.exists": _resource_exists,
        "sdk/resource.stamp": _resource_stamp,
        "health/heartbeat": _health,
        "health/report": _health,
        "log/emit": _log,
    }

    def watch_config(self) -> None:
        """Relay Core-resolved hot changes to the plugin."""
        config = self._providers.config
        if config is None:
            return

        def _dispatch(change: ConfigChange) -> None:
            try:
                self._connection.notify(
                    "sdk/config.changed",
                    {"path": change.path, "old": change.old, "new": change.new},
                )
            except Exception:  # pragma: no cover - channel already gone
                logger.debug("Cannot relay config change to plugin %r", self._plugin_id)

        self._unsubscribe_config.append(config.subscribe_changes(self._plugin_id, _dispatch))

    def stop(self) -> None:
        """Release subscriptions and transaction contexts."""
        for _key, unsubscribe in reversed(self._unsubscribe_events):
            with suppress(Exception):  # pragma: no cover - best effort
                unsubscribe()
        self._unsubscribe_events.clear()
        for unsubscribe in reversed(self._unsubscribe_config):
            with suppress(Exception):  # pragma: no cover - best effort
                unsubscribe()
        self._unsubscribe_config.clear()
        for context in self._transactions.values():
            with suppress(Exception):  # pragma: no cover - best effort
                context.__exit__(Exception, Exception("Host Agent stopped"), None)
        self._transactions.clear()
