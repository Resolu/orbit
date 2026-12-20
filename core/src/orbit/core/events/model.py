"""Event model and typed event-type catalogue (prompt 01-03, arch. 03 §5.3).

An :class:`OrbitEvent` carries two sections:

- ``meta`` — stamped by the bus itself: unique event id, UTC ISO 8601
  timestamp (TIME-001) and the **verified producer** identifier. The producer
  is handed to publishers as an opaque :class:`EventProducer` created by the
  bus; callers never write the field, which is the in-process groundwork for
  the SDK identity injection (DEC-P08, phase 03).
- ``data`` — payload validated at publication time against the schema of the
  event type, then stored as a JSON-ready dict (DEC-T15 envelope).

Event types are declared in an :class:`EventTypeCatalogue`: a concrete type
(ex. ``core.config.changed``) or a parameterised pattern (ex.
``plugin.*.state.changed``) maps to a pydantic payload model. Publishing an
unregistered type is an explicit error.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

from orbit.core.events.patterns import (
    EventPattern,
    parse_event_type,
    parse_pattern,
    pattern_matches,
)

__all__ = [
    "AccessRequestCreatedData",
    "AccessRequestDecidedData",
    "ApiReconciliationData",
    "CapabilityRegisteredData",
    "CapabilityWithdrawnData",
    "ConfigChange",
    "ConfigChangedData",
    "ConfigInvalidData",
    "DuplicateEventTypeError",
    "EventMeta",
    "EventProducer",
    "EventTypeCatalogue",
    "GrantChangedData",
    "NotificationCreatedData",
    "NotificationReadData",
    "NotificationRequestResolvedData",
    "OrbitEvent",
    "PluginConfigChangedData",
    "PluginStartedData",
    "PluginStateChangedData",
    "PluginStoppedData",
    "PluginStoppingData",
    "ProcessKilledData",
    "ToolInvokedData",
    "ToolRecommendedData",
    "ToolReconciliationData",
    "UiNavigationChangedData",
    "UiWebSessionClosedData",
    "UiWebSessionOpenedData",
    "UnknownEventTypeError",
    "build_core_catalogue",
]


class DuplicateEventTypeError(ValueError):
    """Raised when an event type is declared twice in the catalogue."""


class UnknownEventTypeError(LookupError):
    """Raised when publishing an event type that is not in the catalogue."""


class EventProducer:
    """Opaque handle identifying a verified producer of events.

    Only the bus hands these handles out (:meth:`EventBus.create_producer`);
    the producer stamped into :attr:`OrbitEvent.meta` always comes from the
    handle passed at publication, never from a caller-writable field. This is
    the in-process equivalent of the SDK identity injection planned for phase
    03 (DEC-P08): it protects against error and imprudence, not against
    malicious in-process code (ARCH-007).
    """

    __slots__ = ("_identifier",)

    def __init__(self, identifier: str) -> None:
        self._identifier = identifier

    @property
    def identifier(self) -> str:
        return self._identifier

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"EventProducer({self._identifier!r})"


class EventMeta(BaseModel):
    """Metadata stamped by the bus (arch. 03 §5.3)."""

    model_config = ConfigDict(frozen=True)

    #: Unique event identifier (UUID4 hex).
    event_id: str
    #: UTC timestamp (TIME-001); serialised as ISO 8601 in JSON.
    timestamp: datetime
    #: Verified producer identifier, taken from the :class:`EventProducer`.
    producer: str


class OrbitEvent(BaseModel):
    """A single event flowing through the bus: ``meta`` + validated ``data``."""

    model_config = ConfigDict(frozen=True)

    #: Concrete event type, ex. ``plugin.a.state.changed``.
    type: str
    meta: EventMeta
    #: Validated payload, JSON-ready (model dump of the type's schema).
    data: dict[str, Any]


# --------------------------------------------------------------------------
# Payload schemas of the event types declared by the Core. Kept minimal for
# v1; later prompts (01-04, 02-04, 06-01) refine their own payloads.
# --------------------------------------------------------------------------


class PluginStateChangedData(BaseModel):
    """Payload of ``plugin.<id>.state.changed`` (arch. 03 §2, refined by
    prompt 02-04 LC-004: the optional readable cause accompanies a failure
    or an error-state change; ``None`` otherwise)."""

    plugin_id: str
    old_state: str | None = None
    new_state: str
    cause: str | None = None


class PluginStartedData(BaseModel):
    """Payload of ``plugin.<id>.started`` (arch. 06 §3.3, prompt 02-04)."""

    plugin_id: str


class PluginStoppingData(BaseModel):
    """Payload of ``plugin.<id>.stopping`` (arch. 06 §3.4, prompt 02-04)."""

    plugin_id: str


class PluginStoppedData(BaseModel):
    """Payload of ``plugin.<id>.stopped`` (arch. 06 §3.4, prompt 02-04):
    ``graceful`` is ``False`` after a forced stop (on_stop timeout or
    exception)."""

    plugin_id: str
    graceful: bool


class ConfigChange(BaseModel):
    """One changed value in a ``core.config.changed`` payload (prompt 01-04).

    ``old``/``new`` are JSON-ready values (``None`` when the key did not
    exist or was removed); ``path`` is a dotted path inside the
    configuration tree (ex. ``server.port``, ``plugins.overrides.<id>``).
    """

    path: str
    old: Any = None
    new: Any = None


class ConfigChangedData(BaseModel):
    """Payload of ``core.config.changed`` (arch. 03 §2, refined by 01-04).

    ``changed_keys`` keeps the flat list of changed dotted paths (v1 shape,
    kept for backward compatibility with 01-03 consumers); ``changes`` adds
    the old/new value of each change (prompt 01-04 §5.4).
    """

    changed_keys: tuple[str, ...] = ()
    changes: tuple[ConfigChange, ...] = ()


class ConfigInvalidData(BaseModel):
    """Payload of ``core.config.invalid`` (prompt 01-04, CFG-002).

    Published when a configuration revalidated at runtime is invalid: the
    previously active configuration stays active and this event carries the
    violations. The offending file is never rewritten by the Core.
    """

    source: str
    violations: tuple[str, ...] = ()


class ToolInvokedData(BaseModel):
    """Payload of ``tool.invoked`` (arch. 03 §2; emitted from phase 06)."""

    tool_id: str
    caller: str


class ToolRecommendedData(BaseModel):
    """Payload of ``core.tool.recommended`` (prompt 06-01, arch. 14 §4).

    Published once a plugin becomes active with a non-empty manifest
    ``recommends.tools``: the decision screen (prompt 06-03, CUI-506)
    shows the suggestions. The payload carries **suggestions only** —
    no grant is created by the event (PERM-002, ARCH-004).
    """

    plugin_id: str
    consumer: str
    tools: tuple[str, ...] = ()


class ToolReconciliationData(BaseModel):
    """Payload of ``core.tool.reconciliation`` (prompt 06-01, MANIFEST-001).

    Published at the end of Initialize when the registered tools and the
    manifest declarations disagree. The ``missing`` half (declared but
    never registered) is already **blocking** through the generic
    lifecycle reconciliation (the activation fails and is compensated);
    this event signals the ``undeclared`` half — an inventory
    discrepancy surfaced, never a reason to stop a working provider.
    """

    plugin_id: str
    registered: tuple[str, ...] = ()
    declared: tuple[str, ...] = ()
    undeclared: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


class ApiReconciliationData(BaseModel):
    """Payload of ``core.api.reconciliation`` (prompt 07-01, MANIFEST-001).

    Published at the end of Initialize when the registered api surfaces
    and the manifest declarations disagree at the **major-version**
    precision (API-VER-001: ``name@major`` is the surface identity). The
    ``missing`` half (a declared major never registered) is **blocking**
    through the version-aware reconciliation of the ApiGateway; this
    event signals the ``undeclared`` half — an inventory discrepancy
    surfaced, never a reason to stop a working provider.
    """

    plugin_id: str
    registered: tuple[str, ...] = ()
    declared: tuple[str, ...] = ()
    undeclared: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


class PluginEventData(RootModel[dict[str, Any]]):
    """Permissive payload of the plugin event types (``event.*``), prompt
    03-01: the payload must be a **JSON-ready** mapping (declared schemas for
    plugin events arrive with the permission model in phase 05)."""

    @model_validator(mode="after")
    def _json_ready(self) -> PluginEventData:
        try:
            json.dumps(self.root)
        except (TypeError, ValueError) as error:
            msg = f"The event payload must be JSON-ready: {error}"
            raise ValueError(msg) from error
        return self


class UiViewChangedData(BaseModel):
    """Payload of ``ui.view.changed`` (prompts 03-06 §5.2 / 04-07).

    Published by the ``ViewDescriptorRegistry`` on every descriptor
    mutation: ``published`` carries the new ``revision``; ``removed`` has
    ``revision=None`` (03-06 §7 retrait/désactivation). Content data never
    travels in the event — the Host re-fetches the descriptor by GET.
    """

    operation: Literal["published", "removed"]
    plugin_id: str
    view_id: str
    revision: int | None = None


class ProcessKilledData(BaseModel):
    """Payload of ``plugin.<id>.process_killed`` (prompt 03-05, arch. 16 §9).

    ``graceful`` distinguishes an expected shutdown from an abrupt exit; the
    incident is published for **unexpected** exits only. ``details`` carries
    the structured observation (pid, exit code, signal) — never a raw
    traceback (ERR-003).
    """

    plugin_id: str
    pid: int
    exit_code: int | None = None
    signal: int | None = None
    reason: str
    graceful: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class UiWebSessionOpenedData(BaseModel):
    """Payload of ``plugin.<id>.ui.web_session.opened`` (prompt 15-03, 15-01 §9.4).

    Observability only: the ticket, the asset content and the theme never
    travel in the event.
    """

    session_id: str
    view_id: str
    expires_at: str


class UiWebSessionClosedData(BaseModel):
    """Payload of ``plugin.<id>.ui.web_session.closed`` (prompt 15-03).

    ``reason`` is one of ``expired``, ``navigated-away``, ``plugin-stopped``,
    ``protocol-violation`` or ``quota``.
    """

    session_id: str
    view_id: str
    reason: str


class PluginConfigChangedData(BaseModel):
    """Payload of ``plugin.<id>.config.changed`` (prompt 15-10).

    Only the changed dotted keys are published: a configuration value, and a
    fortiori a secret, never travels in the event.
    """

    plugin_id: str
    changed_keys: list[str] = Field(default_factory=list)


class PluginHealthChangedData(BaseModel):
    """Payload of ``plugin.<id>.health.changed`` (prompt 10-01, arch. 16 §7).

    Published by the HealthMonitor on every health change, consumable by the
    UI (10-02) and by authorised plugins. ``status`` is the HealthMonitor
    vocabulary (``healthy``/``degraded``/``failed``); ``cause`` is a readable
    structured message (never a raw stack, ERR-003) and ``incident_id``
    correlates with the persistent history.
    """

    plugin_id: str
    status: str
    previous_status: str | None = None
    cause: str | None = None
    incident_id: str | None = None
    consecutive_failures: int = 0


class UiNavigationChangedData(BaseModel):
    """Stable navigation mutation consumed by UI Host 04-03/04-07.

    The payload contains navigation metadata only (CUI-1502), including the
    complete view on removal so a consumer can update without a second Core
    lookup. ``permission`` is transported but deliberately not evaluated in
    this phase (CUI-318/UI-EVOL-03).
    """

    operation: Literal["added", "removed"]
    plugin_id: str
    view_id: str
    label: str
    icon: str
    route: str
    section: str
    permission: str | None = None
    title: str | None = None
    description: str | None = None
    shortcuts: tuple[str, ...] = ()
    ui_version: str
    #: Rendering mode of the view (15-02); a payload without it stays
    #: declarative. ``web_entry`` is metadata only, never a ticket or content.
    renderer: Literal["declarative", "web"] = "declarative"
    web_entry: str | None = None


class CapabilityRegisteredData(BaseModel):
    """Payload of ``plugin.<id>.capability.registered`` (prompt 05-01,
    arch. 11 §1): published by the SDK host provider at every
    ``ctx.capabilities.expose`` so the upper layers (UI, MCP) react without
    coupling. Discovery ≠ authorization (ARCH-004): the event carries no
    grant information."""

    plugin_id: str
    capability_ref: str
    kind: str
    name: str
    major: int
    version: str | None = None


class CapabilityWithdrawnData(BaseModel):
    """Payload of ``plugin.<id>.capability.withdrawn`` (prompt 05-01,
    LC-006): the capability left the active inventory (Stop withdrawal
    before ``on_stop``, or activation compensation)."""

    plugin_id: str
    capability_ref: str


class McpSessionStateData(BaseModel):
    """Payload of ``core.mcp.session.state`` (prompt 08-02, arch. 13 §4):
    one external MCP session changed state (``connected`` /
    ``disconnected`` / ``reconnecting``). Consumed by the UI (08-03); it
    carries no secret and no server output."""

    plugin_id: str
    server: str
    session_id: str
    state: str
    reason: str = ""
    attempts: int = 0
    attempt: int | None = None


class GrantChangedData(BaseModel):
    """Payload of ``core.grant.changed`` (prompt 05-01, arch. 12 §6): a
    grant changed state (created/revoked/suspended/restored). The upper
    layers (UI, MCP) react without coupling to the AuthorizationRegistry."""

    grant_id: str
    consumer: str
    provider: str
    capability: str
    state: str
    action: str


class AccessRequestCreatedData(BaseModel):
    """Payload of ``core.access.request.created`` (prompt 05-03 task 4,
    arch. 11 §4, CAP-003): a consumer requested access to an active
    capability. **Degraded notification variant**: the NotificationCenter of
    phase 09 (UI-EVOL-01) is not delivered yet, so the user notification is
    this Core event plus the persisted request in ``orbit.db`` (the request
    state lives in the AccessRequestRegistry, never in the notification
    system — prompt 09-02 will replace the provisional path)."""

    request_id: str
    consumer: str
    capability: str
    reason: str
    created_at: str


class AccessRequestDecidedData(BaseModel):
    """Payload of ``core.access.request.decided`` (prompt 05-03 task 6,
    CUI-804): a human decision was taken on an access request — granted
    (an ``active`` grant was created, also published as
    ``core.grant.changed``) or rejected (the request stays consultable in
    state ``rejected``). The plugin consumer is notified of the decision in
    both cases through this event (arch. 11 §4)."""

    request_id: str
    consumer: str
    capability: str
    decision: str
    decided_by: str
    grant_id: str | None = None


class NotificationCreatedData(BaseModel):
    """Payload of ``core.notification.created`` (prompt 09-01, UI-EVOL-01,
    ui 13 §2): one notification was persisted by the NotificationCenter.

    The payload is the UI projection of the notification (the full model of
    ui 13 §1 plus the current unread counter). It carries no authorization
    decision and no plugin code: ``title``/``body`` are plain-text data
    (CUI-1302).
    """

    notification_id: str
    source: str
    category: str
    level: str
    priority: str
    title: str
    body: str = ""
    request_state: str | None = None
    channels: tuple[str, ...] = ()
    aggregation_count: int = 1
    read: bool = False
    created_at: str
    unread_count: int = 0


class NotificationReadData(BaseModel):
    """Payload of ``core.notification.read`` (prompt 09-01, CUI-1303): one
    or several notifications were marked read; ``unread_count`` is the bell
    badge after the change."""

    notification_ids: tuple[str, ...] = ()
    unread_count: int = 0


class NotificationRequestResolvedData(BaseModel):
    """Payload of ``core.notification.request.resolved`` (prompt 09-02,
    UI-EVOL-01, ui 13 §5): an action request reached its final state.

    ``action_id`` is the chosen action for a human answer, ``None`` for an
    expiration or a cancellation. The Core relays this response to the emitter
    plugin but never executes the action (CUI-1308).
    """

    request_id: str
    notification_id: str
    source: str
    state: str
    action_id: str | None = None
    answered_at: str | None = None
    answered_by: str | None = None
    resolved_at: str
    unread_count: int = 0


class EventTypeCatalogue:
    """Typed catalogue mapping event types to their payload schema.

    A declaration is either a concrete type (``core.config.changed``) or a
    parameterised pattern (``plugin.*.state.changed``). Resolution prefers an
    exact registration over a pattern, then the first registered matching
    pattern.
    """

    def __init__(self) -> None:
        self._exact: dict[str, type[BaseModel]] = {}
        self._patterns: list[tuple[EventPattern, type[BaseModel]]] = []

    def register(self, event_type_pattern: str, payload_model: type[BaseModel]) -> None:
        """Declare ``event_type_pattern`` with ``payload_model`` as its schema.

        Raises:
            MalformedEventPatternError: If the declaration is malformed.
            DuplicateEventTypeError: If the exact declaration already exists.
        """
        pattern = parse_pattern(event_type_pattern)
        if pattern.segments and "*" not in pattern.segments:
            if pattern.raw in self._exact:
                msg = f"Event type {pattern.raw!r} is already declared"
                raise DuplicateEventTypeError(msg)
            self._exact[pattern.raw] = payload_model
            return
        self._patterns.append((pattern, payload_model))

    def declarations(self) -> tuple[str, ...]:
        """Raw declarations of the catalogue: exact types first, then patterns."""
        exact = tuple(self._exact)
        patterns = tuple(pattern.raw for pattern, _model in self._patterns)
        return exact + patterns

    def resolve(self, event_type: str) -> type[BaseModel]:
        """Return the payload model of ``event_type``.

        Raises:
            MalformedEventPatternError: If the event type is malformed.
            UnknownEventTypeError: If the type is not declared.
        """
        segments = parse_event_type(event_type)
        exact = self._exact.get(event_type)
        if exact is not None:
            return exact
        for pattern, payload_model in self._patterns:
            if pattern_matches(pattern, segments):
                return payload_model
        msg = f"Event type {event_type!r} is not declared in the catalogue"
        raise UnknownEventTypeError(msg)


def build_core_catalogue() -> EventTypeCatalogue:
    """Build the catalogue pre-declared with the Core's event types.

    The ``event.*`` patterns (added in prompt 03-01) declare the plugin
    event namespace consumed by the SDK (``orbit.sdk`` publication): any
    JSON-ready payload is accepted for plugin events; the TEMPORARY
    authorization check (namespace) lives in the SDK host provider.
    """
    catalogue = EventTypeCatalogue()
    catalogue.register("plugin.*.state.changed", PluginStateChangedData)
    catalogue.register("plugin.*.config.changed", PluginConfigChangedData)
    catalogue.register("plugin.*.started", PluginStartedData)
    catalogue.register("plugin.*.stopping", PluginStoppingData)
    catalogue.register("plugin.*.stopped", PluginStoppedData)
    catalogue.register("plugin.*.process_killed", ProcessKilledData)
    catalogue.register("plugin.*.health.changed", PluginHealthChangedData)
    catalogue.register("core.config.changed", ConfigChangedData)
    catalogue.register("core.config.invalid", ConfigInvalidData)
    catalogue.register("tool.invoked", ToolInvokedData)
    catalogue.register("core.tool.recommended", ToolRecommendedData)
    catalogue.register("core.tool.reconciliation", ToolReconciliationData)
    catalogue.register("core.api.reconciliation", ApiReconciliationData)
    catalogue.register("plugin.*.capability.registered", CapabilityRegisteredData)
    catalogue.register("plugin.*.capability.withdrawn", CapabilityWithdrawnData)
    catalogue.register("core.grant.changed", GrantChangedData)
    catalogue.register("core.mcp.session.state", McpSessionStateData)
    catalogue.register("core.access.request.created", AccessRequestCreatedData)
    catalogue.register("core.access.request.decided", AccessRequestDecidedData)
    catalogue.register("core.notification.created", NotificationCreatedData)
    catalogue.register("core.notification.read", NotificationReadData)
    catalogue.register("core.notification.request.resolved", NotificationRequestResolvedData)
    catalogue.register("ui.navigation.changed", UiNavigationChangedData)
    catalogue.register("ui.view.changed", UiViewChangedData)
    catalogue.register("plugin.*.ui.web_session.opened", UiWebSessionOpenedData)
    catalogue.register("plugin.*.ui.web_session.closed", UiWebSessionClosedData)
    # Plugin event namespace (prompt 03-01): one pattern per allowed depth
    # (a single-segment wildcard never crosses segment boundaries, arch. 03 §5.3).
    catalogue.register("event.*.*", PluginEventData)
    catalogue.register("event.*.*.*", PluginEventData)
    catalogue.register("event.*.*.*.*", PluginEventData)
    catalogue.register("event.*.*.*.*.*", PluginEventData)
    return catalogue
