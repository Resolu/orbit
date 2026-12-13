"""McpGateway — the Core MCP exposure adapter (prompt 08-01, arch. 13 §1-§3).

The gateway aggregates the MCP tools, resources and prompts declared by the
active plugins behind the single MCP identity ``orbit-mcp`` (MCP-002) and
maps them onto the Orbit capability model: every entry is a ``kind: mcp``
capability of its verified provider (PERM-004), authorized by the same
:class:`~orbit.core.permissions.manager.PermissionManager` as every other
surface (MCP-001: no second authorization model).

Responsibilities (arch. 13 §2):

- **registration** — ``ctx.mcp.register_*`` inscriptions during Initialize,
  reconciled against the manifest (MANIFEST-001);
- **discovery** — ``tools/list`` / ``resources/list`` / ``prompts/list``
  aggregated over the serving plugins and **filtered by the client's
  grants** (default refusal, MCP-AUTH-001/PERM-001); two clients with
  different grants see different lists, and nothing is cached (CAP-005);
- **routing** — one name resolves to the entry, hence to its provider, and
  the invocation runs the CORE-006 pipeline (never a direct plugin call,
  CORE-006) with a timeout;
- **authentication** — the stdio client is a loopback principal
  ``mcp-client:<name>`` (arch. 13 §6); the HTTP token path is a documented
  post-v1 frontier;
- **errors** — the arch. 13 §7 mapping, never a leaked exception;
- **audit** — connections, discoveries and every invocation decision
  (allowed or refused) land in the append-only AuditLog (arch. 12 §7).

Liveness (arch. 11 §6): a stopped plugin's entries are withdrawn by LC-006
and kept as *retired* tombstones so a late call answers
``CAPABILITY_UNAVAILABLE`` (arch. 13 §7) instead of a misleading
``NOT_FOUND``; a paused plugin stays inventoried with a ``paused`` status and
answers the same. Everything is re-evaluated at every call (ARCH-004).
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Mapping
from typing import Any

from orbit.core.events.bus import EventBus, EventBusNotRunningError, InvalidEventPayloadError
from orbit.core.events.model import UnknownEventTypeError
from orbit.core.mcp.consumption import McpConsumptionManager
from orbit.core.mcp.errors import McpPrincipalError
from orbit.core.mcp.models import McpEntry, McpEntryKind
from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.errors import (
    CapabilityNotFoundError,
    CapabilityRefError,
    CapabilityRegistryError,
    CapabilityUnavailableError,
    DuplicateCapabilityError,
)
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.quotas import QuotaEnforcer
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.plugins.lifecycle.manager import LifecycleReconciliationGap
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.sdkhost.invocation import CapabilityInvocationPipeline, InvocationOptions
from orbit.core.services import Service, ServiceState
from orbit.sdk._host import McpProvider
from orbit.sdk.capabilities import CapabilityDefinition
from orbit.sdk.errors import (
    CapabilityExposeError,
    CapabilityNotFound,
    CapabilityUnavailable,
)
from orbit.sdk.mcp import (
    McpPromptDefinition,
    McpResourceDefinition,
    McpServerSpec,
    McpToolDefinition,
)

__all__ = ["SERVING_STATES", "McpGateway"]

logger = logging.getLogger("orbit.core.mcp")

#: Plugin states whose MCP surface is served. ``Degraded`` is an active
#: provider (arch. 06 §1.2): the health policy, not the gateway, decides.
SERVING_STATES = frozenset({PluginState.ACTIVE, PluginState.DEGRADED})

#: Accepted MCP client principals (arch. 12 §1): an external MCP client or a
#: plugin acting as one (arch. 13 §5).
_PRINCIPAL_RE = re.compile(r"^(mcp-client|plugin):[a-z0-9][a-z0-9-]*$")

_CLIENT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def _major_of(version: str) -> int:
    head = version.split(".")[0]
    if not head.isdigit() or int(head) < 1:
        msg = f"The MCP entry version must be a SemVer string, got {version!r}"
        raise CapabilityExposeError(msg)
    return int(head)


class McpGateway(Service, McpProvider):
    """The Core MCP exposure gateway and ``ctx.mcp`` provider.

    As a Core component it registers on the service registry (name
    ``mcp-gateway``) after the permission truth layer and the plugin
    registry; it opens **no port** (GLOB-001): the stdio transport is served
    by :mod:`orbit.core.mcp.server` when a client launches it.
    """

    def __init__(
        self,
        *,
        capability_registry: CapabilityRegistry,
        permission_manager: PermissionManager,
        audit_log: AuditLog,
        plugin_registry: PluginRegistry,
        authorization_registry: AuthorizationRegistry,
        event_bus: EventBus | None = None,
        quota_enforcer: QuotaEnforcer | None = None,
        invocation_options: InvocationOptions | None = None,
        consumption_manager: McpConsumptionManager | None = None,
    ) -> None:
        super().__init__(
            name="mcp-gateway",
            dependencies=(
                "capability-registry",
                "permission-manager",
                "audit-log",
                "authorization-registry",
                "plugin-registry",
            ),
        )
        self._capability_registry = capability_registry
        self._permission_manager = permission_manager
        self._audit_log = audit_log
        self._plugin_registry = plugin_registry
        self._authorization_registry = authorization_registry
        self._event_bus = event_bus
        self._producer = event_bus.create_producer("core.mcp") if event_bus else None
        self._quota_enforcer = quota_enforcer
        self._invocation_options = invocation_options
        # Prompt 08-02: the external-server consumption half. Without it the
        # consumption surface stays closed (CapabilityUnavailable), exactly
        # like an unwired service.
        self._consumption_manager = consumption_manager
        # Runtime tables, rebuilt at every activation (never persisted).
        self._entries: dict[tuple[McpEntryKind, str], McpEntry] = {}
        self._retired: dict[tuple[McpEntryKind, str], McpEntry] = {}
        self._by_uri: dict[str, McpEntry] = {}
        self._capabilities_provider: SdkCapabilitiesProvider | None = None
        self._host_loop: asyncio.AbstractEventLoop | None = None
        self._pipeline: CapabilityInvocationPipeline | None = None

    # ------------------------------------------------------------- service ---

    async def start(self) -> None:
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        self._entries.clear()
        self._retired.clear()
        self._by_uri.clear()
        self._set_state(ServiceState.STOPPED)

    # -------------------------------------------------------------- wiring ---

    def set_capabilities_provider(self, provider: SdkCapabilitiesProvider) -> None:
        """Bind the Core-side capability provider that owns the runtime
        handlers (the same wiring as the tool and API gateways)."""
        self._capabilities_provider = provider
        self._pipeline = None

    def set_host_loop(self, host_loop: asyncio.AbstractEventLoop) -> None:
        """Bind the Core asyncio loop used to run the handlers (DEC-P02)."""
        self._host_loop = host_loop
        self._pipeline = None

    # --------------------------------------------------------- authentication --

    def resolve_stdio_principal(self, client_name: str) -> str:
        """Resolve the principal of a local stdio client (arch. 13 §6).

        The stdio client is the process launched by the user (loopback
        trust): it is identified by its declared name and its authorization
        remains per object (default refusal). A blank or malformed name has
        no resolvable principal and is refused (MCP-AUTH-001).

        Args:
            client_name: The client name (``claude-desktop``...).

        Returns:
            The principal ``mcp-client:<name>``.

        Raises:
            McpPrincipalError: The name is blank or malformed.
        """
        name = (client_name or "").strip().lower()
        if not name or not _CLIENT_NAME_RE.fullmatch(name):
            msg = (
                "The MCP client has no resolvable principal: a stdio client must "
                "declare a non-blank lowercase name (MCP-AUTH-001)"
            )
            raise McpPrincipalError(msg)
        return f"mcp-client:{name}"

    def resolve_http_principal(self, token: str) -> str:
        """Resolve the principal of a remote HTTP/SSE client.

        The Streamable HTTP transport and its revocable per-client tokens are
        **post-v1** (arch. 13 §3.1/§6, OQ-05/DEC-V23 local token + named API
        keys): this boundary refuses every remote client until that transport
        is implemented in its own prompt. It never falls back to the stdio
        loopback trust (the two transports must not share an auth path).

        Raises:
            McpPrincipalError: Always, in v1.
        """
        raise McpPrincipalError(
            "The Streamable HTTP transport of orbit-mcp is not implemented in v1 "
            "(arch. 13 §3.1); no remote MCP client can be authenticated yet"
        )

    def connect(self, principal: str, *, transport: str = "stdio") -> str:
        """Validate and audit one MCP connection (arch. 12 §7).

        Raises:
            McpPrincipalError: The principal is missing or malformed.
        """
        self._require_principal(principal)
        self._audit_log.append(
            principal=principal,
            object=f"mcp:{transport}",
            action=AuditAction.MCP_CONNECTION,
            result="connected",
            details={"transport": transport},
        )
        return principal

    # --------------------------------------------------------- registration ---

    def register_tool(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        handler: Callable[[Mapping[str, Any]], Any],
    ) -> str:
        """Register one MCP tool of the verified provider."""
        if not isinstance(definition, McpToolDefinition):
            msg = (
                "ctx.mcp.register_tool expects an orbit.sdk.mcp.McpToolDefinition, "
                f"got {type(definition).__name__}"
            )
            raise CapabilityExposeError(msg)
        return self._register(
            kind=McpEntryKind.TOOL,
            plugin_id=plugin_id,
            plugin_version=plugin_version,
            name=definition.name,
            version=definition.version,
            description=definition.description,
            input_schema=dict(definition.input_schema or {}),
            output_schema=dict(definition.output_schema or {}),
            handler=handler,
            uri="",
            mime_type="",
            arguments=(),
        )

    def register_resource(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        reader: Callable[[], Any],
    ) -> str:
        """Register one MCP resource of the verified provider."""
        if not isinstance(definition, McpResourceDefinition):
            msg = (
                "ctx.mcp.register_resource expects an "
                f"orbit.sdk.mcp.McpResourceDefinition, got {type(definition).__name__}"
            )
            raise CapabilityExposeError(msg)
        uri = definition.uri or f"orbit://plugins/{plugin_id}/{definition.name}"
        return self._register(
            kind=McpEntryKind.RESOURCE,
            plugin_id=plugin_id,
            plugin_version=plugin_version,
            name=definition.name,
            version=definition.version,
            description=definition.description,
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={},
            handler=lambda _payload: reader(),
            uri=uri,
            mime_type=definition.mime_type,
            arguments=(),
        )

    def register_prompt(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        renderer: Callable[[Mapping[str, str]], Any],
    ) -> str:
        """Register one MCP prompt of the verified provider."""
        if not isinstance(definition, McpPromptDefinition):
            msg = (
                "ctx.mcp.register_prompt expects an orbit.sdk.mcp.McpPromptDefinition, "
                f"got {type(definition).__name__}"
            )
            raise CapabilityExposeError(msg)
        arguments = tuple(
            {
                "name": argument.name,
                "description": argument.description,
                "required": argument.required,
            }
            for argument in definition.arguments
        )
        return self._register(
            kind=McpEntryKind.PROMPT,
            plugin_id=plugin_id,
            plugin_version=plugin_version,
            name=definition.name,
            version=definition.version,
            description=definition.description,
            input_schema={
                "type": "object",
                "properties": {
                    argument.name: {"type": "string", "description": argument.description}
                    for argument in definition.arguments
                },
                "required": [
                    argument.name for argument in definition.arguments if argument.required
                ],
                "additionalProperties": False,
            },
            output_schema={},
            handler=lambda payload: renderer(
                {str(key): str(value) for key, value in payload.items()}
            ),
            uri="",
            mime_type="",
            arguments=arguments,
        )

    def _register(
        self,
        *,
        kind: McpEntryKind,
        plugin_id: str,
        plugin_version: str,
        name: str,
        version: str,
        description: str,
        input_schema: dict[str, Any],
        output_schema: dict[str, Any],
        handler: Callable[[Mapping[str, Any]], Any],
        uri: str,
        mime_type: str,
        arguments: tuple[dict[str, Any], ...],
    ) -> str:
        provider = self._capabilities_provider
        if provider is None:
            raise CapabilityUnavailable("The MCP registration is not wired in this deployment")
        key = (kind, name)
        existing = self._entries.get(key)
        if existing is not None:
            msg = (
                f"The MCP {kind.value} name {name!r} is already registered by plugin "
                f"{existing.plugin_id!r}: MCP names are unique on the aggregated "
                "orbit-mcp server (MCP-002)"
            )
            raise CapabilityExposeError(msg)
        if uri:
            uri_owner = self._by_uri.get(uri)
            if uri_owner is not None:
                msg = (
                    f"The MCP resource URI {uri!r} is already registered by plugin "
                    f"{uri_owner.plugin_id!r}"
                )
                raise CapabilityExposeError(msg)
        major = _major_of(version)
        registration_name = f"{kind.value}.{name}"
        definition = CapabilityDefinition(
            kind="mcp",
            name=registration_name,
            version=version,
            description=description or f"MCP {kind.value} {name}",
            input_schema=input_schema,
            output_schema=output_schema,
        )
        try:
            ref = provider.expose_capability(
                plugin_id=plugin_id,
                plugin_version=plugin_version,
                definition=definition,
                handler=handler,
            )
        except DuplicateCapabilityError as error:
            msg = f"The MCP {kind.value} name {name!r} is already registered: {error}"
            raise CapabilityExposeError(msg) from error
        except CapabilityRegistryError as error:
            msg = f"The MCP {kind.value} {name!r} could not be registered: {error}"
            raise CapabilityExposeError(msg) from error
        entry = McpEntry(
            kind=kind,
            name=name,
            plugin_id=plugin_id,
            ref=ref,
            version=version,
            major=major,
            description=description,
            input_schema=input_schema,
            output_schema=output_schema,
            handler=handler,
            uri=uri,
            mime_type=mime_type,
            arguments=arguments,
        )
        self._entries[key] = entry
        self._retired.pop(key, None)
        if uri:
            self._by_uri[uri] = entry
        logger.info(
            "Registered MCP %s %r of plugin %r (%s)",
            kind.value,
            name,
            plugin_id,
            ref,
        )
        return ref

    # ------------------------------------------------------- consumption (08-02) --

    def _require_consumption(self) -> McpConsumptionManager:
        if self._consumption_manager is None:
            raise CapabilityUnavailable(
                "The external MCP consumption service is not wired in this deployment"
            )
        return self._consumption_manager

    def connect_external(self, *, plugin_id: str, spec: McpServerSpec) -> str:
        """Connect one plugin to an external MCP server (arch. 13 §4).

        The authorization is checked before any spawn (MCP-CONS-001) and the
        session belongs to this plugin only (MCP-CONS-002).
        """
        return self._require_consumption().connect(plugin_id, spec)

    def list_external_tools(self, *, plugin_id: str, session_id: str) -> list[dict[str, Any]]:
        """List the external tools (untrusted data, never code, SEC-006)."""
        return self._require_consumption().list_tools(plugin_id, session_id)

    def call_external_tool(
        self,
        *,
        plugin_id: str,
        session_id: str,
        tool: str,
        arguments: Mapping[str, Any],
    ) -> Any:
        """Invoke one external tool with the per-call authorization policy."""
        return self._require_consumption().call_tool(plugin_id, session_id, tool, arguments)

    def external_session_state(self, *, plugin_id: str, session_id: str) -> str:
        """The documented connection state of one external session."""
        return self._require_consumption().session_state(plugin_id, session_id)

    def close_external_session(self, *, plugin_id: str, session_id: str) -> None:
        """Close one external session (process tree terminated)."""
        self._require_consumption().close(plugin_id, session_id)

    def stop_external_sessions(self, plugin_id: str) -> None:
        """Terminate every external session of a stopping plugin (LC-006)."""
        self._require_consumption().stop_plugin(plugin_id)

    def withdraw_mcp(self, plugin_id: str, ref: str) -> None:
        """Withdraw one MCP entry (LC-006: before ``on_stop``; idempotent).

        The entry is kept as a retired tombstone so a late invocation answers
        ``CAPABILITY_UNAVAILABLE`` (arch. 13 §7) rather than a misleading
        ``NOT_FOUND``; the discovery never lists it.
        """
        entry = next(
            (
                candidate
                for candidate in self._entries.values()
                if candidate.ref == ref and candidate.plugin_id == plugin_id
            ),
            None,
        )
        if entry is None:
            return
        self._entries.pop((entry.kind, entry.name), None)
        if entry.uri:
            self._by_uri.pop(entry.uri, None)
        self._retired[(entry.kind, entry.name)] = entry
        provider = self._capabilities_provider
        if provider is not None:
            provider.withdraw_capability(plugin_id, ref)

    # --------------------------------------------------------------- discovery --

    def list_tools(self, principal: str) -> list[McpEntry]:
        """The MCP tools visible to ``principal`` (filtered, never cached)."""
        return self._discover(principal, McpEntryKind.TOOL)

    def list_resources(self, principal: str) -> list[McpEntry]:
        """The MCP resources visible to ``principal``."""
        return self._discover(principal, McpEntryKind.RESOURCE)

    def list_prompts(self, principal: str) -> list[McpEntry]:
        """The MCP prompts visible to ``principal``."""
        return self._discover(principal, McpEntryKind.PROMPT)

    def _discover(self, principal: str, kind: McpEntryKind) -> list[McpEntry]:
        self._require_principal(principal)
        visible: list[McpEntry] = []
        for entry in sorted(
            (candidate for candidate in self._entries.values() if candidate.kind is kind),
            key=lambda candidate: candidate.name,
        ):
            if not self._is_discoverable(entry):
                continue
            # Consultation only: the discovery never creates an audit access
            # entry per object; the request itself is audited once below.
            if self._permission_manager.evaluate(principal, entry.ref).allowed:
                visible.append(entry)
        self._audit_discovery(principal, kind, len(visible))
        return visible

    def _is_discoverable(self, entry: McpEntry) -> bool:
        """The object is listed only if its provider serves and its
        capability is invokable right now (ARCH-004, CAP-005)."""
        record = self._plugin_registry.get(entry.plugin_id)
        if record is None or record.state not in SERVING_STATES:
            return False
        try:
            self._capability_registry.ensure_invokable(parse_capability_ref(entry.ref))
        except (CapabilityNotFoundError, CapabilityUnavailableError, CapabilityRefError):
            return False
        return True

    # ------------------------------------------------------------- invocation --

    def call_tool(
        self,
        principal: str,
        name: str,
        arguments: Mapping[str, Any] | None,
        *,
        invocation_id: str | None = None,
    ) -> Any:
        """Route one ``tools/call`` to the provider of the tool.

        The full CORE-006 sequence runs in the pipeline: authorization
        re-evaluated at every call (audited by the manager, allowed or
        refused), liveness, schema validation before the handler, timeout.
        """
        entry = self._resolve_invokable(principal, McpEntryKind.TOOL, name)
        return self._invoke(principal, entry, dict(arguments or {}), invocation_id)

    def resolve_resource(self, principal: str, uri: str) -> McpEntry:
        """Resolve one resource URI to its entry, refusing an unavailable one.

        Raises:
            CapabilityNotFound: Unknown URI on ``orbit-mcp``.
            CapabilityUnavailable: The provider stopped or paused.
        """
        self._require_principal(principal)
        entry = self._by_uri.get(uri) or self._retired_by_uri(uri)
        if entry is None:
            raise CapabilityNotFound(f"MCP resource {uri!r} is not registered on orbit-mcp")
        if (entry.kind, entry.name) not in self._entries:
            self._raise_unavailable(entry)
        return entry

    def read_resource(
        self,
        principal: str,
        uri: str,
        *,
        invocation_id: str | None = None,
    ) -> Any:
        """Route one ``resources/read`` by URI."""
        entry = self.resolve_resource(principal, uri)
        return self._invoke(principal, entry, {}, invocation_id)

    def get_prompt(
        self,
        principal: str,
        name: str,
        arguments: Mapping[str, str] | None,
        *,
        invocation_id: str | None = None,
    ) -> Any:
        """Route one ``prompts/get`` to the provider of the prompt."""
        entry = self._resolve_invokable(principal, McpEntryKind.PROMPT, name)
        return self._invoke(principal, entry, dict(arguments or {}), invocation_id)

    def _resolve_invokable(self, principal: str, kind: McpEntryKind, name: str) -> McpEntry:
        self._require_principal(principal)
        entry = self._entries.get((kind, name))
        if entry is None:
            retired = self._retired.get((kind, name))
            if retired is not None:
                self._raise_unavailable(retired)
            raise CapabilityNotFound(f"MCP {kind.value} {name!r} is not registered on orbit-mcp")
        return entry

    def _retired_by_uri(self, uri: str) -> McpEntry | None:
        return next(
            (
                entry
                for entry in self._retired.values()
                if entry.kind is McpEntryKind.RESOURCE and entry.uri == uri
            ),
            None,
        )

    def _raise_unavailable(self, entry: McpEntry) -> None:
        record = self._plugin_registry.get(entry.plugin_id)
        state = record.state.value if record is not None else "uninstalled"
        raise CapabilityUnavailable(
            f"The MCP {entry.kind.value} {entry.name!r} is not available: "
            f"provider {entry.plugin_id!r} is {state} (arch. 11 §6)"
        )

    def _invoke(
        self,
        principal: str,
        entry: McpEntry,
        payload: dict[str, Any],
        invocation_id: str | None,
    ) -> Any:
        pipeline = self._ensure_pipeline()
        try:
            return pipeline.invoke(
                consumer=principal,
                ref=entry.ref,
                payload=payload,
                invocation_id=invocation_id,
            )
        except CapabilityNotFound as error:
            # A provider that stopped mid-flight: the capability withdrawal
            # is the liveness signal, but the documented MCP answer is
            # CAPABILITY_UNAVAILABLE (arch. 13 §7), not NOT_FOUND.
            record = self._plugin_registry.get(entry.plugin_id)
            if record is not None and record.state not in SERVING_STATES:
                raise CapabilityUnavailable(
                    f"The MCP {entry.kind.value} {entry.name!r} is not available: "
                    f"provider {entry.plugin_id!r} is {record.state.value}"
                ) from error
            raise

    def _ensure_pipeline(self) -> CapabilityInvocationPipeline:
        if self._capabilities_provider is None or self._host_loop is None:
            raise CapabilityUnavailable("The MCP invocation is not wired in this deployment")
        if self._pipeline is None:
            self._pipeline = CapabilityInvocationPipeline(
                capability_registry=self._capability_registry,
                permission_manager=self._permission_manager,
                audit_log=self._audit_log,
                quota_enforcer=(
                    self._quota_enforcer if self._quota_enforcer is not None else QuotaEnforcer()
                ),
                handler_for=self._capabilities_provider.handler_for_ref,
                host_loop=self._host_loop,
                options=self._invocation_options or InvocationOptions(),
            )
        return self._pipeline

    # ---------------------------------------------------------- reconciliation --

    def reconcile_configured_mcp(
        self, plugin_id: str, declared: tuple[str, ...]
    ) -> dict[str, tuple[str, ...]]:
        """MANIFEST-001 MCP reconciliation after ``on_initialize``.

        The manifest declares each MCP entry as a ``kind: mcp`` capability
        named ``<tool|resource|prompt>.<name>``. A declared entry never
        registered is a **blocking** gap (the activation is compensated); a
        registered entry without a declaration is signalled (warning +
        ``core.mcp.reconciliation``) without refusing the activation, the
        same downgrade policy as the tool reconciliation of 06-01.
        """
        registered = {
            entry.registration_name
            for entry in self._entries.values()
            if entry.plugin_id == plugin_id
        }
        declared_set = set(declared)
        missing = tuple(sorted(declared_set - registered))
        undeclared = tuple(sorted(registered - declared_set))
        if missing:
            msg = (
                "MANIFEST-001 reconciliation failed: the MCP entries "
                f"{missing!r} are declared in the manifest but were not "
                "registered during Initialize"
            )
            raise LifecycleReconciliationGap(msg)
        if undeclared:
            logger.warning(
                "MANIFEST-001 MCP reconciliation for plugin %r: registered=%s "
                "declared=%s undeclared=%s",
                plugin_id,
                tuple(sorted(registered)),
                tuple(sorted(declared_set)),
                undeclared,
            )
            self._publish(
                "core.mcp.reconciliation",
                {
                    "plugin_id": plugin_id,
                    "registered": list(sorted(registered)),
                    "declared": list(sorted(declared_set)),
                    "undeclared": list(undeclared),
                    "missing": list(missing),
                },
            )
        return {
            "registered": tuple(sorted(registered)),
            "declared": tuple(sorted(declared_set)),
            "undeclared": undeclared,
            "missing": missing,
        }

    # --------------------------------------------------------------- internals --

    def _require_principal(self, principal: str) -> None:
        if not principal or not _PRINCIPAL_RE.fullmatch(principal):
            raise McpPrincipalError(
                f"The MCP client principal {principal!r} is not resolvable: expected "
                "'mcp-client:<name>' or 'plugin:<id>' (MCP-AUTH-001)"
            )

    def _audit_discovery(self, principal: str, kind: McpEntryKind, returned: int) -> None:
        grants = self._authorization_registry.list(consumer=principal)
        self._audit_log.append(
            principal=principal,
            object=f"mcp:{kind.value}s",
            action=AuditAction.MCP_CONNECTION,
            result="allowed",
            details={
                "event": "discovery",
                "returned": returned,
                "grants": len(grants),
            },
        )

    def _publish(self, event_type: str, data: dict[str, Any]) -> None:
        if self._event_bus is None or self._producer is None:
            return
        try:
            self._event_bus.publish_threadsafe(event_type, data, producer=self._producer)
        except (EventBusNotRunningError, InvalidEventPayloadError, UnknownEventTypeError) as error:
            logger.error("Cannot publish %s: %s", event_type, error)
