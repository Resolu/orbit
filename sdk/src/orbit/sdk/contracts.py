"""Public data contracts of ``orbit.sdk`` (prompt 03-01, arch. 07 §3-§4).

Plain, JSON-friendly value objects crossing the SDK boundary. They are
versioned like the rest of the package (SDK-005): an added optional field
is a MINOR, a removal or a type change is a MAJOR.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

__all__ = [
    "ConfigChange",
    "Event",
    "HealthReport",
    "OrbitPlugin",
    "StateChange",
    "Unsubscribe",
]

#: Callback unsubscribing a previous registration (idempotent by contract).
Unsubscribe = Callable[[], None]

#: Handler of one ``ctx.events.subscribe`` delivery (sync or async).
EventHandler = Callable[["Event"], None] | Callable[["Event"], Awaitable[None]]

#: Callback of ``ctx.config.on_change`` (sync or async), one changed value.
ConfigChangeCallback = (
    Callable[["ConfigChange"], None] | Callable[["ConfigChange"], Awaitable[None]]
)

#: Callback of ``ctx.lifecycle.on_state_change`` (sync or async).
StateChangeCallback = (
    Callable[["StateChange"], None] | Callable[["StateChange"], Awaitable[None]]
)


@dataclass(frozen=True, slots=True)
class ConfigChange:
    """One changed configuration value (arch. 07 §3.2, arch. 15 §2.3).

    Attributes:
        path: Dotted path of the value inside the plugin configuration
            (top-level TOML keys, nested tables joined with dots).
        old: Previous merged value (``None`` when the key did not exist).
        new: New merged value (``None`` when the key was removed).
    """

    path: str
    old: Any = None
    new: Any = None


@dataclass(frozen=True, slots=True)
class Event:
    """One event delivered by ``ctx.events`` (arch. 07 §3.6, DEC-T15 shape).

    The envelope is Core-stamped: ``event_id``/``timestamp``/``producer``
    are never caller-declared, a plugin cannot forge them.

    Attributes:
        type: Concrete event type (ex. ``event.my-plugin.tick``).
        payload: Validated, JSON-ready payload of the event.
        event_id: Unique identifier stamped by the Core bus.
        timestamp: UTC ISO 8601 emission timestamp (TIME-001).
        producer: Verified producer identifier (``plugin.<id>`` for a
            plugin publication, the Core component otherwise).
    """

    type: str
    payload: Mapping[str, Any]
    event_id: str = ""
    timestamp: str = ""
    producer: str = ""


@dataclass(frozen=True, slots=True)
class StateChange:
    """One lifecycle state change of the plugin itself (arch. 07 §4).

    Attributes:
        old_state: Previous state (``None`` on the first transition).
        new_state: The state just entered (e.g. ``starting``, ``active``,
            ``stopping``).
    """

    old_state: str | None
    new_state: str


@dataclass(frozen=True, slots=True)
class HealthReport:
    """Voluntary health report set by the plugin (arch. 07 §4, arch. 16).

    Consumed today by the SDK inventory (``ctx.lifecycle.set_health``);
    the HealthMonitor (phase 10) will read the same structure without
    refoundation (PLUGIN-CLS-004).

    Attributes:
        status: One of ``healthy``, ``degraded``, ``unhealthy``.
        message: Human-readable, English detail (I18N-001); empty when
            the status speaks for itself.
        details: Free structured, JSON-ready complement.
    """

    status: str
    message: str = ""
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        allowed = ("healthy", "degraded", "unhealthy")
        if self.status not in allowed:
            msg = f"Invalid health status {self.status!r}: expected one of {allowed}"
            raise ValueError(msg)


@runtime_checkable
class OrbitPlugin(Protocol):
    """Contract of a plugin class (arch. 04 §3, arch. 07 §4).

    A plugin implements any subset of the hooks below; the Core calls them
    with the :class:`~orbit.sdk.PluginContext` it built. Hooks are
    idempotent and time-bounded (PLUGIN-CLS-002); the class does no work at
    import time (PLUGIN-CLS-005).
    """

    def on_initialize(self, ctx: Any) -> None:
        """Register capabilities/routes/tools/views; no long work (arch. 04 §3)."""
        ...

    def on_start(self, ctx: Any) -> None:
        """Start background tasks/threads/connections (arch. 04 §3)."""
        ...

    def on_pause(self, ctx: Any) -> None:
        """Suspend the useful work without closing resources (arch. 04 §3)."""
        ...

    def on_resume(self, ctx: Any) -> None:
        """Resume the useful work (arch. 04 §3)."""
        ...

    def on_stop(self, ctx: Any) -> None:
        """Stop everything started in ``on_start``; idempotent (arch. 04 §3)."""
        ...

    def health_check(self) -> HealthReport | None:
        """Optional periodic health probe (called by the Core, arch. 07 §4)."""
        ...
