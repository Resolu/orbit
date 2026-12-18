"""Health model of the HealthMonitor (prompt 10-01, arch. 16 §2-§4/§8).

Three health levels (arch. 16 §3): ``healthy`` / ``degraded`` (with a cause) /
``failed``. They are the HealthMonitor's own projection: the plugin
lifecycle state stays owned by the LifecycleManager (LC-002) and is never
mutated here. The persistent ``Degraded`` registry state is deliberately not
entered from the monitor (its state machine has no outgoing edge in 02-04):
the health level is a separate, readable layer exposed by the API.

Every incident carries a structured cause (kind, message, JSON details) and
never a raw traceback (ERR-003); the details only contain JSON-ready
observations such as type names, durations and counts.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

__all__ = [
    "IN_PROCESS_LIMITS",
    "HealthIncident",
    "HealthLimits",
    "HealthStatus",
    "IncidentKind",
    "PluginHealthSnapshot",
    "new_incident_id",
    "severity_of",
    "utc_now_iso",
]


def utc_now_iso() -> str:
    """Current UTC instant (TIME-001, ISO 8601 with offset)."""
    return datetime.now(UTC).isoformat()


def new_incident_id() -> str:
    """Opaque identifier of one incident (``inc_`` prefix)."""
    return f"inc_{uuid.uuid4().hex}"


class HealthStatus(StrEnum):
    """The three report levels of arch. 16 §3."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    FAILED = "failed"


class IncidentKind(StrEnum):
    """Structured incident types (arch. 16 §2 detection modes)."""

    #: A capability handler raised (proxy guard, GLOB-003).
    HANDLER_EXCEPTION = "handler_exception"
    #: A capability handler exceeded its timeout (MON-006).
    HANDLER_TIMEOUT = "handler_timeout"
    #: No heartbeat within ``heartbeat_interval * (miss_tolerance + 1)``.
    HEARTBEAT_MISSING = "heartbeat_missing"
    #: The plugin ``health_check()`` raised.
    HEALTH_CHECK_ERROR = "health_check_error"
    #: The plugin ``health_check()`` exceeded the check timeout.
    HEALTH_CHECK_TIMEOUT = "health_check_timeout"
    #: The asyncio loop lagged beyond the configured threshold (DEC-P11).
    LOOP_LAG = "loop_lag"
    #: The RuntimeManager detected an unexpected subprocess exit.
    PROCESS_KILLED = "process_killed"
    #: The plugin voluntarily reported ``degraded`` through ``set_health``.
    DECLARED_DEGRADED = "declared_degraded"
    #: The plugin voluntarily reported ``unhealthy`` through ``set_health``.
    DECLARED_UNHEALTHY = "declared_unhealthy"
    #: A health-driven restart or disable was requested on a stopped plugin.
    RESTART_SKIPPED = "restart_skipped"
    #: A health-driven lifecycle operation failed.
    LIFECYCLE_OPERATION_FAILED = "lifecycle_operation_failed"


#: Kinds that count as a *failure* (policy ``on_failure``); the others are
#: *degradations* (policy ``on_degraded``).
_FAILURE_KINDS: frozenset[IncidentKind] = frozenset(
    {
        IncidentKind.HANDLER_EXCEPTION,
        IncidentKind.HANDLER_TIMEOUT,
        IncidentKind.HEALTH_CHECK_ERROR,
        IncidentKind.HEALTH_CHECK_TIMEOUT,
        IncidentKind.PROCESS_KILLED,
        IncidentKind.DECLARED_UNHEALTHY,
        IncidentKind.LIFECYCLE_OPERATION_FAILED,
    }
)


def severity_of(kind: IncidentKind) -> str:
    """``failure`` for the failure kinds, ``degraded`` otherwise."""
    return "failure" if kind in _FAILURE_KINDS else "degraded"


@dataclass(frozen=True, slots=True)
class HealthIncident:
    """One recorded incident (arch. 16 §8).

    Attributes:
        incident_id: Opaque identifier (correlates the event and the API).
        plugin_id: The plugin concerned (or ``core`` for a global lag with no
            attributable suspect).
        timestamp: UTC ISO 8601 instant.
        kind: Structured incident type.
        severity: ``degraded`` or ``failure`` (policy branch).
        message: Readable cause, already sanitised (no stack).
        details: JSON-ready structured observations.
        invocation_id: Correlation with the capability invocation, if any.
        action: Policy action taken (``alert``/``restart``/``disable``/None).
        result: Outcome of that action (free text, sanitised).
        consecutive_failures: Consecutive failure counter at record time.
    """

    incident_id: str
    plugin_id: str
    timestamp: str
    kind: IncidentKind
    severity: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    invocation_id: str | None = None
    action: str | None = None
    result: str | None = None
    consecutive_failures: int = 0


#: Documented in-process limits (MON-005/ARCH-007): supervision is
#: best-effort, never isolation.
IN_PROCESS_LIMITS: tuple[str, ...] = (
    "In-process supervision is best-effort: it is not isolation (ARCH-007, MON-005).",
    "A total block of the asyncio loop cannot be detected from inside the process.",
    "A native crash or an OOM kill of the Orbit process cannot be intercepted; "
    "an external supervisor (systemd/watchdog) is recommended.",
    "Per-plugin memory attribution is impossible in-process: use subprocess mode "
    "for measurable per-plugin resources (arch. 16 §6).",
    "A sync handler abandoned after a timeout keeps its thread: accumulation is "
    "reported as a degradation, never recovered in-process (MON-006).",
)


@dataclass(frozen=True, slots=True)
class HealthLimits:
    """Honest in-process limits (MON-005, ARCH-007, arch. 16 §1/§6/§9).

    Exposed by the API and the diagnostics so the UI (10-02) can show the
    best-effort nature of the supervision and recommend subprocess mode.
    """

    mode: str = "in-process"
    best_effort: bool = True
    notes: tuple[str, ...] = IN_PROCESS_LIMITS
    subprocess_recommended: bool = True


@dataclass(frozen=True, slots=True)
class PluginHealthSnapshot:
    """Read-only health view of one plugin (API projection, 16 §7)."""

    plugin_id: str
    status: HealthStatus
    cause: str | None
    consecutive_failures: int
    restart_attempts: int
    declared_status: str | None
    declared_message: str | None
    last_heartbeat: float | None
    last_check: float | None
