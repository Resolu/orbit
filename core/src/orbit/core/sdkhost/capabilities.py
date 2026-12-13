"""SDK host provider of the capability surface (prompt 05-01 exposure,
prompt 05-02 invocation; arch. 03 §4, arch. 11 §2/§5).

The provider is the Core-side half of ``ctx.capabilities``: it stamps the
**verified** plugin identity onto the capability reference (PERM-004 — the
plugin never transmits its identity), registers the capability in the
CapabilityRegistry with its runtime handler, publishes
``plugin.<id>.capability.registered`` / ``.withdrawn`` on the EventBus and
performs the withdrawal (LC-006: before ``on_stop``, and on any activation
compensation — the undo callbacks of the activation ledger).

The handlers are kept in a **runtime** map only: the CapabilityRegistry
stays the declarative truth (CORE-003). The consumption side —
:meth:`invoke_capability` — delegates to the
:class:`~orbit.core.sdkhost.invocation.CapabilityInvocationPipeline`, which
applies the full CORE-006 sequence (identification → authorization →
encadrement → audit) at every invocation.

Core-internal failures are converted into canonical SDK errors (GLOB-003).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from typing import Any

from orbit.core.events.bus import EventBus, EventBusNotRunningError, InvalidEventPayloadError
from orbit.core.events.model import UnknownEventTypeError
from orbit.core.permissions.audit import AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.permissions.capabilities import (
    CapabilityDefinition,
    CapabilityRecord,
    CapabilityRegistry,
)
from orbit.core.permissions.errors import (
    CapabilityNotFoundError,
    CapabilityRefError,
    CapabilityRegistryError,
    DuplicateCapabilityError,
    PermissionLayerError,
)
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.quotas import QuotaEnforcer
from orbit.core.permissions.refs import CapabilityRef, parse_capability_ref
from orbit.core.permissions.requests import AccessRequestRegistry, AccessRequestState
from orbit.core.sdkhost.invocation import CapabilityInvocationPipeline, InvocationOptions
from orbit.sdk._host import CapabilitiesProvider
from orbit.sdk.capabilities import AuthorizationState as SdkAuthorizationState
from orbit.sdk.capabilities import CapabilityDefinition as SdkCapabilityDefinition
from orbit.sdk.errors import (
    CapabilityExposeError,
    CapabilityNotFound,
    CapabilityUnavailable,
    SdkError,
)

__all__ = ["SdkCapabilitiesProvider"]

logger = logging.getLogger("orbit.core.sdkhost.capabilities")

#: Runtime handler of one exposed capability (sync or async).
CapabilityHandler = Callable[[Mapping[str, Any]], Any]


class SdkCapabilitiesProvider(CapabilitiesProvider):
    """Core-side capability surface: exposure (05-01) + invocation (05-02)."""

    def __init__(
        self,
        registry: CapabilityRegistry,
        event_bus: EventBus | None,
        *,
        permission_manager: PermissionManager | None = None,
        audit_log: AuditLog | None = None,
        invocation_options: InvocationOptions | None = None,
        authorization_registry: AuthorizationRegistry | None = None,
        request_registry: AccessRequestRegistry | None = None,
        quota_enforcer: QuotaEnforcer | None = None,
    ) -> None:
        self._registry = registry
        self._event_bus = event_bus
        self._producer = event_bus.create_producer("core.permissions") if event_bus else None
        # Runtime handlers: (plugin_id, ref) → handler. Cleared on withdrawal.
        self._handlers: dict[tuple[str, str], CapabilityHandler] = {}
        self._permission_manager = permission_manager
        self._invocation_options = invocation_options
        self._audit_log = audit_log
        # Prompt 05-03: the discovery/request/consultation surface is wired
        # only when the authorization truth is provided — without it the
        # read surface stays closed rather than answering without checks.
        self._authorization_registry = authorization_registry
        self._request_registry = request_registry
        # Prompt 06-01: the capabilities and the tools share one quota
        # enforcer — one counter per (consumer, capability ref), never a
        # double count between ``ctx.capabilities`` and ``ctx.tools``.
        self._quota_enforcer = quota_enforcer
        self._pipeline: CapabilityInvocationPipeline | None = None
        self._host_loop: asyncio.AbstractEventLoop | None = None
        # Prompt 10-01: HealthMonitor observation hooks (optional).
        self._activity_observer: Callable[[str], None] | None = None
        self._failure_observer: Callable[..., None] | None = None

    # ---------------------------------------------------------------- wiring --

    def set_observers(
        self,
        *,
        activity: Callable[[str], None] | None = None,
        failure: Callable[..., None] | None = None,
    ) -> None:
        """Wire the optional HealthMonitor observers (prompt 10-01).

        They observe the handler execution only and never alter the
        canonical SDK error returned to the caller (GLOB-003).
        """
        self._activity_observer = activity
        self._failure_observer = failure
        self._pipeline = None  # rebuilt with the new observers

    def set_host_loop(self, host_loop: asyncio.AbstractEventLoop) -> None:
        """Bind the Core asyncio loop (DEC-P02) used to run the handlers.

        Called by the factory at each activation assembly (the loop is
        running there); the handlers are marshalled onto it by the
        invocation pipeline.
        """
        self._host_loop = host_loop
        self._pipeline = None  # rebuilt lazily with the fresh loop

    def _ensure_pipeline(self) -> CapabilityInvocationPipeline:
        """Build (or rebuild) the invocation pipeline.

        Raises:
            CapabilityUnavailable: The permission layer is not wired in this
                deployment — the invocation surface stays closed rather than
                bypassing the authorization.
        """
        if self._permission_manager is None or self._audit_log is None:
            msg = "The capability invocation is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        if self._host_loop is None:
            msg = "The capability invocation has no running Core loop"
            raise CapabilityUnavailable(msg)
        if self._pipeline is None:
            self._pipeline = CapabilityInvocationPipeline(
                capability_registry=self._registry,
                permission_manager=self._permission_manager,
                audit_log=self._audit_log,
                quota_enforcer=(
                    self._quota_enforcer
                    if self._quota_enforcer is not None
                    else QuotaEnforcer(
                        self._invocation_options.quota_options
                        if self._invocation_options is not None
                        else None
                    )
                ),
                handler_for=self.handler_for_ref,
                host_loop=self._host_loop,
                options=self._invocation_options,
                activity_observer=self._activity_observer,
                failure_observer=self._failure_observer,
            )
        return self._pipeline

    # ------------------------------------------------------------- expose --

    def expose_capability(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        handler: CapabilityHandler,
    ) -> str:
        """Register one capability of the **verified** provider (PERM-004).

        The reference is derived Core-side:
        ``<kind>:<plugin-id>:<name>@<major>``. A definition that attempts to
        declare a provider is rejected before any registration.

        Raises:
            CapabilityExposeError: Malformed definition, double
                registration of the same reference, or a failed event
                publication is tolerated (logged) — the registration itself
                is atomic.
        """
        if not isinstance(definition, SdkCapabilityDefinition):
            msg = (
                "ctx.capabilities.expose expects an orbit.sdk.CapabilityDefinition, "
                f"got {type(definition).__name__}"
            )
            raise CapabilityExposeError(msg)
        if definition.provider is not None:
            msg = (
                "A capability definition must not declare a provider (PERM-004); "
                f"got {definition.provider!r} for the verified plugin {plugin_id!r}"
            )
            raise CapabilityExposeError(msg)
        core_definition = CapabilityDefinition(
            kind=definition.kind,
            name=definition.name,
            version=definition.version,
            description=definition.description,
            input_schema=dict(definition.input_schema) if definition.input_schema else None,
            output_schema=dict(definition.output_schema) if definition.output_schema else None,
            idempotent=definition.idempotent,
        )
        try:
            record = self._registry.register(provider_id=plugin_id, definition=core_definition)
        except DuplicateCapabilityError as error:
            msg = (
                f"The capability {error} is already registered (double registration, arch. 06 §3.1)"
            )
            raise CapabilityExposeError(str(error)) from error
        except CapabilityRegistryError as error:
            msg = f"The capability registration of {plugin_id!r} was refused: {error}"
            raise CapabilityExposeError(msg) from error
        self._handlers[(plugin_id, str(record.ref))] = handler
        self._publish(
            f"plugin.{plugin_id}.capability.registered",
            {
                "plugin_id": plugin_id,
                "capability_ref": str(record.ref),
                "kind": record.ref.kind,
                "name": record.ref.name,
                "major": record.ref.major,
                "version": record.version,
            },
        )
        return str(record.ref)

    # ----------------------------------------------------------- withdraw --

    def withdraw_capability(self, plugin_id: str, ref: str) -> None:
        """Withdraw one capability (LC-006, arch. 06 §6). Idempotent: the
        compensation may run the undo of an already-withdrawn registration."""
        try:
            parsed = parse_capability_ref(ref)
        except CapabilityRefError:
            logger.error("Cannot withdraw malformed capability reference %r", ref)
            return
        self._registry.withdraw(parsed)
        self._handlers.pop((plugin_id, ref), None)
        self._publish(
            f"plugin.{plugin_id}.capability.withdrawn",
            {"plugin_id": plugin_id, "capability_ref": ref},
        )

    def withdraw_plugin(self, plugin_id: str) -> None:
        """Withdraw every capability of one plugin (Core compensation
        helper; the ledger undos normally cover each registration)."""
        for record in self._registry.list(provider=plugin_id):
            self.withdraw_capability(plugin_id, str(record.ref))

    # ------------------------------------------------------------ handlers --

    def handler_for(self, ref: str) -> CapabilityHandler | None:
        """Return the runtime handler of one exposed capability, addressed
        by its canonical reference string."""
        return self._handlers.get((self._provider_id_of(ref), ref))

    def handler_for_ref(self, ref: Any) -> CapabilityHandler | None:
        """Return the runtime handler of one parsed capability reference
        (consumed by the invocation pipeline of prompt 05-02)."""
        return self._handlers.get((ref.provider, str(ref)))

    # ----------------------------------------------------------- invocation --

    def invoke_capability(self, *, plugin_id: str, ref: str, payload: Mapping[str, Any]) -> Any:
        """Invoke one capability **for the verified consumer** (prompt 05-02).

        The consumer principal is derived from the Core-verified
        ``plugin_id`` (PERM-004: the plugin never transmits its identity);
        the full CORE-006 sequence (identification → authorization →
        encadrement → audit) runs in
        :class:`~orbit.core.sdkhost.invocation.CapabilityInvocationPipeline`.

        Raises:
            PermissionDenied: No active grant and no policy exception.
            CapabilityNotFound: The capability is absent from the registry.
            CapabilityUnavailable: The provider is paused/stopping, or the
                invocation surface is not wired in this deployment.
            QuotaExceeded: Frequency or payload-size quota exceeded.
            OperationTimeout: The handler exceeded the configured timeout.
            SdkError: Any other Core-internal failure, converted.
        """
        pipeline = self._ensure_pipeline()
        consumer = f"plugin:{plugin_id}"
        return pipeline.invoke(consumer=consumer, ref=ref, payload=dict(payload))

    @staticmethod
    def _provider_id_of(ref: str) -> str:
        try:
            return parse_capability_ref(ref).provider
        except CapabilityRefError:  # pragma: no cover - defensive
            return ""

    # ------------------------------------------------- discovery/requests ---

    def _require_read_surface(
        self,
    ) -> tuple[PermissionManager, AuthorizationRegistry, AccessRequestRegistry]:
        """Resolve the collaborators of the read surface (prompt 05-03).

        Raises:
            CapabilityUnavailable: The authorization truth is not wired in
                this deployment — the read surface stays closed rather than
                answering without the checks (ARCH-004).
        """
        if (
            self._permission_manager is None
            or self._authorization_registry is None
            or self._request_registry is None
        ):
            msg = "The capability discovery/requests are not wired in this deployment"
            raise CapabilityUnavailable(msg)
        return self._permission_manager, self._authorization_registry, self._request_registry

    def discover_capabilities(
        self, *, plugin_id: str, kind: str | None = None
    ) -> list[dict[str, Any]]:
        """List the active capabilities with the caller's authorization
        state (prompt 05-03 task 2, arch. 11 §3, CAP-001/002).

        The wide read serves the access request: every active capability is
        listed, including the ones this consumer may not invoke. Each row
        carries the **declared** contract only (CAP-002) plus the fresh
        authorization state — ``authorized`` (active grant or documented
        policy exception), ``pending_request`` (CAP-003), ``rejected``
        (consultable refusal, CUI-804) or ``not_authorized``. The state is
        a **consultation**, evaluated on every call and never cached
        (CAP-005); it is computed with the non-auditing consultation path
        of the PermissionManager (:meth:`PermissionManager.evaluate`) — a
        discovery is not an access attempt (arch. 12 §7).

        Raises:
            CapabilityUnavailable: The authorization truth is not wired.
        """
        manager, _authorization, requests = self._require_read_surface()
        consumer = f"plugin:{plugin_id}"
        rows: list[dict[str, Any]] = []
        for record in self._registry.list(kind=kind):
            rows.append(
                {
                    **_record_row(record),
                    "authorization_state": self._authorization_state(
                        manager, requests, consumer, record.ref
                    ).value,
                }
            )
        rows.sort(key=lambda row: row["ref"])
        return rows

    def request_access(self, *, plugin_id: str, capability: str, reason: str) -> dict[str, Any]:
        """Persist one access request for the **verified** consumer
        (prompt 05-03 task 1, arch. 11 §4, CAP-003): the pending request is
        created (or its reason refreshed) and returned immediately — nobody
        waits for the human decision (CAP-004/PERM-002).

        The principal is derived from the Core-verified ``plugin_id``
        (PERM-004); the request may target a capability the consumer never
        declared (arch. 12 §5, DEC-V11) but must target an **active**
        capability — an unknown or malformed reference is the canonical
        ``CapabilityNotFound``, never a pending request.

        Raises:
            CapabilityNotFound: Unknown/malformed capability reference.
            CapabilityUnavailable: The authorization truth is not wired.
            SdkError: Any other Core-internal failure, converted (GLOB-003).
        """
        _manager, _authorization, requests = self._require_read_surface()
        consumer = f"plugin:{plugin_id}"
        try:
            request = requests.create(consumer, capability, reason)
        except CapabilityRefError as error:
            raise CapabilityNotFound(f"Unknown capability reference {capability!r}") from error
        except CapabilityNotFoundError as error:
            # An inactive capability is a typed error, never a pending
            # request (prompt 05-03 §8 test 4).
            raise CapabilityNotFound(str(error)) from error
        except PermissionLayerError as error:
            raise SdkError(f"The access request of {consumer!r} failed: {error}") from error
        return {
            "request_id": request.request_id,
            "capability": request.capability,
            "reason": request.reason,
            "state": request.state.value,
            "created_at": request.created_at,
        }

    def is_authorized(self, *, plugin_id: str, capability: str) -> bool:
        """Point-in-time consultation for the **verified** consumer
        (prompt 05-03, CAP-005): a fresh evaluation on every call, creating
        and modifying nothing — never a token, never a cache.

        Raises:
            CapabilityNotFound: The reference is malformed (an unknown but
                well-formed capability simply answers ``False``).
            CapabilityUnavailable: The authorization truth is not wired.
        """
        manager, _authorization, _requests = self._require_read_surface()
        try:
            ref = parse_capability_ref(capability)
        except CapabilityRefError as error:
            raise CapabilityNotFound(f"Unknown capability reference {capability!r}") from error
        return manager.evaluate(f"plugin:{plugin_id}", ref).allowed

    def _authorization_state(
        self,
        manager: PermissionManager,
        requests: AccessRequestRegistry,
        consumer: str,
        ref: CapabilityRef,
    ) -> SdkAuthorizationState:
        """Compute the fresh authorization state of ``(consumer, ref)``
        (prompt 05-03 task 2)."""
        if manager.evaluate(consumer, ref).allowed:
            return SdkAuthorizationState.AUTHORIZED
        if requests.pending_request(consumer, str(ref)) is not None:
            return SdkAuthorizationState.PENDING_REQUEST
        if requests.latest_request(consumer, str(ref), AccessRequestState.REJECTED) is not None:
            return SdkAuthorizationState.REJECTED
        return SdkAuthorizationState.NOT_AUTHORIZED

    # ------------------------------------------------------------ publishing --

    def _publish(self, event_type: str, data: dict[str, Any]) -> None:
        """Publish one registry event; a bus failure is logged and never
        blocks the registration truth (GLOB-004)."""
        if self._event_bus is None or self._producer is None:
            return
        try:
            self._event_bus.publish_threadsafe(event_type, data, producer=self._producer)
        except (EventBusNotRunningError, InvalidEventPayloadError, UnknownEventTypeError) as error:
            logger.error("Cannot publish %s: %s", event_type, error)


def _record_row(record: CapabilityRecord) -> dict[str, Any]:
    """JSON-ready row of one capability record, without the authorization
    state (CAP-002: only the declared contract leaves the Core)."""
    return {
        "ref": str(record.ref),
        "kind": record.ref.kind,
        "provider": record.ref.provider,
        "name": record.ref.name,
        "major": record.ref.major,
        "version": record.version,
        "description": record.description,
        "input_schema": record.input_schema,
        "output_schema": record.output_schema,
        "idempotent": record.idempotent,
        "status": record.status.value,
    }
