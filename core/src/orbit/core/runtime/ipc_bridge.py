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
from orbit.sdk.errors import CapabilityUnavailable, OperationTimeout, SdkError
from orbit.sdk.mcp import McpServerSpec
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
        "CapabilityExposeError",
        "ValidationFailed",
        "RouteError",
        "PluginImportFailed",
        "PluginInitializationFailed",
        "IdentityMismatch",
    }:
        canonical = "InternalError"
    from orbit.core.logging.redaction import mask_text

    return RpcError(canonical, mask_text(" ".join(str(error).split()))[:300])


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
        ipc_timeout_ms: int = 30_000,
    ) -> None:
        self._connection = connection
        self._plugin_id = plugin_id
        self._providers = providers
        self._event_bus = event_bus
        self._registration_observer = registration_observer
        #: Bounded IPC round trip of the remote route invocations
        #: (RT-003) — the bound of the satellite ``invoke/call``.
        self._ipc_timeout_ms = ipc_timeout_ms
        #: Registration id → api surface name of the IPC-registered routes
        #: (the withdrawal is idempotent by name, LC-006).
        self._route_names: dict[str, str] = {}
        #: Registration id → action name of the IPC-registered view actions
        #: (the withdrawal is by name, 15-06).
        self._action_names: dict[str, str] = {}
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
        confirmed: str = registration_id
        if kind == "view" and self._providers.ui is not None:
            view = NavigationView(**descriptor)
            confirmed = self._providers.ui.register_view(self._plugin_id, view)
        elif kind == "route" and self._providers.api is not None:
            # Prompt 07-01 (API-IPC-001): the route joins the Core
            # dispatch table through the same ``register_route`` entry
            # point as an in-process registration; the handler is a
            # **remote stub** keyed by the registration id — the Core
            # invokes it back over ``invoke/call`` and the Host Agent
            # runs the plugin handler locally.
            confirmed = self._providers.api.register_route(
                plugin_id=self._plugin_id,
                plugin_version=str(descriptor.get("plugin_version", "")),
                name=str(descriptor["name"]),
                version=str(descriptor["version"]),
                method=str(descriptor["method"]),
                path=str(descriptor["path"]),
                handler=self._remote_route_stub(registration_id),
                summary=str(descriptor.get("summary", "")),
                request_schema=descriptor.get("request_schema"),
                response_schema=descriptor.get("response_schema"),
            )
            self._route_names[registration_id] = str(descriptor["name"])
        elif kind == "action" and self._providers.ui is not None:
            # Prompt 15-06: the handler stays in the plugin process. The Core
            # registry receives a **remote stub** keyed by the registration
            # id; the Host Agent runs the real handler on ``invoke/call``.
            action_name = str(descriptor["name"])
            confirmed = self._providers.ui.register_action(
                self._plugin_id,
                action_name,
                self._remote_action_stub(registration_id),
                source="subprocess",
            )
            self._action_names[registration_id] = action_name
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
        elif kind == "route" and self._providers.api is not None:
            # Idempotent by name: the surface-level withdrawal removes
            # every major and route of the api name (LC-006) — the
            # route-level unregister messages that follow are no-ops.
            self._providers.api.withdraw_api(
                self._plugin_id, self._route_names.pop(registration_id, registration_id)
            )
        elif kind == "action" and self._providers.ui is not None:
            action_name = self._action_names.pop(registration_id, registration_id)
            self._providers.ui.unregister_action(self._plugin_id, action_name)
        observer_params = dict(params)
        observer_params["removed"] = True
        outcome = self._registration_observer(observer_params)
        if isinstance(outcome, Mapping):
            return dict(outcome)
        return {"removed": True}

    def _remote_route_stub(self, route_id: str) -> Any:
        """Build the Core-side handler of one subprocess route (API-IPC-001).

        The stub speaks the request-envelope wire form (the gateway's
        invoker detects the marker) and translates the channel failures
        into the canonical SDK errors: a dead or silent satellite is an
        **unreachable provider** — ``CapabilityUnavailable`` → HTTP 503
        (arch. 10 §11), an IPC timeout is the canonical
        ``OperationTimeout``.
        """
        from orbit.core.api_gateway.gateway import REMOTE_STUB_MARKER

        def _stub(envelope: Mapping[str, Any]) -> dict[str, Any]:
            timeout_ms = self._ipc_timeout_ms
            try:
                result = self._connection.request(
                    "invoke/call",
                    {
                        "capability": route_id,
                        "arguments": dict(envelope),
                        "timeout_ms": timeout_ms,
                    },
                    timeout_ms=timeout_ms + 1000,
                )
            except RpcError as error:
                if error.canonical == "OperationTimeout":
                    raise OperationTimeout(str(error)) from error
                raise CapabilityUnavailable(
                    f"The Host Agent of plugin {self._plugin_id!r} is unreachable: {error.message}"
                ) from error
            except Exception as error:  # transport closed mid-flight
                raise CapabilityUnavailable(
                    f"The Host Agent of plugin {self._plugin_id!r} is unreachable "
                    f"(the IPC channel is closed)"
                ) from error
            result_mapping = dict(result)
            if not {"status", "headers", "body"} <= set(result_mapping):
                raise CapabilityUnavailable(
                    f"The Host Agent of plugin {self._plugin_id!r} returned a "
                    "malformed route response"
                )
            return result_mapping

        setattr(_stub, REMOTE_STUB_MARKER, True)
        return _stub

    def _remote_action_stub(self, registration_id: str) -> Any:
        """Build the Core-side handler of one subprocess view action (15-06).

        The handler runs in the plugin process: this stub forwards the bounded
        args (and the Core-side invocation id, for correlation only) over
        ``invoke/call``. Channel failures become canonical SDK errors; the
        route masks them, it never returns a raw plugin exception.
        """
        from orbit.core.ui.view_actions import current_invocation_id

        def _stub(args: Mapping[str, Any]) -> Any:
            timeout_ms = self._ipc_timeout_ms
            try:
                result = self._connection.request(
                    "invoke/call",
                    {
                        "capability": registration_id,
                        "arguments": {
                            "args": dict(args),
                            "invocation_id": current_invocation_id(),
                        },
                        "timeout_ms": timeout_ms,
                    },
                    timeout_ms=timeout_ms + 1000,
                )
            except RpcError as error:
                if error.canonical == "OperationTimeout":
                    raise OperationTimeout(str(error)) from error
                raise CapabilityUnavailable(
                    f"The Host Agent of plugin {self._plugin_id!r} is unreachable: {error.message}"
                ) from error
            except Exception as error:  # transport closed mid-flight
                raise CapabilityUnavailable(
                    f"The Host Agent of plugin {self._plugin_id!r} is unreachable "
                    f"(the IPC channel is closed)"
                ) from error
            return dict(result).get("result")

        return _stub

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

    def _config_save(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Proxy ``ctx.config.save`` (15-10): same Core validation, grant and
        atomic write as in-process; the plugin identity is the verified one."""
        config = self._providers.config
        if config is None:
            raise SdkError("The configuration service is not wired in this deployment")
        raw_revision = params.get("if_revision")
        result = config.save(
            self._plugin_id,
            dict(params["patch"]),
            None if raw_revision is None else str(raw_revision),
        )
        return {
            "revision": str(result["revision"]),
            "config": dict(result["config"]),
        }

    def _config_revision(self, params: Mapping[str, Any]) -> dict[str, Any]:
        _ = params
        config = self._providers.config
        if config is None:
            raise SdkError("The configuration service is not wired in this deployment")
        return {"revision": config.revision(self._plugin_id)}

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

    def _mcp_connect_external(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Proxy ``ctx.mcp.connect_external`` (prompt 08-02): the Core spawns
        and authorizes; the plugin never touches the process (ARCH-002)."""
        mcp = self._providers.mcp
        if mcp is None:
            raise CapabilityUnavailable("The MCP service is not wired in this deployment")
        session_id = mcp.connect_external(
            plugin_id=self._plugin_id,
            spec=McpServerSpec.from_mapping(dict(params["spec"])),
        )
        return {"session_id": session_id}

    def _mcp_list_tools(self, params: Mapping[str, Any]) -> dict[str, Any]:
        mcp = self._providers.mcp
        if mcp is None:
            raise CapabilityUnavailable("The MCP service is not wired in this deployment")
        return {
            "tools": mcp.list_external_tools(
                plugin_id=self._plugin_id, session_id=str(params["session_id"])
            )
        }

    def _mcp_call_tool(self, params: Mapping[str, Any]) -> dict[str, Any]:
        mcp = self._providers.mcp
        if mcp is None:
            raise CapabilityUnavailable("The MCP service is not wired in this deployment")
        result = mcp.call_external_tool(
            plugin_id=self._plugin_id,
            session_id=str(params["session_id"]),
            tool=str(params["tool"]),
            arguments=dict(params.get("arguments", {})),
        )
        return {"result": _json_ready_result(result)}

    def _mcp_session_state(self, params: Mapping[str, Any]) -> dict[str, Any]:
        mcp = self._providers.mcp
        if mcp is None:
            raise CapabilityUnavailable("The MCP service is not wired in this deployment")
        return {
            "state": mcp.external_session_state(
                plugin_id=self._plugin_id, session_id=str(params["session_id"])
            )
        }

    def _mcp_close_session(self, params: Mapping[str, Any]) -> dict[str, Any]:
        mcp = self._providers.mcp
        if mcp is None:
            raise CapabilityUnavailable("The MCP service is not wired in this deployment")
        mcp.close_external_session(plugin_id=self._plugin_id, session_id=str(params["session_id"]))
        return {"ok": True}

    def _mcp_stop_sessions(self, params: Mapping[str, Any]) -> dict[str, Any]:
        _ = params
        mcp = self._providers.mcp
        if mcp is not None:
            mcp.stop_external_sessions(self._plugin_id)
        return {"ok": True}

    def _secrets_set(self, params: Mapping[str, Any]) -> dict[str, Any]:
        secrets = self._providers.secrets
        if secrets is None:
            raise CapabilityUnavailable("The secrets service is not wired in this deployment")
        secrets.set(self._plugin_id, str(params["name"]), str(params["value"]))
        return {"ok": True}

    def _secrets_get(self, params: Mapping[str, Any]) -> dict[str, Any]:
        secrets = self._providers.secrets
        if secrets is None:
            raise CapabilityUnavailable("The secrets service is not wired in this deployment")
        return {"value": secrets.get(self._plugin_id, str(params["name"]))}

    def _secrets_delete(self, params: Mapping[str, Any]) -> dict[str, Any]:
        secrets = self._providers.secrets
        if secrets is None:
            raise CapabilityUnavailable("The secrets service is not wired in this deployment")
        return {"deleted": secrets.delete(self._plugin_id, str(params["name"]))}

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

    def _ui_publish_view(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Proxy ``ctx.ui.publish_view`` (prompt 15-07).

        The Core allocates the revision and validates the descriptor exactly
        like an in-process publication: the satellite gains no private path.
        """
        ui = self._providers.ui
        if ui is None:
            raise CapabilityUnavailable("The UI service is not wired in this deployment")
        answer = ui.publish_view(
            self._plugin_id,
            str(params["view_id"]),
            dict(params["descriptor"]),
        )
        return {"view_id": str(answer["view_id"]), "revision": int(answer["revision"])}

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
        "sdk/config.save": _config_save,
        "sdk/config.revision": _config_revision,
        "sdk/config.changed": _config_changed,
        "sdk/events.publish": _events_publish,
        "sdk/capabilities.invoke": _capabilities_invoke,
        "sdk/capabilities.discover": _capabilities_discover,
        "sdk/capabilities.requestAccess": _capabilities_request_access,
        "sdk/capabilities.isAuthorized": _capabilities_is_authorized,
        "sdk/permissions.myGrants": _permissions_my_grants,
        "sdk/permissions.isAuthorized": _permissions_is_authorized,
        "sdk/permissions.request": _permissions_request,
        "sdk/mcp.connectExternal": _mcp_connect_external,
        "sdk/mcp.listTools": _mcp_list_tools,
        "sdk/mcp.callTool": _mcp_call_tool,
        "sdk/mcp.sessionState": _mcp_session_state,
        "sdk/mcp.closeSession": _mcp_close_session,
        "sdk/mcp.stopSessions": _mcp_stop_sessions,
        "sdk/secrets.set": _secrets_set,
        "sdk/secrets.get": _secrets_get,
        "sdk/secrets.delete": _secrets_delete,
        "sdk/resource.read_bytes": _resource_read_bytes,
        "sdk/resource.read_text": _resource_read_text,
        "sdk/resource.exists": _resource_exists,
        "sdk/resource.stamp": _resource_stamp,
        "sdk/ui.publishView": _ui_publish_view,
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
        self._route_names.clear()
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
        # Prompt 08-02 (MCP-CONS-002): a dead agent never leaves an external
        # server process behind, even if the plugin skipped its own cleanup.
        if self._providers.mcp is not None:
            with suppress(Exception):  # pragma: no cover - best effort
                self._providers.mcp.stop_external_sessions(self._plugin_id)
