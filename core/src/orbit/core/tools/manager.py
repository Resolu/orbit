"""ToolManager — activation, discovery and encadred invocation of tools
(prompt 06-01, arch. 14 §3/§5/§7, arch. 03 ``IToolManager``).

The manager is the **access** half of the tool system. It never authorizes
by itself: it delegates to the :class:`~orbit.core.permissions.manager.PermissionManager`
at every invocation (TOOL-003, PERM-003/CAP-005: no cache) and reuses the
:class:`~orbit.core.sdkhost.invocation.CapabilityInvocationPipeline`, so the
CORE-006 sequence is **identical** for capabilities and tools:

1. identification — the consumer principal derives from the Core-verified
   plugin identity (PERM-004);
2. authorization — ``check`` at every call; a missing/revoked activation is
   ``PermissionDenied`` and audited;
3. liveness — an absent tool (withdrawn, provider stopped) is
   ``CapabilityNotFound``; a paused/stopping provider is
   ``CapabilityUnavailable``;
4. encadrement — quotas, input-schema validation **before** the handler
   (TOOL-001 → ``ValidationFailed``), handler timeout, output validation;
5. audit — the decision (manager), the quota refusal (pipeline) and, for an
   ``audited`` tool, the invocation itself (duration, payload/result sizes,
   outcome — arch. 12 §7, TOOL-002).

The manager also exposes the manifest ``recommends.tools`` as **activation
suggestions** (admin API + ``core.tool.recommended`` event). A suggestion
never creates a right: the activation stays a human decision (PERM-002,
ARCH-004).
"""

from __future__ import annotations

import asyncio
import fnmatch
import inspect
import json
import logging
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from orbit.core.events.bus import EventBus, EventBusNotRunningError, InvalidEventPayloadError
from orbit.core.events.model import UnknownEventTypeError
from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.quotas import QuotaEnforcer, QuotaOptions
from orbit.core.permissions.refs import (
    CapabilityRef,
    CapabilityRefError,
    parse_capability_ref,
)
from orbit.core.permissions.requests import AccessRequestRegistry, AccessRequestState
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.sdkhost.invocation import CapabilityInvocationPipeline, InvocationOptions
from orbit.core.services import Service, ServiceState
from orbit.core.tools.models import ToolMetadata, ToolRecord, ToolRisk
from orbit.core.tools.registry import ToolRegistry
from orbit.sdk._host import ToolsProvider
from orbit.sdk.capabilities import (
    AuthorizationState,
)
from orbit.sdk.capabilities import (
    CapabilityDefinition as SdkCapabilityDefinition,
)
from orbit.sdk.errors import (
    CapabilityExposeError,
    CapabilityNotFound,
    CapabilityUnavailable,
    OperationTimeout,
    PermissionDenied,
    QuotaExceeded,
    SdkError,
    ToolError,
    ValidationFailed,
)
from orbit.sdk.tools import ToolDefinition as SdkToolDefinition
from orbit.sdk.tools import ToolResult as SdkToolResult

__all__ = ["ToolManager"]

logger = logging.getLogger("orbit.core.tools.manager")


class ToolManager(Service, ToolsProvider):
    """The access engine of the tool system (arch. 03 ``IToolManager``).

    The manager is also the Core-side implementation of the SDK
    ``ToolsProvider`` contract (arch. 07 §3.5): it is handed to every
    activation bundle by the
    :class:`~orbit.core.sdkhost.factory.SdkContextFactory`.
    """

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        capability_registry: CapabilityRegistry,
        permission_manager: PermissionManager,
        audit_log: AuditLog,
        quota_options: QuotaOptions | None = None,
        quota_enforcer: QuotaEnforcer | None = None,
        request_registry: AccessRequestRegistry | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        super().__init__(
            name="tool-manager",
            dependencies=(
                "tool-registry",
                "capability-registry",
                "permission-manager",
                "audit-log",
            ),
        )
        self._tool_registry = tool_registry
        self._capability_registry = capability_registry
        self._permission_manager = permission_manager
        self._audit_log = audit_log
        self._quota_options = quota_options
        self._quota_enforcer = quota_enforcer
        self._request_registry = request_registry
        self._event_bus = event_bus
        self._producer = event_bus.create_producer("core.tools") if event_bus else None
        self._capabilities_provider: SdkCapabilitiesProvider | None = None
        self._host_loop: asyncio.AbstractEventLoop | None = None
        self._pipeline: CapabilityInvocationPipeline | None = None

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        self._set_state(ServiceState.STOPPED)

    # ---------------------------------------------------------------- wiring ---

    def set_capabilities_provider(self, provider: SdkCapabilitiesProvider) -> None:
        """Bind the Core-side capability provider that owns the runtime
        handlers (the tool metadata is registered alongside the capability;
        the pipeline resolves the handler by reference)."""
        self._capabilities_provider = provider
        self._pipeline = None

    def set_host_loop(self, host_loop: asyncio.AbstractEventLoop) -> None:
        """Bind the Core asyncio loop used to run the handlers (DEC-P02)."""
        self._host_loop = host_loop
        self._pipeline = None

    # ----------------------------------------------------------- registration ---

    def register_tool(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: SdkToolDefinition,
        handler: Callable[[Mapping[str, Any]], Any],
    ) -> str:
        """Register one tool of the **verified** provider (PERM-004).

        The tool is exposed as a ``kind: tool`` capability (the generic
        registry and its LC-006 withdrawal/reconciliation apply unchanged)
        and its tool-specific metadata is persisted in the ToolRegistry.

        Raises:
            CapabilityExposeError: Malformed definition, missing input
                schema (TOOL-001) or double registration.
            CapabilityUnavailable: The capability exposure is not wired.
            ToolRegistryError: The metadata write failed (the capability
                registration is compensated).
        """
        provider = self._capabilities_provider
        if provider is None:
            raise CapabilityUnavailable("The tool registration is not wired in this deployment")
        if not isinstance(definition, SdkToolDefinition):
            msg = (
                "ctx.tools.register expects an orbit.sdk.tools.ToolDefinition, "
                f"got {type(definition).__name__}"
            )
            raise CapabilityExposeError(msg)
        input_schema = definition.input_schema
        if not input_schema:
            msg = (
                "A tool must declare an input schema (TOOL-001): refused at "
                "registration, never validated lazily at invocation"
            )
            raise CapabilityExposeError(msg)
        output_schema = dict(definition.output_schema or {})
        try:
            risk = ToolRisk(definition.risk)
        except ValueError as error:
            # The SDK definition already validates the risk; this is the
            # Core-side defence in depth — a raw ValueError never crosses
            # the SDK boundary (GLOB-003).
            msg = f"ToolDefinition.risk must be one of {tuple(r.value for r in ToolRisk)}"
            raise CapabilityExposeError(msg) from error
        # TOOL-002 is enforced Core-side too: a dangerous tool is always
        # audited, even if a definition tried to opt out.
        audited = True if risk is ToolRisk.DANGEROUS else bool(definition.audited)
        capability_definition = SdkCapabilityDefinition(
            kind="tool",
            name=definition.name,
            version=definition.version,
            description=definition.description,
            input_schema=dict(input_schema),
            output_schema=output_schema or None,
            idempotent=definition.idempotent,
        )
        ref_text = provider.expose_capability(
            plugin_id=plugin_id,
            plugin_version=plugin_version,
            definition=capability_definition,
            handler=_wrap_handler(handler),
        )
        try:
            parsed = parse_capability_ref(ref_text)
            self._tool_registry.register(
                ToolMetadata(
                    ref=parsed,
                    provider_id=plugin_id,
                    version=definition.version,
                    description=definition.description,
                    input_schema=dict(input_schema),
                    output_schema=output_schema,
                    idempotent=definition.idempotent,
                    risk=risk,
                    audited=audited,
                    timeout_default=definition.timeout_default,
                )
            )
        except Exception:
            # Keep the capability inventory and the tool metadata atomic.
            provider.withdraw_capability(plugin_id, ref_text)
            raise
        return ref_text

    def withdraw_tool(self, plugin_id: str, ref: str) -> None:
        """Withdraw one tool (LC-006: **before** ``on_stop``, and on any
        activation compensation). Idempotent; the capability is removed
        first so a concurrent call can only observe the withdrawn state."""
        provider = self._capabilities_provider
        if provider is not None:
            provider.withdraw_capability(plugin_id, ref)
        try:
            self._tool_registry.withdraw(parse_capability_ref(ref))
        except CapabilityRefError:
            logger.error("Cannot withdraw malformed tool reference %r", ref)

    # ------------------------------------------------------------- discovery ---

    def discover_tools(self, *, plugin_id: str, pattern: str = "*") -> list[dict[str, Any]]:
        """List the active tools with the caller's authorization state
        (ARCH-004: wide read — discovery is never a right)."""
        consumer = f"plugin:{plugin_id}"
        rows: list[dict[str, Any]] = []
        for record in self._capability_registry.list(kind="tool"):
            tool = self._tool_registry.get_optional(record.ref)
            if not _matches(pattern, record.ref.name, str(record.ref)):
                continue
            rows.append(
                {
                    "ref": str(record.ref),
                    "provider": record.ref.provider,
                    "name": record.ref.name,
                    "major": record.ref.major,
                    "version": record.version,
                    "description": record.description,
                    "input_schema": record.input_schema,
                    "output_schema": record.output_schema,
                    "idempotent": record.idempotent,
                    "risk": tool.risk.value if tool is not None else ToolRisk.EFFECTFUL.value,
                    "audited": tool.audited if tool is not None else False,
                    "timeout_default": tool.timeout_default if tool is not None else 10.0,
                    "status": record.status.value,
                    "authorization_state": self._authorization_state(consumer, record.ref).value,
                }
            )
        rows.sort(key=lambda row: str(row["ref"]))
        return rows

    def is_tool_authorized(self, *, plugin_id: str, tool: str) -> bool:
        """Point-in-time consultation (CAP-005: no cache, no token).

        Uses the **non-auditing** evaluation path of the PermissionManager:
        a consultation is not an access attempt (arch. 12 §7).

        Raises:
            CapabilityNotFound: The reference is malformed or is not a tool
                reference (an unknown but well-formed tool answers ``False``).
        """
        ref = self._parse_tool_ref(tool)
        return self._permission_manager.evaluate(f"plugin:{plugin_id}", ref).allowed

    def risk_of(self, ref: str) -> str | None:
        """The declared risk of one registered tool (``None`` when the
        reference is unknown or malformed) — the marker the administration
        API projects on the tool capabilities (prompt 06-01, arch. 14 §2)."""
        try:
            parsed = parse_capability_ref(ref)
        except CapabilityRefError:
            return None
        tool = self._tool_registry.get_optional(parsed)
        return tool.risk.value if tool is not None else None

    # ------------------------------------------------------------ invocation ---

    def invoke_tool(
        self,
        *,
        plugin_id: str,
        ref: str,
        args: Mapping[str, Any],
        timeout: float | None = None,
    ) -> Any:
        """Invoke one tool for the **verified** consumer (arch. 14 §7).

        Raises:
            PermissionDenied: The tool is not activated for the consumer or
                the activation/request state is revoked (TOOL-003).
            CapabilityNotFound: The tool was withdrawn or never registered.
            CapabilityUnavailable: The provider is paused/stopping.
            ValidationFailed: ``args`` violate the declared input schema.
            OperationTimeout: The handler exceeded the bound.
            ToolError: The handler raised (contained provider bug).
            QuotaExceeded: Frequency or payload-size quota exceeded.
            SdkError: Any other Core-internal failure, converted.
        """
        parsed = self._parse_tool_ref(ref)
        # Soft metadata lookup, **never** a liveness refusal: the error
        # ordering of the CORE-006 sequence is deliberate (arch. 11 §5/§6)
        # — the authorization decision must not leak the liveness, so a
        # missing or revoked activation stays ``PermissionDenied`` even
        # when the tool was withdrawn (LC-006). A valid activation on a
        # withdrawn tool sees the canonical ``CapabilityNotFound`` from
        # the capability inventory, which the pipeline consults after the
        # check (test §8.4).
        tool = self._tool_registry.get_optional(parsed)
        pipeline = self._ensure_pipeline()
        invocation_id = uuid.uuid4().hex
        effective_timeout = timeout
        if effective_timeout is None and tool is not None:
            effective_timeout = tool.timeout_default
        started = time.monotonic()
        try:
            result = pipeline.invoke(
                consumer=f"plugin:{plugin_id}",
                ref=ref,
                payload=args,
                timeout=effective_timeout,
                invocation_id=invocation_id,
                handler_error=ToolError,
            )
        except PermissionDenied:
            self._audit_invocation(tool, plugin_id, invocation_id, "denied", started, args=args)
            raise
        except QuotaExceeded:
            self._audit_invocation(
                tool, plugin_id, invocation_id, "quota_exceeded", started, args=args
            )
            raise
        except ValidationFailed:
            self._audit_invocation(
                tool, plugin_id, invocation_id, "validation_failed", started, args=args
            )
            raise
        except OperationTimeout:
            self._audit_invocation(tool, plugin_id, invocation_id, "timeout", started, args=args)
            raise
        except SdkError:
            self._audit_invocation(tool, plugin_id, invocation_id, "failed", started, args=args)
            raise
        self._audit_invocation(
            tool,
            plugin_id,
            invocation_id,
            "success",
            started,
            args=args,
            result_value=result,
        )
        return result

    # ------------------------------------------------------- recommendations ---

    def describe_recommendations(
        self, plugin_id: str, recommended: Mapping[str, Any] | list[str] | tuple[str, ...]
    ) -> list[dict[str, Any]]:
        """Project the manifest ``recommends.tools`` as activation
        suggestions (prompt 06-01 task 5, PERM-002/CUI-506).

        A suggestion **creates no right** (ARCH-004): each row states
        whether the tool is currently registered and this plugin's current
        authorization state. The effective activation stays a human
        decision through the Core administration.
        """
        consumer = f"plugin:{plugin_id}"
        rows: list[dict[str, Any]] = []
        for raw in recommended:
            try:
                ref = parse_capability_ref(str(raw))
            except CapabilityRefError:
                rows.append(
                    {
                        "ref": str(raw),
                        "provider": "",
                        "name": str(raw),
                        "registered": False,
                        "description": "",
                        "risk": None,
                        "authorization_state": AuthorizationState.NOT_AUTHORIZED.value,
                    }
                )
                continue
            tool = self._tool_registry.get_optional(ref)
            rows.append(
                {
                    "ref": str(ref),
                    "provider": ref.provider,
                    "name": ref.name,
                    "registered": tool is not None,
                    "description": tool.metadata.description if tool is not None else "",
                    "risk": tool.risk.value if tool is not None else None,
                    "authorization_state": self._authorization_state(consumer, ref).value,
                }
            )
        return rows

    def announce_recommendations(
        self, plugin_id: str, tools: tuple[str, ...] | list[str] | None
    ) -> None:
        """Publish ``core.tool.recommended`` for the decision screen.

        The event carries suggestions only (never a grant): the upper layers
        (UI, MCP) react without coupling to the ToolRegistry.
        """
        if not tools:
            return
        self._publish(
            "core.tool.recommended",
            {
                "plugin_id": plugin_id,
                "consumer": f"plugin:{plugin_id}",
                "tools": list(tools),
            },
        )

    def reconcile_configured_tools(
        self, plugin_id: str, declared: tuple[str, ...] | set[str] | list[str]
    ) -> dict[str, tuple[str, ...]]:
        """MANIFEST-001 tool reconciliation: detect the declared/registered
        gaps (prompt 06-01 §8 test 8).

        The **missing declared tool** case is already blocking through the
        generic lifecycle reconciliation (the activation fails and is
        compensated). This method detects the **registered but undeclared**
        extra and signals it (warning log + ``core.tool.reconciliation``
        event) without refusing the activation — the generic rule tolerates
        extra registrations, and an undeclared tool is an inventory
        discrepancy to surface, not a reason to stop a working provider.
        """
        registered = tuple(
            sorted(record.ref.name for record in self._tool_registry.list(provider=plugin_id))
        )
        declared_set = set(declared)
        undeclared = tuple(sorted(set(registered) - declared_set))
        missing = tuple(sorted(declared_set - set(registered)))
        if undeclared or missing:
            logger.warning(
                "MANIFEST-001 tool reconciliation for plugin %r: registered=%s declared=%s "
                "undeclared=%s missing=%s",
                plugin_id,
                registered,
                tuple(sorted(declared_set)),
                undeclared,
                missing,
            )
            self._publish(
                "core.tool.reconciliation",
                {
                    "plugin_id": plugin_id,
                    "registered": registered,
                    "declared": tuple(sorted(declared_set)),
                    "undeclared": undeclared,
                    "missing": missing,
                },
            )
        return {
            "registered": registered,
            "declared": tuple(sorted(declared_set)),
            "undeclared": undeclared,
            "missing": missing,
        }

    # ------------------------------------------------------------ internals ---

    def _parse_tool_ref(self, raw: str) -> CapabilityRef:
        try:
            ref = parse_capability_ref(raw)
        except CapabilityRefError as error:
            raise CapabilityNotFound(f"Unknown tool reference {raw!r}") from error
        if ref.kind != "tool":
            raise CapabilityNotFound(f"The reference {raw!r} is not a tool reference")
        return ref

    def _ensure_pipeline(self) -> CapabilityInvocationPipeline:
        if self._capabilities_provider is None or self._host_loop is None:
            raise CapabilityUnavailable("The tool invocation is not wired in this deployment")
        if self._pipeline is None:
            self._pipeline = CapabilityInvocationPipeline(
                capability_registry=self._capability_registry,
                permission_manager=self._permission_manager,
                audit_log=self._audit_log,
                quota_enforcer=(
                    self._quota_enforcer
                    if self._quota_enforcer is not None
                    else QuotaEnforcer(self._quota_options)
                ),
                handler_for=self._handler_for,
                host_loop=self._host_loop,
                options=InvocationOptions(quota_options=self._quota_options),
            )
        return self._pipeline

    def _handler_for(self, ref: CapabilityRef) -> Any:
        if self._capabilities_provider is None:
            return None
        return self._capabilities_provider.handler_for_ref(ref)

    def _authorization_state(self, consumer: str, ref: CapabilityRef) -> AuthorizationState:
        if self._permission_manager.evaluate(consumer, ref).allowed:
            return AuthorizationState.AUTHORIZED
        requests = self._request_registry
        if requests is not None:
            if requests.pending_request(consumer, str(ref)) is not None:
                return AuthorizationState.PENDING_REQUEST
            if requests.latest_request(consumer, str(ref), AccessRequestState.REJECTED) is not None:
                return AuthorizationState.REJECTED
        return AuthorizationState.NOT_AUTHORIZED

    def _audit_invocation(
        self,
        tool: ToolRecord | None,
        plugin_id: str,
        invocation_id: str,
        result: str,
        started: float,
        *,
        args: Mapping[str, Any],
        result_value: Any = None,
    ) -> None:
        """Journalise one invocation of an ``audited`` tool (TOOL-002,
        arch. 12 §7): duration and payload/result sizes, never the payload
        itself (it may carry sensitive data).

        A tool whose record is already gone (withdrawn mid-flight, LC-006)
        journals nothing here: the authorization decision and its refusal
        are already append-only in the AuditLog through the
        PermissionManager (PERM-007), and there is no contract left to
        attribute the entry to.
        """
        if tool is None or not tool.audited:
            return
        details: dict[str, Any] = {
            "duration_ms": round((time.monotonic() - started) * 1000.0, 3),
            "args_bytes": _json_size(args),
            "risk": tool.risk.value,
        }
        if result_value is not None:
            details["result_bytes"] = _json_size(result_value)
        self._audit_log.append(
            principal=f"plugin:{plugin_id}",
            object=str(tool.ref),
            action=AuditAction.TOOL_INVOKED,
            result=result,
            invocation_id=invocation_id,
            details=details,
        )

    def _publish(self, event_type: str, data: dict[str, Any]) -> None:
        """Publish one tool event; a bus failure is logged and never
        compromises the registry/inventory truth (GLOB-004)."""
        if self._event_bus is None or self._producer is None:
            return
        try:
            self._event_bus.publish_threadsafe(event_type, data, producer=self._producer)
        except (EventBusNotRunningError, InvalidEventPayloadError, UnknownEventTypeError) as error:
            logger.error("Cannot publish %s: %s", event_type, error)


def _wrap_handler(
    handler: Callable[[Mapping[str, Any]], Any],
) -> Callable[[Mapping[str, Any]], Any]:
    """Adapt a plugin handler for the invocation pipeline.

    The pipeline runs the handler on the Core loop; this wrapper awaits an
    async handler (so a plain ``ToolResult`` can be unwrapped) and returns
    the plain JSON-ready value. A provider bug still propagates and is
    converted to ``ToolError`` by the pipeline.
    """

    async def _call(payload: Mapping[str, Any]) -> Any:
        result = handler(payload)
        if inspect.isawaitable(result):
            result = await result
        if isinstance(result, SdkToolResult):
            return result.data
        return result

    return _call


def _matches(pattern: str, name: str, ref: str) -> bool:
    """fnmatch filter of the discovery, applied to the name and the ref."""
    if pattern in ("", "*"):
        return True
    return fnmatch.fnmatchcase(name, pattern) or fnmatch.fnmatchcase(ref, pattern)


def _json_size(value: Any) -> int:
    try:
        return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        return 0
