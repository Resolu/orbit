"""PermissionManager — the authorization evaluation engine (prompt 05-02,
arch. 03 §3 ``IPermissionManager``, arch. 12 §3/§4).

The manager answers the question **"may this principal use this capability,
right now?"**. It **evaluates, it never stores** (arch. 03 §1): the grants
live in the :class:`~orbit.core.permissions.authorization.AuthorizationRegistry`
and the capability truth in the
:class:`~orbit.core.permissions.capabilities.CapabilityRegistry` — both are
consulted on **every** call, with no memoisation whatsoever (PERM-003,
CAP-005, DEC-V12: a revocation is effective at the next invocation).

Policy (arch. 12 §3 — refus par défaut, délégation humaine, granularité
croissante):

- **Default: refuse** every inter-principal access — a capability of another
  plugin, a native tool, an event of another plugin, an external MCP
  consumption, an external HTTP client — unless an **active grant** covers
  the exact object;
- **Documented exceptions**, wired but conservative:
  - the plugin's **own event space** — publishing an event type whose second
    segment is the plugin id (``event.<son-id>.*``) is allowed without a
    grant, as is subscribing inside the same space; the exception does **not**
    extend to the events of others (arch. 12 §3: subscription = refusal by
    default);
  - the **safe native tools list** (:attr:`PermissionOptions.safe_native_tools`)
    — empty by default, so a native tool is refused until the Core ships its
    safe list (the option is wired per arch. 12 §3, calibrated at 06-01);
  - the **pre-authorization policy** (:attr:`PermissionOptions.pre_authorized_prefixes`)
    — empty by default (refusal per the table of arch. 12 §3);
  - the **local UI** principal (``user``): wide reading, per arch. 12 §3 —
    the write confirmations are a UX concern handled above this engine;
- an **intra-principal** access (a plugin invoking its own capability) is
  not an inter-principal access: PERM-001 refuses inter-principal accesses,
  the plugin's own capability is its own surface.

Every evaluation is audited (arch. 12 §7): the decision is appended to the
append-only AuditLog with the principal, the object, the cause and the
invocation correlation id — the refusals never rely on the LoggingSystem
alone (PERM-007).

The manager is a Core-internal component (``permission-manager`` on the
service registry, after the three registers): it is **never** exposed to the
plugin SDK (PERM-002, SDK-004) and it never mutates a grant.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum

from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry, Grant, GrantState
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.errors import CapabilityRefError
from orbit.core.permissions.refs import (
    CapabilityRef,
    parse_capability_ref,
    parse_config_write_object,
)
from orbit.core.services import Service, ServiceState

__all__ = [
    "DecisionCause",
    "PermissionDecision",
    "PermissionManager",
    "PermissionOptions",
]

logger = logging.getLogger("orbit.core.permissions.manager")


class DecisionCause(StrEnum):
    """The explicit, auditable cause of one decision (never a bare boolean)."""

    #: An active grant covers the object (the human decision, PERM-002).
    GRANTED = "granted"
    #: The plugin's own event space (PERM-001 documented exception).
    SELF_EVENT_SPACE = "self_event_space"
    #: Intra-principal access: the consumer is the capability's provider.
    SELF_CAPABILITY = "self_capability"
    #: The native tool is on the configured safe list (arch. 12 §3).
    SAFE_NATIVE_TOOL = "safe_native_tool"
    #: The pre-authorization policy covers the object (arch. 12 §3).
    PRE_AUTHORIZED = "pre_authorized"
    #: The local UI principal (wide reading, arch. 12 §3 last row).
    UI_LOCAL = "ui_local"
    #: No grant and no policy exception: the default refusal (PERM-001).
    NO_GRANT_DEFAULT_DENY = "no_grant_default_deny"
    #: A grant exists but is revoked (PERM-005: effective immediately).
    GRANT_REVOKED = "grant_revoked"
    #: A grant exists but is suspended (PERM-006, consumer uninstalled).
    GRANT_SUSPENDED = "grant_suspended"
    #: The object is not a valid canonical capability reference.
    INVALID_REFERENCE = "invalid_reference"


@dataclass(frozen=True, slots=True)
class PermissionDecision:
    """The explicit outcome of one evaluation (arch. 03 §3: never a boolean).

    Attributes:
        allowed: Whether the access is authorized **for this invocation
            only** — the result must never be cached (CAP-005).
        cause: The auditable cause of the decision.
        consumer: The evaluated principal (``plugin:<id>``, ``user``...).
        capability: The canonical capability reference evaluated.
        grant_id: The identifier of the deciding grant, when one exists.
        reason: Human-readable, English complement (I18N-001).
    """

    allowed: bool
    cause: DecisionCause
    consumer: str
    capability: str
    grant_id: str | None = None
    reason: str = ""


@dataclass(frozen=True, slots=True)
class PermissionOptions:
    """The configurable edges of the default policy (arch. 12 §3).

    The defaults implement the documented table exactly: the safe-tool list
    and the pre-authorization policy start **empty** (refusal), so no
    option silently widens the policy. Calibration belongs to 06-01 and the
    command authority (decisions journal, quotas calibration deadline).
    """

    #: Names of the ``tool:core:<name>@<major>`` native tools any plugin may
    #: use without a grant (arch. 12 §3: "liste d'outils « sûrs »"). Empty.
    safe_native_tools: frozenset[str] = frozenset()
    #: Capability-reference prefixes allowed without a grant ("pré-autorisation
    #: possible par politique", arch. 12 §3). Empty by default.
    pre_authorized_prefixes: tuple[str, ...] = ()


def _plugin_id_of(consumer: str) -> str | None:
    """Return the plugin id of a ``plugin:<id>`` principal, else ``None``."""
    if consumer.startswith("plugin:") and len(consumer) > len("plugin:"):
        return consumer[len("plugin:") :]
    return None


def _own_event_space(consumer: str, segments: tuple[str, ...]) -> bool:
    """Whether the event reference lies in the consumer plugin's own space.

    The plugin event namespace of the Core bus is ``event.<plugin-id>.*``
    (prompt 03-01 catalogue, ``event.*.*`` and deeper): the own space is
    therefore ``event.<son-id>.*`` — the policy object of arch. 12 §3
    (``plugin.<son-id>.*``) expressed on the actual event-type space.
    """
    plugin_id = _plugin_id_of(consumer)
    if plugin_id is None:
        return False
    return len(segments) >= 3 and segments[0] == "event" and segments[1] == plugin_id


class PermissionManager(Service):
    """The authorization evaluation engine of the Core (arch. 03 §3).

    As a Core component it registers on the service registry (name
    ``permission-manager``, after ``capability-registry``,
    ``authorization-registry`` and ``audit-log``). It holds **no** state
    beyond its immutable options: every :meth:`check` re-reads the grants.

    Threading (DEC-V20): the evaluation is **thread-agnostic** — the SDK
    proxies may call :meth:`check` from the Core loop, a sync lifecycle hook
    thread (``asyncio.to_thread``), the IPC serve thread of a subprocess
    plugin or the SDK guard executor. The registers it consults run on the
    single Core-database connection, opened for cross-thread use and
    serialized by SQLite (``sqlite3.threadsafety == 3``), and every
    evaluation is a short, bounded read — so the same single evaluation
    path serves every caller without marshalling, and a hop onto a possibly
    blocked loop (a sync SDK call made on the loop) can never deadlock the
    authorization (arch. 03 §4: one sequence, in-process and subprocess).
    """

    def __init__(
        self,
        *,
        capability_registry: CapabilityRegistry,
        authorization_registry: AuthorizationRegistry,
        audit_log: AuditLog,
        options: PermissionOptions | None = None,
    ) -> None:
        super().__init__(
            name="permission-manager",
            dependencies=("capability-registry", "authorization-registry", "audit-log"),
        )
        self._capability_registry = capability_registry
        self._authorization_registry = authorization_registry
        self._audit_log = audit_log
        self._options = options if options is not None else PermissionOptions()

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """No resource of its own: the registers own the storage connection."""
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        self._set_state(ServiceState.STOPPED)

    @property
    def options(self) -> PermissionOptions:
        """The immutable policy options in force."""
        return self._options

    # ---------------------------------------------------------- evaluation ---

    def check(
        self,
        consumer: str,
        capability: str | CapabilityRef,
        *,
        invocation_id: str | None = None,
        request_id: str | None = None,
    ) -> PermissionDecision:
        """Evaluate one access — **at every invocation, without cache**
        (PERM-003, CAP-005, arch. 03 §4 step 2).

        Args:
            consumer: The verified principal (injected by the proxy —
                PERM-004: the caller never transmits an identity).
            capability: The canonical capability reference (or event object
                ``event:<publish|subscribe>:<pattern>``, arch. 12 §1).
            invocation_id: Optional invocation correlation id (audit).
            request_id: Optional API request correlation id (audit).

        Returns:
            The explicit :class:`PermissionDecision` of this invocation.

        Raises:
            Nothing: a malformed reference is an explicit ``denied`` decision
            (audited), never an exception — the proxy translates the decision
            into the canonical SDK error.
        """
        return self._check_now(
            consumer, capability, invocation_id=invocation_id, request_id=request_id
        )

    async def acheck(
        self,
        consumer: str,
        capability: str | CapabilityRef,
        *,
        invocation_id: str | None = None,
        request_id: str | None = None,
    ) -> PermissionDecision:
        """Awaitable form of :meth:`check` (same evaluation, same
        thread-agnostic path — for an async proxy caller)."""
        return self._check_now(
            consumer, capability, invocation_id=invocation_id, request_id=request_id
        )

    def evaluate(
        self,
        consumer: str,
        capability: str | CapabilityRef,
    ) -> PermissionDecision:
        """Evaluate one access **without auditing it** — the consultation
        path of prompt 05-03 (discovery state, ``ctx.permissions.
        is_authorized`` / ``ctx.capabilities.is_authorized``).

        A consultation is not an access attempt (arch. 12 §7 audits the
        *invocation* decisions): journalising every read-only state probe
        would flood the append-only journal with non-decision entries. The
        evaluation itself is **identical** to :meth:`check` — same policy,
        same grant re-read on every call (PERM-003/CAP-005: no cache), and
        it **creates and modifies nothing** (prompt 05-03 §8 test 6).

        Raises:
            Nothing: a malformed reference is an explicit ``denied``
            decision, like :meth:`check`.
        """
        if isinstance(capability, str) and parse_config_write_object(capability) is not None:
            return self._evaluate_config_write(consumer, capability)
        try:
            ref = (
                capability
                if isinstance(capability, CapabilityRef)
                else parse_capability_ref(capability)
            )
        except CapabilityRefError as error:
            return PermissionDecision(
                allowed=False,
                cause=DecisionCause.INVALID_REFERENCE,
                consumer=consumer,
                capability=str(capability),
                reason=str(error),
            )
        return self._evaluate(consumer, ref)

    def _check_now(
        self,
        consumer: str,
        capability: str | CapabilityRef,
        *,
        invocation_id: str | None = None,
        request_id: str | None = None,
    ) -> PermissionDecision:
        if isinstance(capability, str) and parse_config_write_object(capability) is not None:
            decision = self._evaluate_config_write(consumer, capability)
            self._audit_config_write(decision, invocation_id=invocation_id, request_id=request_id)
            return decision
        try:
            ref = (
                capability
                if isinstance(capability, CapabilityRef)
                else parse_capability_ref(capability)
            )
        except CapabilityRefError as error:
            return self._decide(
                consumer,
                str(capability),
                allowed=False,
                cause=DecisionCause.INVALID_REFERENCE,
                invocation_id=invocation_id,
                request_id=request_id,
                reason=str(error),
            )
        decision = self._evaluate(consumer, ref)
        self._audit_decision(decision, ref, invocation_id=invocation_id, request_id=request_id)
        return decision

    # ----------------------------------------------------------- internals ---

    def _evaluate(self, consumer: str, ref: CapabilityRef) -> PermissionDecision:
        capability = str(ref)
        # 1. The explicit grants of the AuthorizationRegistry (re-read every
        #    time: no cache, PERM-003/CAP-005).
        grants = self._authorization_registry.list(consumer=consumer, capability=capability)
        if ref.kind == "event":
            grants = [
                grant for grant in grants if self._event_grant_covers(grant, ref)
            ] or self._event_grants_by_pattern(consumer, ref)
        decision = self._decide_from_grants(consumer, ref, grants)
        if decision is not None:
            return decision
        # 2. The default policy and its documented exceptions (arch. 12 §3).
        return self._decide_by_default_policy(consumer, ref)

    def _decide_from_grants(
        self, consumer: str, ref: CapabilityRef, grants: list[Grant]
    ) -> PermissionDecision | None:
        """Decide from the grant states, most permissive explicit state first."""
        if not grants:
            return None
        if any(grant.state is GrantState.ACTIVE for grant in grants):
            active = next(grant for grant in grants if grant.state is GrantState.ACTIVE)
            return self._decision(
                consumer,
                ref,
                allowed=True,
                cause=DecisionCause.GRANTED,
                grant_id=active.grant_id,
            )
        if any(grant.state is GrantState.REVOKED for grant in grants):
            revoked = next(grant for grant in grants if grant.state is GrantState.REVOKED)
            return self._decision(
                consumer,
                ref,
                allowed=False,
                cause=DecisionCause.GRANT_REVOKED,
                grant_id=revoked.grant_id,
                reason="The grant was revoked (PERM-005: effective immediately)",
            )
        suspended = grants[0]
        return self._decision(
            consumer,
            ref,
            allowed=False,
            cause=DecisionCause.GRANT_SUSPENDED,
            grant_id=suspended.grant_id,
            reason="The grant is suspended (PERM-006: the consumer was uninstalled)",
        )

    def _evaluate_config_write(self, consumer: str, capability: str) -> PermissionDecision:
        """Evaluate the service object ``config:write:<plugin-id>`` (15-10).

        Same registry, same states, same default refusal as any grant: only
        an active human grant covering the exact object allows the write. A
        plugin principal never gets the object of another plugin, even with a
        stray grant (the SDK also refuses it by construction).
        """
        target = parse_config_write_object(capability)
        plugin_id = _plugin_id_of(consumer)
        if target is None or (plugin_id is not None and plugin_id != target):
            return PermissionDecision(
                allowed=False,
                cause=DecisionCause.NO_GRANT_DEFAULT_DENY,
                consumer=consumer,
                capability=capability,
                reason="A plugin only edits its own configuration",
            )
        grants = self._authorization_registry.list(consumer=consumer, capability=capability)
        if any(grant.state is GrantState.ACTIVE for grant in grants):
            active = next(grant for grant in grants if grant.state is GrantState.ACTIVE)
            return PermissionDecision(
                allowed=True,
                cause=DecisionCause.GRANTED,
                consumer=consumer,
                capability=capability,
                grant_id=active.grant_id,
            )
        if any(grant.state is GrantState.REVOKED for grant in grants):
            return PermissionDecision(
                allowed=False,
                cause=DecisionCause.GRANT_REVOKED,
                consumer=consumer,
                capability=capability,
                reason="The grant was revoked (PERM-005: effective immediately)",
            )
        if grants:
            return PermissionDecision(
                allowed=False,
                cause=DecisionCause.GRANT_SUSPENDED,
                consumer=consumer,
                capability=capability,
                reason="The grant is suspended (PERM-006)",
            )
        return PermissionDecision(
            allowed=False,
            cause=DecisionCause.NO_GRANT_DEFAULT_DENY,
            consumer=consumer,
            capability=capability,
            reason=(
                "Refused by default: no explicit 'config:write' grant covers this "
                "plugin (PERM-002, arch. 12 §3)"
            ),
        )

    def _audit_config_write(
        self,
        decision: PermissionDecision,
        *,
        invocation_id: str | None,
        request_id: str | None,
    ) -> None:
        self._audit_log.append(
            principal=decision.consumer,
            object=decision.capability,
            action=AuditAction.ACCESS_GRANTED if decision.allowed else AuditAction.ACCESS_DENIED,
            result="allowed" if decision.allowed else "denied",
            request_id=request_id,
            invocation_id=invocation_id,
            details={
                "cause": decision.cause.value,
                "kind": "service",
                "grant_id": decision.grant_id,
            },
        )

    def _decide_by_default_policy(self, consumer: str, ref: CapabilityRef) -> PermissionDecision:
        capability = str(ref)
        # UI locale: wide reading (arch. 12 §3); the write confirmations are
        # an UX-level concern above this engine.
        if consumer == "user":
            return self._decision(consumer, ref, True, DecisionCause.UI_LOCAL)
        # Intra-principal access: not an inter-principal access (PERM-001).
        if _plugin_id_of(consumer) == ref.provider:
            return self._decision(consumer, ref, True, DecisionCause.SELF_CAPABILITY)
        # Own event space (PERM-001 documented exception): publication yes,
        # subscription inside the same space yes, others' events no.
        if ref.kind == "event":
            segments = tuple(ref.name.split("."))
            if _own_event_space(consumer, segments):
                return self._decision(consumer, ref, True, DecisionCause.SELF_EVENT_SPACE)
            return self._decision(
                consumer,
                ref,
                False,
                DecisionCause.NO_GRANT_DEFAULT_DENY,
                reason=(
                    "Refused by default: the event object is outside the plugin's own "
                    "space and no grant covers it (arch. 12 §3)"
                ),
            )
        # Safe native tools (arch. 12 §3, wired, empty by default).
        if (
            ref.kind == "tool"
            and ref.provider == "core"
            and ref.name in self._options.safe_native_tools
        ):
            return self._decision(consumer, ref, True, DecisionCause.SAFE_NATIVE_TOOL)
        # Pre-authorization policy (arch. 12 §3, wired, empty by default).
        if any(capability.startswith(prefix) for prefix in self._options.pre_authorized_prefixes):
            return self._decision(consumer, ref, True, DecisionCause.PRE_AUTHORIZED)
        return self._decision(
            consumer,
            ref,
            False,
            DecisionCause.NO_GRANT_DEFAULT_DENY,
            reason=(
                "Refused by default: no active grant and no policy exception "
                "(PERM-001, arch. 12 §3)"
            ),
        )

    @staticmethod
    def _event_pattern_covers(pattern: str, ref: CapabilityRef) -> bool:
        """Whether an event grant ``pattern`` covers the concrete ``ref``.

        The grant and the concrete event share the operation
        (``publish``/``subscribe``). A ``*`` segment matches exactly one
        segment, except a **trailing** ``*`` which covers the rest of the
        namespace (the documented grant example
        ``event:publish:github-connector.*`` must cover the multi-segment
        event types of that plugin). A grant for another plugin's event
        namespace never covers this one.
        """
        try:
            grant_ref = parse_capability_ref(pattern)
        except CapabilityRefError:
            return False
        if grant_ref.kind != "event" or grant_ref.provider != ref.provider:
            return False
        grant_segments = tuple(grant_ref.name.split("."))
        concrete_segments = tuple(ref.name.split("."))
        if len(grant_segments) > len(concrete_segments):
            return False
        for index, grant_segment in enumerate(grant_segments):
            if grant_segment == "*":
                if index == len(grant_segments) - 1:
                    return True  # trailing wildcard: covers the remainder
                continue  # middle wildcard: exactly one segment
            if grant_segment != concrete_segments[index]:
                return False
        return len(grant_segments) == len(concrete_segments)

    @staticmethod
    def _event_grant_covers(grant: Grant, ref: CapabilityRef) -> bool:
        """Whether one persisted event grant covers the concrete reference.

        An event grant object (``event:publish:<pattern>``) authorizes the
        concrete event types matched by its pattern; the versioned kinds
        require the exact reference (COMPAT-003: the major is the identity).
        """
        if grant.capability == str(ref):
            return True
        return PermissionManager._event_pattern_covers(grant.capability, ref)

    def _event_grants_by_pattern(self, consumer: str, ref: CapabilityRef) -> list[Grant]:
        """Event grants of the consumer whose pattern covers ``ref``."""
        candidates = self._authorization_registry.list(consumer=consumer)
        return [grant for grant in candidates if self._event_pattern_covers(grant.capability, ref)]

    def _decision(
        self,
        consumer: str,
        ref: CapabilityRef,
        allowed: bool,
        cause: DecisionCause,
        *,
        grant_id: str | None = None,
        reason: str = "",
    ) -> PermissionDecision:
        return PermissionDecision(
            allowed=allowed,
            cause=cause,
            consumer=consumer,
            capability=str(ref),
            grant_id=grant_id,
            reason=reason,
        )

    def _decide(
        self,
        consumer: str,
        capability: str,
        *,
        allowed: bool,
        cause: DecisionCause,
        invocation_id: str | None,
        request_id: str | None,
        reason: str = "",
    ) -> PermissionDecision:
        decision = PermissionDecision(
            allowed=allowed,
            cause=cause,
            consumer=consumer,
            capability=capability,
            reason=reason,
        )
        self._audit_log.append(
            principal=consumer,
            object=capability,
            action=AuditAction.ACCESS_GRANTED if allowed else AuditAction.ACCESS_DENIED,
            result="allowed" if allowed else "denied",
            request_id=request_id,
            invocation_id=invocation_id,
            details={"cause": cause.value},
        )
        return decision

    def _audit_decision(
        self,
        decision: PermissionDecision,
        ref: CapabilityRef,
        *,
        invocation_id: str | None,
        request_id: str | None,
    ) -> None:
        self._audit_log.append(
            principal=decision.consumer,
            object=decision.capability,
            action=AuditAction.ACCESS_GRANTED if decision.allowed else AuditAction.ACCESS_DENIED,
            result="allowed" if decision.allowed else "denied",
            request_id=request_id,
            invocation_id=invocation_id,
            details={
                "cause": decision.cause.value,
                "kind": ref.kind,
                "provider": ref.provider,
                "grant_id": decision.grant_id,
            },
        )
        if not decision.allowed:
            logger.info(
                "Access denied: consumer %s, capability %s, cause %s",
                decision.consumer,
                decision.capability,
                decision.cause.value,
            )
