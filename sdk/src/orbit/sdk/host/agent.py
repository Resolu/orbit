"""Host Agent — the SDK-owned process that hosts one subprocess plugin.

Prompt 03-04, RT-004: this component is provided by ``orbit.sdk`` and is
never written by a plugin. It loads the plugin through its declared factory,
builds the same :class:`~orbit.sdk.PluginContext` as the in-process runtime,
runs the lifecycle hooks and exposes capabilities over ``orbit.ipc/1``.

Limits (arch. 09 §4.2, ARCH-007): this is **not a sandbox**. The process has
all the rights of the user account; it isolates errors and dependencies, not
memory or OS privileges. rlimits and dependency resolution belong to 03-05;
only the declared interpreter/venv coherence is checked at startup.
"""

from __future__ import annotations

import asyncio
import base64
import inspect
import json
from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from orbit.ipc.connection import IpcConnection, RpcMessage
from orbit.ipc.messages import RpcError
from orbit.ipc.schema import validate_result
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import OperationTimeout
from orbit.sdk.host.loader import PluginMetadata, load_plugin
from orbit.sdk.host.providers import IpcProviders
from orbit.sdk.version import SDK_VERSION

__all__ = ["HostAgent"]


class HostAgent:
    """One plugin, one IPC connection, one private asyncio loop."""

    def __init__(
        self,
        connection: IpcConnection,
        *,
        metadata: PluginMetadata,
        plugin_dir: Path,
        data_dir: Path,
        timeout_ms: int,
        instance_id: str,
    ) -> None:
        """Build the agent; no plugin code is imported before ``initialize``."""
        self._connection = connection
        self._metadata = metadata
        self._plugin_dir = plugin_dir
        self._data_dir = data_dir
        self._timeout_ms = timeout_ms
        self._instance_id = instance_id
        self._loop: asyncio.AbstractEventLoop | None = None
        self._plugin: Any = None
        self._context: PluginContext | None = None
        self._state: ContextState | None = None
        self._providers: IpcProviders | None = None
        self._registrations: dict[str, str] = {}
        self._undo: dict[str, Callable[[], None]] = {}
        self._handlers: dict[str, str] = {}
        self._heartbeat = 0

    # ------------------------------------------------------------ serving ---

    def serve(self) -> None:
        """Handle IPC requests until stdin closes or the channel fails."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        def _on_notification(message: RpcMessage) -> None:
            if self._providers is not None:
                self._providers.notification(message.method, message.params)

        try:
            self._connection.serve(self._handle, on_notification=_on_notification)
        finally:
            self._shutdown()
            self._loop.close()
            self._loop = None
            asyncio.set_event_loop(None)

    @staticmethod
    def _ignore_notification(message: RpcMessage) -> None:
        """Notifications received before Initialize have no provider yet."""
        _ = message

    @property
    def context(self) -> PluginContext | None:
        """The live context (test/diagnostic access; never sent over IPC)."""
        return self._context

    def _shutdown(self) -> None:
        """Best-effort teardown if the Core closes stdin without Stop."""
        if self._context is None or self._state is None:
            return
        if not self._state.invalidated:
            try:
                if self._loop is not None:
                    self._loop.run_until_complete(self._context._teardown())
                self._context._invalidate()
            except Exception:
                pass  # process teardown: the channel is already closing

    # ----------------------------------------------------------- dispatch ---

    def _handle(self, message: RpcMessage) -> Any:
        handlers: dict[str, Callable[[Mapping[str, Any]], Any]] = {
            "lifecycle/initialize": self._initialize,
            "lifecycle/start": self._start,
            "lifecycle/pause": self._pause,
            "lifecycle/resume": self._resume,
            "lifecycle/stop": self._stop,
            "lifecycle/destroy": self._destroy,
            "registry/unregister": self._unregister,
            "invoke/call": self._invoke,
            "health/heartbeat": self._heartbeat_request,
            "health/report": self._health_report,
            "log/emit": self._log_from_core,
        }
        handler = handlers.get(message.method)
        if handler is None:
            if message.method.startswith("registry/register"):
                return self._register(message.method, message.params)
            if message.method.startswith("sdk/"):
                return self._sdk_call(message.method, message.params)
            msg = f"Unsupported method {message.method!r} for the Host Agent"
            raise RpcError("InvalidRequest", msg)
        return handler(message.params)

    def _run(self, coroutine: Any, *, timeout_ms: int | None = None) -> Any:
        if self._loop is None:
            msg = "The Host Agent has no running asyncio loop"
            raise RpcError("InternalError", msg)
        bound = self._timeout_ms if timeout_ms is None else timeout_ms
        try:
            return self._loop.run_until_complete(asyncio.wait_for(coroutine, timeout=bound / 1000))
        except TimeoutError as error:
            raise OperationTimeout(f"Host Agent operation exceeded {bound} ms (RT-003)") from error
        except OperationTimeout as error:
            raise RpcError("OperationTimeout", str(error)) from error

    @staticmethod
    def _hook(plugin: Any, name: str) -> Callable[..., Any] | None:
        method = getattr(plugin, name, None)
        return method if callable(method) else None

    async def _call_hook(self, name: str, timeout_ms: int) -> None:
        plugin = self._plugin
        if plugin is None:
            msg = "The plugin is not loaded"
            raise RpcError("InternalError", msg)
        hook = self._hook(plugin, name)
        if hook is None:
            return  # hooks are optional (arch. 07 §4)
        result = hook(self._context)
        if inspect.isawaitable(result):
            await result

    # ------------------------------------------------------------ lifecycle ---

    def _initialize(self, params: Mapping[str, Any]) -> Any:
        if params["plugin_id"] != self._metadata.plugin_id:
            msg = (
                f"Identity mismatch: expected {self._metadata.plugin_id!r}, "
                f"got {params['plugin_id']!r} (DEC-P08)"
            )
            raise RpcError("IdentityMismatch", msg)
        state = ContextState(
            Identity(
                plugin_id=self._metadata.plugin_id,
                plugin_version=self._metadata.plugin_version,
                instance_id=str(params["instance_id"]),
                sdk_version=SDK_VERSION,
            )
        )
        # PluginContext builds its own ContextState; the agent must use that
        # exact instance so invalidate() at Destroy reaches every proxy.
        self._state = None
        self._providers = IpcProviders(
            self._connection,
            plugin_id=self._metadata.plugin_id,
            instance_id=str(params["instance_id"]),
            state=state,
            timeout_ms=self._timeout_ms,
        )
        self._plugin = load_plugin(self._plugin_dir, self._metadata)
        # The context must exist BEFORE on_initialize: the plugin registers
        # capabilities/routes/views through its proxies during this hook.
        self._context = PluginContext(
            plugin_id=self._metadata.plugin_id,
            plugin_version=self._metadata.plugin_version,
            instance_id=str(params["instance_id"]),
            providers=self._providers.as_sdk_providers(),
            operation_timeout=self._timeout_ms / 1000,
            registration_recorder=self._record_registration,
        )
        # PluginContext creates its own ContextState: rebind every IPC
        # provider to it, so Destroy invalidates the very same guard the
        # plugin's proxies hold (SDK-002).
        self._state = self._context._state
        self._providers.rebind_state(self._state)

        async def _initialize_hook() -> None:
            await self._call_hook("on_initialize", self._timeout_ms)

        try:
            self._run(
                _initialize_hook(),
                timeout_ms=int(params.get("timeout_ms", self._timeout_ms)),
            )
        except RpcError:
            raise
        except Exception as error:
            canonical = (
                "OperationTimeout"
                if isinstance(error, OperationTimeout)
                else "PluginInitializationFailed"
            )
            cause = " ".join(str(error).split())[:300]
            raise RpcError(
                canonical,
                f"on_initialize failed: {type(error).__name__}",
                {"cause": cause},
            ) from error
        self._context._end_initialize()
        return {
            "plugin_id": self._metadata.plugin_id,
            "instance_id": str(params["instance_id"]),
            "sdk_version": SDK_VERSION,
        }

    def _require_context(self) -> PluginContext:
        if self._context is None or self._state is None or self._state.invalidated:
            msg = (
                f"The plugin context of {self._metadata.plugin_id!r} is unloaded: "
                "no SDK operation is possible after Destroy (SDK-002)"
            )
            raise RpcError("PluginUnloadedError", msg)
        return self._context

    def _start(self, params: Mapping[str, Any]) -> Any:
        self._require_context()
        self._run(
            self._call_hook("on_start", int(params.get("timeout_ms", self._timeout_ms))),
            timeout_ms=int(params.get("timeout_ms", self._timeout_ms)),
        )
        return {"started": True}

    def _pause(self, params: Mapping[str, Any]) -> Any:
        self._require_context()
        self._run(
            self._call_hook("on_pause", int(params.get("timeout_ms", self._timeout_ms))),
            timeout_ms=int(params.get("timeout_ms", self._timeout_ms)),
        )
        return {"paused": True}

    def _resume(self, params: Mapping[str, Any]) -> Any:
        self._require_context()
        self._run(
            self._call_hook("on_resume", int(params.get("timeout_ms", self._timeout_ms))),
            timeout_ms=int(params.get("timeout_ms", self._timeout_ms)),
        )
        return {"resumed": True}

    def _stop(self, params: Mapping[str, Any]) -> Any:
        context = self._require_context()
        graceful = True
        # LC-006: withdraw capabilities BEFORE on_stop.
        for registration_id, kind in list(self._registrations.items()):
            try:
                undo = self._undo.get(registration_id)
                if undo is not None:
                    undo()  # UiAccess's reversible registration (LC-006)
                else:
                    self._connection.request(
                        "registry/unregister",
                        {"registration_id": registration_id, "kind": kind},
                        timeout_ms=self._timeout_ms,
                    )
            except Exception:  # best-effort capability withdrawal
                graceful = False
        self._registrations.clear()
        self._undo.clear()

        timeout_ms = int(params.get("timeout_ms", self._timeout_ms))
        try:
            self._run(self._call_hook("on_stop", timeout_ms), timeout_ms=timeout_ms)
        except RpcError as error:
            graceful = False
            if error.canonical == "OperationTimeout":
                self._report_incident("on_stop exceeded its grace period")
                raise
        except Exception as error:
            graceful = False
            cause = " ".join(str(error).split())[:300]
            self._report_incident(f"on_stop failed: {type(error).__name__}")
            raise RpcError(
                "InternalError", f"on_stop failed: {type(error).__name__}", {"cause": cause}
            ) from error
        self._run(context._teardown(), timeout_ms=timeout_ms)
        return {"graceful": graceful}

    def _destroy(self, params: Mapping[str, Any]) -> Any:
        _ = params
        context = self._context
        if context is not None and self._state is not None:
            context._invalidate()
        return {"destroyed": True}

    # ------------------------------------------------------------- registry ---

    def _record_registration(
        self, registration_id: str, kind_or_undo: str | Callable[[], None]
    ) -> None:
        """Record one reversible capability registration (LC-006).

        ``UiAccess`` supplies an undo callback; explicit route/tool/mcp
        registrations supply their family name. Both are withdrawn before
        ``on_stop`` runs.
        """
        if callable(kind_or_undo):
            # SDK registration key (``ui.view.…``/``ui.action.…``): the undo
            # callback is what really withdraws the registration.
            kind = "action" if registration_id.startswith("ui.action.") else "view"
            self._undo[registration_id] = kind_or_undo
        else:
            kind = kind_or_undo
        self._registrations[registration_id] = kind
        # A route/tool/mcp registration may name a plugin-side handler.
        if kind in ("route", "tool", "mcp"):
            self._handlers[registration_id] = registration_id.rsplit(".", 1)[-1]

    def _register(self, method: str, params: Mapping[str, Any]) -> Any:
        self._require_context()
        registration_id = str(params["registration_id"])
        kind = str(params["kind"])
        descriptor = dict(params.get("descriptor", {}))
        handler = params.get("handler")
        if handler is not None:
            self._handlers[registration_id] = str(handler)
        elif descriptor.get("name"):
            self._handlers[registration_id] = str(descriptor["name"])
        self._record_registration(registration_id, kind)
        return self._connection.request(
            method,
            {
                "registration_id": registration_id,
                "kind": kind,
                "descriptor": descriptor,
                **({"handler": str(handler)} if handler is not None else {}),
            },
            timeout_ms=self._timeout_ms,
        )

    def _unregister(self, params: Mapping[str, Any]) -> Any:
        registration_id = str(params["registration_id"])
        self._registrations.pop(registration_id, None)
        self._undo.pop(registration_id, None)
        self._handlers.pop(registration_id, None)
        return self._connection.request(
            "registry/unregister",
            dict(params),
            timeout_ms=self._timeout_ms,
        )

    # --------------------------------------------------------------- invoke ---

    def _invoke(self, params: Mapping[str, Any]) -> Any:
        self._require_context()
        capability = str(params["capability"])
        arguments = dict(params["arguments"])
        timeout_ms = int(params.get("timeout_ms", self._timeout_ms))
        providers = self._providers
        # Prompt 07-01 (API-IPC-001): a route registered through
        # ``ctx.api`` is invoked back by its registration id — the local
        # handler stays in this process. Anything else falls back to the
        # generic plugin ``invoke`` hook of prompt 03-04.
        route_invoker = providers.api.route_invoker(capability) if providers is not None else None
        action_invoker = providers.ui.action_invoker(capability) if providers is not None else None
        method = self._hook(self._plugin, "invoke") or self._hook(self._plugin, "handle_invoke")

        async def _call() -> Any:
            if route_invoker is not None:
                return await route_invoker(arguments)
            if action_invoker is not None:
                return await action_invoker(arguments)
            if method is not None:
                result = method(capability, arguments)
                if inspect.isawaitable(result):
                    return await result
                return result
            msg = f"No handler is registered for capability {capability!r}"
            raise RpcError("CapabilityNotFound", msg)

        try:
            result = self._run(_call(), timeout_ms=timeout_ms)
        except RpcError as error:
            if error.canonical == "OperationTimeout":
                self._report_incident(f"invoke {capability!r} exceeded {timeout_ms} ms")
            raise
        except Exception as error:
            if isinstance(error, OperationTimeout):
                self._report_incident(f"invoke {capability!r} exceeded {timeout_ms} ms")
                raise RpcError("OperationTimeout", str(error)) from error
            cause = " ".join(str(error).split())[:300]
            raise RpcError(
                "InternalError", f"invoke handler failed: {type(error).__name__}", {"cause": cause}
            ) from error
        return {"result": _json_ready(result, capability)}

    # ------------------------------------------------------------------ sdk ---

    def _sdk_call(self, method: str, params: Mapping[str, Any]) -> Any:
        self._require_context()
        providers = self._providers
        if providers is None:
            msg = "No IPC providers are wired in this Host Agent"
            raise RpcError("InternalError", msg)
        timeout_ms = int(params.get("timeout_ms", self._timeout_ms))
        if method in {"sdk/storage.tx_begin", "sdk/storage.tx_commit", "sdk/storage.tx_rollback"}:
            msg = f"Method {method!r} is initiated plugin-side, not by the Core"
            raise RpcError("CapabilityUnavailable", msg)
        mapping: dict[str, Callable[[], Any]] = {
            "sdk/storage.get": lambda: {
                "document": providers.storage.get(
                    self._metadata.plugin_id, str(params["collection"]), str(params["key"])
                )
            },
            "sdk/storage.set": lambda: self._set(providers, params),
            "sdk/storage.delete": lambda: {
                "deleted": providers.storage.delete(
                    self._metadata.plugin_id, str(params["collection"]), str(params["key"])
                )
            },
            "sdk/storage.query": lambda: self._query(providers, params),
            "sdk/config.values": lambda: {
                "values": providers.config.merged_values(self._metadata.plugin_id)
            },
            "sdk/config.get": lambda: {
                "value": providers.config.merged_values(self._metadata.plugin_id).get(
                    params["key"], params.get("default")
                )
            },
            "sdk/events.publish": lambda: {
                "event": _event_mapping(
                    providers.events.publish(
                        self._metadata.plugin_id,
                        str(params["event_type"]),
                        dict(params["payload"]),
                    )
                )
            },
            "sdk/resource.read_bytes": lambda: {
                "data_b64": base64.b64encode(
                    providers.resources.read_bytes(
                        self._metadata.plugin_id, str(params["relative"])
                    )
                ).decode("ascii")
            },
            "sdk/resource.read_text": lambda: {
                "text": providers.resources.read_text(
                    self._metadata.plugin_id,
                    str(params["relative"]),
                    str(params["encoding"]),
                )
            },
            "sdk/resource.exists": lambda: {
                "exists": providers.resources.exists(
                    self._metadata.plugin_id, str(params["relative"])
                )
            },
            "sdk/resource.stamp": lambda: {
                "stamp": providers.resources.stamp(
                    self._metadata.plugin_id, str(params["relative"])
                )
            },
        }
        operation = mapping.get(method)
        if operation is None:
            msg = f"Method {method!r} is only valid Core→Host and cannot be proxied here"
            raise RpcError("InvalidRequest", msg)
        try:
            result = self._run(asyncio.to_thread(operation), timeout_ms=timeout_ms)
        except RpcError:
            raise
        except OperationTimeout as error:
            self._report_incident(f"{method} exceeded {timeout_ms} ms")
            raise RpcError("OperationTimeout", str(error)) from error
        except Exception as error:
            from orbit.sdk.errors import SdkError

            if isinstance(error, SdkError):
                raise RpcError(type(error).__name__, str(error)) from error
            cause = " ".join(str(error).split())[:300]
            raise RpcError(
                "InternalError", f"{method} failed: {type(error).__name__}", {"cause": cause}
            ) from error
        validate_result(method, result)
        return result

    def _set(self, providers: IpcProviders, params: Mapping[str, Any]) -> Any:
        providers.storage.set(
            self._metadata.plugin_id,
            str(params["collection"]),
            str(params["key"]),
            dict(params["document"]),
        )
        return {"ok": True}

    def _query(self, providers: IpcProviders, params: Mapping[str, Any]) -> Any:
        items, cursor = providers.storage.query(
            self._metadata.plugin_id,
            str(params["collection"]),
            params.get("filter"),
            limit=int(params["limit"]),
            cursor=params.get("cursor"),
        )
        return {"items": list(items), "next_cursor": cursor}

    # --------------------------------------------------------------- health ---

    def _heartbeat_request(self, params: Mapping[str, Any]) -> Any:
        _ = params
        self._heartbeat += 1
        return {"ok": True}

    def _health_report(self, params: Mapping[str, Any]) -> Any:
        _ = params
        return {"ok": True}

    @staticmethod
    def _log_from_core(params: Mapping[str, Any]) -> Any:
        _ = params
        return {"ok": True}

    def _report_incident(self, message: str) -> None:
        """Signal a timeout/incident to the Core (arch. 16 §3, RT-003)."""
        # The channel may already be closing: the error response stands.
        with suppress(RpcError):
            self._connection.notify(
                "health/report",
                {
                    "status": "unhealthy",
                    "incident": True,
                    "message": message,
                    "details": {"plugin_id": self._metadata.plugin_id},
                },
            )


def _event_mapping(event: Any) -> dict[str, Any]:
    """Convert an SDK ``Event`` into its JSON-ready wire representation."""
    return {
        "type": event.type,
        "payload": dict(event.payload),
        "event_id": event.event_id,
        "timestamp": event.timestamp,
        "producer": event.producer,
    }


def _json_ready(value: Any, capability: str) -> Any:
    """Validate that an invocation result is JSON-serialisable."""
    try:
        json.dumps(value)
    except (TypeError, ValueError) as error:
        msg = f"Result of capability {capability!r} is not JSON-serialisable"
        raise RpcError("InternalError", msg) from error
    return value
