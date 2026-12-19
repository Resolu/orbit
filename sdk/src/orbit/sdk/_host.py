"""Host-side provider contracts of ``orbit.sdk`` — **private** module.

The SDK never imports the Core (ARCH-002): the *Core* constructs every
:class:`~orbit.sdk.PluginContext` and hands it a bundle of **providers**
implementing the protocols below on top of its internal components
(EventBus, ConfigurationManager, StorageManager, LoggingSystem). A plugin
only sees the public service proxies built over these protocols.

Rules applied here:

- a provider protocol is a **contract**, not an implementation: the SDK
  knows no Core type, only the plain data types of :mod:`orbit.sdk.contracts`
  and :mod:`orbit.sdk.storage`;
- a ``None`` provider means "not wired in this deployment": the
  corresponding service raises
  :class:`~orbit.sdk.errors.CapabilityUnavailable` instead of failing
  obscurely;
- the authorization checks (event namespace, path sandboxes) live in the
  provider — Core-side (arch. 03 §4, ARCH-004: verified at every
  invocation, never cached).
"""

from __future__ import annotations

import logging
from abc import abstractmethod
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from orbit.sdk.contracts import ConfigChange, Event, StateChange, Unsubscribe
from orbit.sdk.errors import CapabilityUnavailable

if TYPE_CHECKING:
    from orbit.sdk.mcp import McpServerSpec

__all__ = [
    "ApiProvider",
    "ConfigProvider",
    "EventProvider",
    "LifecycleProvider",
    "LoggerProvider",
    "McpProvider",
    "PermissionsProvider",
    "ResourceProvider",
    "SdkProviders",
    "SecretsProvider",
    "StorageProvider",
    "ToolsProvider",
    "UiProvider",
]


class LoggerProvider:
    """Host-side logger source (arch. 03 §6, arch. 07 §3.1)."""

    @abstractmethod
    def get_logger(self, plugin_id: str) -> logging.Logger:
        """Return the hierarchical logger of the plugin (``orbit.plugins.<id>``)."""
        raise NotImplementedError

    @abstractmethod
    def correlation_scope(self, plugin_id: str, invocation_id: str) -> AbstractContextManager[Any]:
        """Bind the Core-controlled correlation fields for the dynamic extent.

        The plugin cannot forge these fields: they are set by the proxy from
        the verified identity (arch. 03 §6).
        """
        raise NotImplementedError


class ConfigProvider:
    """Host-side configuration source (arch. 07 §3.2, arch. 15 §2)."""

    @abstractmethod
    def merged_values(self, plugin_id: str) -> Mapping[str, Any]:
        """Return the merged, schema-validated configuration of the plugin."""
        raise NotImplementedError

    @abstractmethod
    def subscribe_changes(
        self, plugin_id: str, callback: Callable[[ConfigChange], None]
    ) -> Unsubscribe:
        """Call ``callback`` on every validated hot change (CFG-002)."""
        raise NotImplementedError

    @abstractmethod
    def stop(self, plugin_id: str) -> None:
        """Release the watcher/subscriptions of the plugin (idempotent)."""
        raise NotImplementedError

    def save(
        self, plugin_id: str, patch: Mapping[str, Any], if_revision: str | None
    ) -> Mapping[str, Any]:
        """Validate and persist a configuration patch, ``{revision, config}``.

        Closed by default: a deployment without a writable configuration
        refuses explicitly (``CapabilityUnavailable``) instead of pretending
        the write happened (15-10).
        """
        raise CapabilityUnavailable(
            "The plugin configuration service is read-only in this deployment"
        )

    def revision(self, plugin_id: str) -> str:
        """Current configuration revision (SHA-256 hex); closed by default."""
        raise CapabilityUnavailable(
            "The plugin configuration service is read-only in this deployment"
        )


class StorageProvider:
    """Host-side document/KV store of a plugin (arch. 07 §3.3, arch. 15 §3)."""

    @abstractmethod
    def get(self, plugin_id: str, collection: str, key: str) -> dict[str, Any] | None:
        raise NotImplementedError

    @abstractmethod
    def set(self, plugin_id: str, collection: str, key: str, document: Mapping[str, Any]) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete(self, plugin_id: str, collection: str, key: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def query(
        self,
        plugin_id: str,
        collection: str,
        filter: Mapping[str, Any] | None,
        *,
        limit: int,
        cursor: str | None,
    ) -> tuple[tuple[dict[str, Any], ...], str | None]:
        """Return ``(items, next_cursor)`` for one page of the collection."""
        raise NotImplementedError

    @abstractmethod
    def transaction(self, plugin_id: str) -> AbstractContextManager[None]:
        """Atomic local transaction (STOR-002); nesting refused."""
        raise NotImplementedError

    @abstractmethod
    def blob_put(self, plugin_id: str, name: str, data: bytes | Path) -> str:
        """Store a blob, return its reference (STOR-003)."""
        raise NotImplementedError

    @abstractmethod
    def blob_get(self, plugin_id: str, ref: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def blob_path(self, plugin_id: str, ref: str) -> Path:
        """Read-only, sandboxed path of a stored blob (STOR-001)."""
        raise NotImplementedError

    @abstractmethod
    def tmp_write(self, plugin_id: str, name: str, data: bytes) -> Path:
        """Write a temporary file (``data/plugins/<id>/tmp/``)."""
        raise NotImplementedError

    @abstractmethod
    def tmp_read(self, plugin_id: str, name: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def tmp_path(self, plugin_id: str, name: str) -> Path:
        raise NotImplementedError

    @abstractmethod
    def tmp_clear(self, plugin_id: str) -> None:
        """Purge the tmp space (STOR-004)."""
        raise NotImplementedError

    @abstractmethod
    def stop(self, plugin_id: str) -> None:
        """Close the plugin store connection (idempotent; STOR-002)."""
        raise NotImplementedError


class EventProvider:
    """Host-side publication/subscription with Core-side authorization
    (arch. 07 §3.6, CORE-005, ARCH-004)."""

    @abstractmethod
    def publish(self, plugin_id: str, event_type: str, data: Mapping[str, Any]) -> Event:
        """Publish ``event_type`` in the plugin namespace; returns the stamped event."""
        raise NotImplementedError

    @abstractmethod
    def subscribe(
        self,
        plugin_id: str,
        pattern: str,
        dispatcher: Callable[[Event], Any],
        *,
        buffered: bool,
    ) -> Unsubscribe:
        """Subscribe; ``dispatcher`` receives Core-stamped :class:`Event` objects."""
        raise NotImplementedError


class ResourceProvider:
    """Host-side, sandboxed reader of the plugin ``assets/`` folder
    (arch. 07 §3, arch. 04 §4, STRUCT-003)."""

    @abstractmethod
    def read_bytes(self, plugin_id: str, relative: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def read_text(self, plugin_id: str, relative: str, encoding: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def exists(self, plugin_id: str, relative: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def stamp(self, plugin_id: str, relative: str) -> int | None:
        """Cheap change stamp (mtime ns) of an asset, ``None`` when absent."""
        raise NotImplementedError


class LifecycleProvider:
    """Host-side state-change source (arch. 07 §4, LC-004)."""

    @abstractmethod
    def subscribe_state(
        self, plugin_id: str, dispatcher: Callable[[StateChange], None]
    ) -> Unsubscribe:
        """Call ``dispatcher`` on every state change of the plugin."""
        raise NotImplementedError


class UiProvider:
    """Host-side navigation registration (prompt 03-02, CUI-1502)."""

    @abstractmethod
    def register_view(self, plugin_id: str, view: Any) -> str:
        """Register navigation metadata and return its confirmed id."""
        raise NotImplementedError

    @abstractmethod
    def unregister_view(self, plugin_id: str, view_id: str) -> None:
        """Withdraw one view during Core compensation/Stop."""
        raise NotImplementedError

    def register_action(
        self,
        plugin_id: str,
        name: str,
        handler: Callable[[Mapping[str, Any]], Any],
        *,
        source: str = "in-process",
    ) -> str:
        """Register one view-action handler for the verified plugin (15-06).

        The default keeps deployments without a view-action registry closed
        with a canonical SDK error. ``source`` is Core-side metadata only
        (``in-process`` or ``subprocess``); the handler never receives it.
        """
        _ = (plugin_id, name, handler, source)
        msg = "The view action surface is not wired in this deployment"
        raise CapabilityUnavailable(msg)

    def unregister_action(self, plugin_id: str, name: str) -> None:
        """Withdraw one view-action handler (LC-006). Default: closed."""
        _ = (plugin_id, name)
        msg = "The view action surface is not wired in this deployment"
        raise CapabilityUnavailable(msg)

    def publish_view(
        self, plugin_id: str, view_id: str, descriptor: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Publish one validated view descriptor for the verified plugin.

        Prompt 15-07: the Core allocates the revision atomically and returns
        ``{"view_id": "<plugin-id>.<view-id>", "revision": <int>}``. The
        default keeps deployments without a descriptor registry closed with a
        canonical SDK error.
        """
        _ = (plugin_id, view_id, descriptor)
        msg = "The view publication surface is not wired in this deployment"
        raise CapabilityUnavailable(msg)

    def notify(self, plugin_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Deliver one notification to the Core NotificationCenter.

        Prompt 09-01 (UI-EVOL-01, CUI-1301): the Core injects the verified
        ``source`` from ``plugin_id``; the emitter never supplies it. The
        default keeps deployments without a NotificationCenter closed with a
        canonical SDK error (the IPC host provider inherits it: the IPC
        notification channel is not part of ``orbit.ipc/1`` yet).
        """
        msg = "The notification surface is not wired in this deployment"
        raise CapabilityUnavailable(msg)

    def notify_request(self, plugin_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Create one interactive action request (prompt 09-02, UI-EVOL-02).

        The Core validates the target, persists the request with the verified
        source and returns its ``request_id``. The plugin is answered later
        through ``event.<plugin_id>.notification.request.resolved``.
        """
        msg = "The action-request surface is not wired in this deployment"
        raise CapabilityUnavailable(msg)

    def cancel_request(self, plugin_id: str, request_id: str) -> dict[str, Any]:
        """Cancel a pending request of the verified emitter (CUI-1310)."""
        msg = "The action-request surface is not wired in this deployment"
        raise CapabilityUnavailable(msg)


class CapabilitiesProvider:
    """Host-side capability surface (prompt 05-01 exposure, prompt 05-02
    invocation; arch. 11 §2/§5).

    The Core-side provider stamps the **verified** plugin identity onto the
    reference (PERM-004) — the plugin never transmits it — and registers
    the capability in the CapabilityRegistry together with its handler. The
    invocations run the CORE-006 sequence (identification → authorization →
    encadrement → audit) Core-side, identically for in-process and
    subprocess activations (arch. 03 §4).
    """

    @abstractmethod
    def expose_capability(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        handler: Callable[[Mapping[str, Any]], Any],
    ) -> str:
        """Register the capability of the verified provider and return its
        canonical reference (``<kind>:<plugin-id>:<name>@<major>``)."""
        raise NotImplementedError

    @abstractmethod
    def withdraw_capability(self, plugin_id: str, ref: str) -> None:
        """Withdraw one capability (LC-006: before ``on_stop`` — and on any
        activation compensation, arch. 06 §6). Idempotent."""
        raise NotImplementedError

    @abstractmethod
    def invoke_capability(self, *, plugin_id: str, ref: str, payload: Mapping[str, Any]) -> Any:
        """Invoke one capability for the **verified** consumer (prompt
        05-02): the full CORE-006 sequence runs Core-side and the canonical
        SDK errors cross back (``PermissionDenied``, ``CapabilityNotFound``,
        ``CapabilityUnavailable``, ``QuotaExceeded``, ``OperationTimeout``)."""
        raise NotImplementedError

    @abstractmethod
    def discover_capabilities(
        self, *, plugin_id: str, kind: str | None = None
    ) -> list[dict[str, Any]]:
        """List the active capabilities with the caller's authorization
        state (prompt 05-03 task 2, arch. 11 §3, CAP-001/002): JSON-ready
        rows consumed by ``ctx.capabilities.discover``."""
        raise NotImplementedError

    @abstractmethod
    def request_access(self, *, plugin_id: str, capability: str, reason: str) -> dict[str, Any]:
        """Persist one access request — **non-blocking** (prompt 05-03
        task 1, CAP-003): returns the JSON-ready ``pending`` request row
        immediately; the human decision comes later (CAP-004/PERM-002)."""
        raise NotImplementedError

    @abstractmethod
    def is_authorized(self, *, plugin_id: str, capability: str) -> bool:
        """Point-in-time consultation (prompt 05-03, CAP-005: no cache, no
        token; creates and modifies nothing)."""
        raise NotImplementedError


class ApiProvider:
    """Host-side API route registration surface (prompt 07-01, arch. 07
    §3.4, arch. 10 §3).

    The Core-side provider stamps the **verified** plugin identity onto
    the surface reference (PERM-004), exposes the ``kind: api``
    capability in the CapabilityRegistry on the first route of
    ``(name, major)`` and keeps the route dispatch table Core-side
    (API-RT-001): the framework never learns individual plugin routes,
    it only matches the one generic pattern. Every invocation runs the
    CORE-006 sequence (identification → authorization → encadrement →
    audit), identically for in-process and subprocess activations.
    """

    @abstractmethod
    def register_route(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        name: str,
        version: str,
        method: str,
        path: str,
        handler: Any,
        summary: str,
        request_schema: Mapping[str, Any] | None,
        response_schema: Mapping[str, Any] | None,
    ) -> str:
        """Register one route of the verified provider and return the
        canonical surface reference (``api:<plugin-id>:<name>@<major>``).

        The surface is exposed on the first route of ``(name, major)``;
        further routes only extend its dispatch table. A route already
        taken (method + path, API-REG-002) is rejected.
        """
        raise NotImplementedError

    @abstractmethod
    def withdraw_api(self, plugin_id: str, name: str) -> None:
        """Withdraw every surface major of one api name (LC-006: before
        ``on_stop``, and on any activation compensation). Idempotent."""
        raise NotImplementedError


class PermissionsProvider:
    """Host-side consultation view of the caller's own authorization
    (prompt 05-03 task 5, arch. 07 §3.9, SDK-004: consultation, **never**
    mutation — no method creates, modifies or revokes a grant)."""

    @abstractmethod
    def my_grants(self, *, plugin_id: str) -> list[dict[str, Any]]:
        """The grants of the verified caller (JSON-ready rows for
        ``ctx.permissions.my_grants``)."""
        raise NotImplementedError

    @abstractmethod
    def is_authorized(self, *, plugin_id: str, capability: str) -> bool:
        """Point-in-time consultation (CAP-005: no cache, no token)."""
        raise NotImplementedError

    @abstractmethod
    def request_access(self, *, plugin_id: str, capability: str, reason: str) -> dict[str, Any]:
        """The non-blocking access request (CAP-003) — the alias target of
        ``ctx.permissions.request`` (arch. 07 §3.9)."""
        raise NotImplementedError


class ToolsProvider:
    """Host-side tool surface (prompt 06-01, arch. 07 §3.5, arch. 14).

    The Core-side provider stamps the **verified** plugin identity onto the
    tool reference (PERM-004), registers the tool in the ToolRegistry (a
    ``kind: tool`` capability) together with its handler and applies the
    CORE-006 sequence at every invocation, identically for in-process and
    subprocess activations (arch. 03 §4).
    """

    @abstractmethod
    def register_tool(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        handler: Callable[[Mapping[str, Any]], Any],
    ) -> str:
        """Register one tool of the verified provider and return its
        canonical reference (``tool:<plugin-id>:<name>@<major>``)."""
        raise NotImplementedError

    @abstractmethod
    def withdraw_tool(self, plugin_id: str, ref: str) -> None:
        """Withdraw one tool (LC-006: before ``on_stop`` and on activation
        compensation). Idempotent."""
        raise NotImplementedError

    @abstractmethod
    def discover_tools(self, *, plugin_id: str, pattern: str = "*") -> list[dict[str, Any]]:
        """List the active tools with the caller's authorization state
        (JSON-ready rows consumed by ``ctx.tools.discover``)."""
        raise NotImplementedError

    @abstractmethod
    def invoke_tool(
        self,
        *,
        plugin_id: str,
        ref: str,
        args: Mapping[str, Any],
        timeout: float | None = None,
    ) -> Any:
        """Invoke one tool for the verified consumer: the full CORE-006
        sequence runs Core-side and the canonical SDK errors cross back."""
        raise NotImplementedError

    @abstractmethod
    def is_tool_authorized(self, *, plugin_id: str, tool: str) -> bool:
        """Point-in-time consultation (CAP-005: no cache, no token; creates
        and modifies nothing)."""
        raise NotImplementedError


class McpProvider:
    """Host-side MCP exposure surface (prompt 08-01, arch. 07 §3.7, arch. 13).

    The Core-side provider stamps the **verified** plugin identity onto the
    capability reference (PERM-004), registers the MCP entry as a ``kind:
    mcp`` capability together with its handler and keeps the aggregated
    ``orbit-mcp`` surface Core-side (MCP-002: a plugin never hosts its own
    MCP server).
    """

    @abstractmethod
    def register_tool(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        handler: Callable[[Mapping[str, Any]], Any],
    ) -> str:
        """Register one MCP tool and return its canonical reference."""
        raise NotImplementedError

    @abstractmethod
    def register_resource(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        reader: Callable[[], Any],
    ) -> str:
        """Register one MCP resource and return its canonical reference."""
        raise NotImplementedError

    @abstractmethod
    def register_prompt(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        renderer: Callable[[Mapping[str, str]], Any],
    ) -> str:
        """Register one MCP prompt and return its canonical reference."""
        raise NotImplementedError

    @abstractmethod
    def withdraw_mcp(self, plugin_id: str, ref: str) -> None:
        """Withdraw one MCP entry (LC-006 before ``on_stop``). Idempotent."""
        raise NotImplementedError

    # ---- consumption (prompt 08-02, arch. 13 §4) -------------------------

    @abstractmethod
    def connect_external(self, *, plugin_id: str, spec: McpServerSpec) -> str:
        """Authorize, spawn and connect one external MCP server.

        The authorization ``mcp:consume:*`` is evaluated **before** any
        spawn (MCP-CONS-001, PERM-001) and the process belongs to the
        caller's session only (MCP-CONS-002). Returns the opaque session id.
        """
        raise NotImplementedError

    @abstractmethod
    def list_external_tools(self, *, plugin_id: str, session_id: str) -> list[dict[str, Any]]:
        """Return the tools declared by the external server (data, never code)."""
        raise NotImplementedError

    @abstractmethod
    def call_external_tool(
        self,
        *,
        plugin_id: str,
        session_id: str,
        tool: str,
        arguments: Mapping[str, Any],
    ) -> Any:
        """Invoke one external tool, bounded by the session timeout."""
        raise NotImplementedError

    @abstractmethod
    def external_session_state(self, *, plugin_id: str, session_id: str) -> str:
        """The connection state of one external session (``connected``...)."""
        raise NotImplementedError

    @abstractmethod
    def close_external_session(self, *, plugin_id: str, session_id: str) -> None:
        """Close one external session and terminate its process tree."""
        raise NotImplementedError

    @abstractmethod
    def stop_external_sessions(self, plugin_id: str) -> None:
        """Terminate every external session of ``plugin_id`` (Stop, idempotent)."""
        raise NotImplementedError


class SecretsProvider:
    """Host-side encrypted secret store (prompt 08-02, arch. 07 §3.2,
    arch. 15 §5/§6, OQ-07/DEC-V25).

    Secrets never transit through the manifest or the configuration
    (CFG-003): they are set, read and deleted through this provider, are
    encrypted at rest in the plugin's own data space and are never logged.
    """

    @abstractmethod
    def set(self, plugin_id: str, name: str, value: str) -> None:
        """Store (or replace) one encrypted secret."""
        raise NotImplementedError

    @abstractmethod
    def get(self, plugin_id: str, name: str) -> str | None:
        """Read one secret, ``None`` when absent."""
        raise NotImplementedError

    @abstractmethod
    def delete(self, plugin_id: str, name: str) -> bool:
        """Delete one secret, ``True`` when it existed."""
        raise NotImplementedError


@dataclass(frozen=True, slots=True)
class SdkProviders:
    """Bundle of host-side providers handed to a :class:`PluginContext`.

    A ``None`` field means the service is not wired in this deployment: the
    service proxy raises :class:`~orbit.sdk.errors.CapabilityUnavailable`.
    """

    logger: LoggerProvider | None = None
    config: ConfigProvider | None = None
    storage: StorageProvider | None = None
    events: EventProvider | None = None
    resources: ResourceProvider | None = None
    lifecycle: LifecycleProvider | None = None
    ui: UiProvider | None = None
    capabilities: CapabilitiesProvider | None = None
    permissions: PermissionsProvider | None = None
    tools: ToolsProvider | None = None
    api: ApiProvider | None = None
    mcp: McpProvider | None = None
    secrets: SecretsProvider | None = None
