"""HealthMonitor — supervision of the plugins (prompt 10-01, arch. 16).

The monitor is a Core component wired at bootstrap. It observes, records and
reacts; it **never** mutates a plugin state itself: every transition it
decides (restart, automatic disable) is requested through the
:class:`~orbit.core.plugins.lifecycle.manager.LifecycleManager` (LC-002), so
the state machine stays the single executor (MON-001/MON-002).

Pipeline of one incident (arch. 16 §4):

1. an observation is produced by a detection source (proxy guard exception,
   heartbeat miss, ``health_check()`` error, loop lag, subprocess exit,
   voluntary ``set_health``) and queued thread-safely;
2. the scheduler drains it: the consecutive-failure counter is incremented,
   the health level (``healthy``/``degraded``/``failed``) is projected, the
   incident is persisted (bounded FIFO history) and published as
   ``plugin.<id>.health.changed``; a notification is emitted through the
   NotificationCenter when wired;
3. the policy decides: ``alert`` (followed degradation), ``restart`` (stop
   forced + start, deferred while a transition is in progress, exponential
   capped backoff) or ``disable`` (automatic ``Disabled``, visible and
   reversible). After ``max_consecutive_failures`` the automatic disable
   wins over the policy.

Honest limits (MON-005, ARCH-007): this is best-effort supervision, not
isolation. A total block of the loop, a native crash and per-plugin memory
attribution are out of reach in-process; they are documented in
:data:`~orbit.core.health.model.IN_PROCESS_LIMITS` and exposed by the API.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from orbit.core.config.manager import ConfigurationManager
from orbit.core.defaults import (
    DEFAULT_HEALTH_CHECK_TIMEOUT_SECONDS,
    DEFAULT_HEALTH_HISTORY_LIMIT,
    DEFAULT_HEALTH_LOOP_LAG_THRESHOLD_SECONDS,
    DEFAULT_HEALTH_SCHEDULER_INTERVAL_SECONDS,
)
from orbit.core.events.bus import EventBus, EventBusNotRunningError
from orbit.core.events.model import EventProducer, OrbitEvent
from orbit.core.health.model import (
    HealthIncident,
    HealthLimits,
    HealthStatus,
    IncidentKind,
    PluginHealthSnapshot,
    new_incident_id,
    severity_of,
    utc_now_iso,
)
from orbit.core.health.policy import HealthAction, HealthPolicy, HealthPolicyResolver
from orbit.core.health.store import HealthHistoryStore
from orbit.core.notifications.center import NotificationCenter
from orbit.core.notifications.model import NotificationLevel, NotificationPriority
from orbit.core.plugins.lifecycle.machine import IllegalTransitionError
from orbit.core.plugins.lifecycle.manager import (
    LifecycleManager,
    LifecycleTransitionFailed,
    TransitionInProgressError,
)
from orbit.core.plugins.loader.loader import PluginLoader
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import TRANSIENT_STATES, PluginState
from orbit.core.services import Service, ServiceState
from orbit.core.storage.manager import StorageManager

__all__ = ["HealthMonitor", "IHealthMonitor"]

logger = logging.getLogger("orbit.core.health")

_SERVICE_NAME = "health-monitor"

#: Kinds published by the monitor itself (no policy escalation loop).
_INTERNAL_KINDS: frozenset[IncidentKind] = frozenset(
    {IncidentKind.RESTART_SKIPPED, IncidentKind.LIFECYCLE_OPERATION_FAILED}
)


@dataclass(frozen=True, slots=True)
class _Observation:
    """Queued detection, drained by the scheduler tick."""

    plugin_id: str
    kind: IncidentKind
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    invocation_id: str | None = None


class IHealthMonitor:
    """Public contract of the health supervision (consumed by the admin API,
    the UI of 10-02 and the diagnostics)."""

    def policy_for(self, plugin_id: str) -> HealthPolicy:  # pragma: no cover - contract
        raise NotImplementedError

    def status(self, plugin_id: str) -> HealthStatus:  # pragma: no cover - contract
        raise NotImplementedError

    def snapshot(self, plugin_id: str) -> PluginHealthSnapshot:  # pragma: no cover - contract
        raise NotImplementedError

    def limits(self) -> HealthLimits:  # pragma: no cover - contract
        raise NotImplementedError

    def global_summary(self) -> dict[str, Any]:  # pragma: no cover - contract
        raise NotImplementedError

    def list_incidents(
        self,
        *,
        plugin_id: str | None = None,
        severity: str | None = None,
        since: str | None = None,
        limit: int = 200,
    ) -> list[HealthIncident]:  # pragma: no cover - contract
        raise NotImplementedError


class HealthMonitor(Service, IHealthMonitor):
    """The registered Core component (name ``health-monitor``)."""

    def __init__(
        self,
        *,
        plugin_registry: PluginRegistry,
        lifecycle: LifecycleManager,
        loader: PluginLoader,
        event_bus: EventBus,
        storage: StorageManager,
        notification_center: NotificationCenter | None = None,
        configuration: ConfigurationManager | None = None,
        clock: Callable[[], float] | None = None,
        policy_resolver: HealthPolicyResolver | None = None,
        scheduler_interval: float = DEFAULT_HEALTH_SCHEDULER_INTERVAL_SECONDS,
        check_timeout: float = DEFAULT_HEALTH_CHECK_TIMEOUT_SECONDS,
        loop_lag_threshold: float = DEFAULT_HEALTH_LOOP_LAG_THRESHOLD_SECONDS,
        history_limit: int = DEFAULT_HEALTH_HISTORY_LIMIT,
        scheduler_enabled: bool = True,
    ) -> None:
        """Wire the monitor.

        Args:
            plugin_registry: The plugin inventory (states, execution modes).
            lifecycle: The only transition executor (LC-002) used for the
                restart (MON-001) and the automatic disable (MON-003).
            loader: The loader, read to reach the in-process instance for the
                ``health_check()`` probe.
            event_bus: The bus carrying the detections and the
                ``plugin.<id>.health.changed`` publications.
            storage: The storage layer owning ``orbit.db`` (history).
            notification_center: Optional NotificationCenter (09-01): incident
                and automatic-disable notifications are emitted there when
                wired, the EventBus publication otherwise.
            configuration: Optional ConfigurationManager (policies from
                ``[health]``, CFG-001).
            clock: Monotonic clock (tests inject a fake one; default
                ``time.monotonic``).
            policy_resolver: Optional resolver override (tests).
            scheduler_interval: Scheduler tick period.
            check_timeout: Wall-clock bound of one ``health_check()`` probe.
            loop_lag_threshold: Loop-lag threshold of arch. 16 §2 (DEC-P11).
            history_limit: Bounded size of the persistent history (FIFO).
            scheduler_enabled: When ``False`` the subscriptions are still
                wired but no background task runs: the host drives the ticks
                with :meth:`run_once` (tests, embedded diagnostics).
        """
        super().__init__(
            name=_SERVICE_NAME,
            dependencies=("plugin-registry", "lifecycle-manager", "event_bus", "storage"),
        )
        self._plugin_registry = plugin_registry
        self._lifecycle = lifecycle
        self._loader = loader
        self._event_bus = event_bus
        self._storage = storage
        self._notification_center = notification_center
        self._configuration = configuration
        self._clock = clock or time.monotonic
        self._policy_resolver = policy_resolver or HealthPolicyResolver(configuration)
        self._store = HealthHistoryStore(storage)
        self._producer: EventProducer = event_bus.create_producer("core.health")

        self._interval = max(0.01, float(scheduler_interval))
        self._check_timeout = max(0.01, float(check_timeout))
        self._loop_lag_threshold = max(0.01, float(loop_lag_threshold))
        self._history_limit = max(1, int(history_limit))
        self._scheduler_enabled = scheduler_enabled

        self._lock = threading.Lock()
        self._pending: deque[_Observation] = deque()
        self._status: dict[str, HealthStatus] = {}
        self._cause: dict[str, str | None] = {}
        self._consecutive: dict[str, int] = {}
        self._restart_attempts: dict[str, int] = {}
        self._last_heartbeat: dict[str, float] = {}
        self._heartbeat_watched: set[str] = set()
        self._last_check: dict[str, float] = {}
        self._declared: dict[str, tuple[str, str]] = {}
        self._last_active_plugin: str | None = None
        self._next_restart: dict[str, float] = {}
        self._pending_restart: set[str] = set()
        self._restart_in_progress: set[str] = set()
        #: Plugins left ``Installed`` by a failed restart: the next attempt
        #: retries the Start instead of treating them as deliberately stopped.
        self._restart_retry_start: set[str] = set()
        self._pending_disable: set[str] = set()
        self._abandoned_threads: int = 0

        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._scheduler: asyncio.Task[None] | None = None
        self._unsubscribers: list[Callable[[], None]] = []
        self._stopping = False
        self._next_tick: float | None = None
        self._started_at: float | None = None

    # ------------------------------------------------------------ service ---

    async def start(self) -> None:
        """Subscribe to the incident sources and start the scheduler."""
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        self._stopping = False
        self._started_at = self._clock()
        self._next_tick = self._started_at + self._interval
        self._unsubscribers.append(
            self._event_bus.subscribe(
                "plugin.*.state.changed", self._on_state_changed, consumer="core.health"
            )
        )
        self._unsubscribers.append(
            self._event_bus.subscribe(
                "plugin.*.process_killed", self._on_process_killed, consumer="core.health"
            )
        )
        if self._scheduler_enabled:
            self._scheduler = asyncio.create_task(
                self._run_scheduler(), name="orbit-health-monitor"
            )
        self._set_state(ServiceState.RUNNING)

    async def stop(self) -> None:
        """Stop the scheduler and withdraw the subscriptions."""
        self._stopping = True
        if self._wake is not None:
            self._wake.set()
        if self._scheduler is not None:
            self._scheduler.cancel()
            await asyncio.gather(self._scheduler, return_exceptions=True)
            self._scheduler = None
        for unsubscribe in self._unsubscribers:
            try:
                unsubscribe()
            except Exception:  # pragma: no cover - defensive
                logger.debug("Cannot unsubscribe the health monitor", exc_info=True)
        self._unsubscribers.clear()
        self._loop = None
        self._set_state(ServiceState.STOPPED)

    # ------------------------------------------------------- public reads ---

    def policy_for(self, plugin_id: str) -> HealthPolicy:
        """Effective policy (defaults when nothing is configured)."""
        return self._policy_resolver.for_plugin(plugin_id)

    def policy_is_configured(self, plugin_id: str) -> bool:
        """Whether an explicit per-plugin override exists."""
        return self._policy_resolver.configured(plugin_id)

    def status(self, plugin_id: str) -> HealthStatus:
        """Current health level of one plugin (``healthy`` by default)."""
        with self._lock:
            return self._status.get(plugin_id, HealthStatus.HEALTHY)

    def cause(self, plugin_id: str) -> str | None:
        """Readable cause of the current health level, if any."""
        with self._lock:
            return self._cause.get(plugin_id)

    def consecutive_failures(self, plugin_id: str) -> int:
        """Current consecutive-failure counter (reset on success)."""
        with self._lock:
            return self._consecutive.get(plugin_id, 0)

    def restart_attempts(self, plugin_id: str) -> int:
        """Current restart attempt count (drives the backoff, MON-004)."""
        with self._lock:
            return self._restart_attempts.get(plugin_id, 0)

    def snapshot(self, plugin_id: str) -> PluginHealthSnapshot:
        """Read-only health view of one plugin (API projection, 16 §7)."""
        with self._lock:
            declared = self._declared.get(plugin_id)
            return PluginHealthSnapshot(
                plugin_id=plugin_id,
                status=self._status.get(plugin_id, HealthStatus.HEALTHY),
                cause=self._cause.get(plugin_id),
                consecutive_failures=self._consecutive.get(plugin_id, 0),
                restart_attempts=self._restart_attempts.get(plugin_id, 0),
                declared_status=declared[0] if declared else None,
                declared_message=declared[1] if declared else None,
                last_heartbeat=self._last_heartbeat.get(plugin_id),
                last_check=self._last_check.get(plugin_id),
            )

    def limits(self) -> HealthLimits:
        """Documented in-process limits (MON-005, ARCH-007)."""
        return HealthLimits()

    def global_summary(self) -> dict[str, Any]:
        """Aggregated health summary for ``GET /api/core/health``."""
        with self._lock:
            statuses = list(self._status.values())
        return {
            "plugins_tracked": len(statuses),
            "healthy": sum(1 for status in statuses if status is HealthStatus.HEALTHY),
            "degraded": sum(1 for status in statuses if status is HealthStatus.DEGRADED),
            "failed": sum(1 for status in statuses if status is HealthStatus.FAILED),
            "incidents_total": self._store.count(),
            "limits": self.limits(),
        }

    def history(self, plugin_id: str, *, limit: int = 20) -> list[HealthIncident]:
        """Bounded persistent history of one plugin, newest first."""
        return self._store.list_for_plugin(plugin_id, limit=limit)

    def incidents_total(self, plugin_id: str | None = None) -> int:
        """Total incidents in the persistent history."""
        return self._store.count(plugin_id)

    def list_incidents(
        self,
        *,
        plugin_id: str | None = None,
        severity: str | None = None,
        since: str | None = None,
        limit: int = 200,
    ) -> list[HealthIncident]:
        """Newest-first incidents across plugins (monitoring UI, 10-02)."""
        return self._store.list_incidents(
            plugin_id=plugin_id, severity=severity, since=since, limit=limit
        )

    def count_incidents(
        self,
        *,
        plugin_id: str | None = None,
        severity: str | None = None,
        since: str | None = None,
    ) -> int:
        """Number of incidents matching the monitoring filters (10-02)."""
        return self._store.count_incidents(plugin_id=plugin_id, severity=severity, since=since)

    # -------------------------------------------- observation inputs --------

    def record_activity(self, plugin_id: str) -> None:
        """Signal SDK activity on a plugin: an implicit heartbeat (DEC-P11).

        Non-plugin principals (``core``, ``http-client:*``) are ignored.
        """
        resolved = _plugin_id_of(plugin_id)
        if resolved is None:
            return
        self._beat(resolved)

    def record_heartbeat(self, plugin_id: str) -> None:
        """Explicit heartbeat (subprocess ``health/heartbeat`` or a test)."""
        self._beat(plugin_id)

    def _beat(self, plugin_id: str) -> None:
        with self._lock:
            self._last_heartbeat[plugin_id] = self._clock()
            self._heartbeat_watched.add(plugin_id)
            self._last_active_plugin = plugin_id

    def record_handler_failure(
        self, plugin_id: str, *, timeout: bool, cause_type: str | None = None
    ) -> None:
        """Record a capability-handler failure surfaced by the proxy guard
        (GLOB-003): a timeout is MON-006, anything else a structured error."""
        resolved = _plugin_id_of(plugin_id)
        if resolved is None:
            return
        kind = IncidentKind.HANDLER_TIMEOUT if timeout else IncidentKind.HANDLER_EXCEPTION
        message = (
            f"The handler of plugin {resolved!r} timed out (MON-006)"
            if timeout
            else f"The handler of plugin {resolved!r} raised {cause_type or 'an exception'}"
        )
        self.record_failure(
            resolved,
            kind,
            message,
            details={"timeout": timeout, "error_type": cause_type},
        )

    def record_failure(
        self,
        plugin_id: str,
        kind: IncidentKind,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
        invocation_id: str | None = None,
    ) -> None:
        """Queue one detection (thread-safe: callable from a worker thread)."""
        observation = _Observation(
            plugin_id=plugin_id,
            kind=kind,
            message=_sanitize(message),
            details=_sanitize_details(details),
            invocation_id=invocation_id,
        )
        with self._lock:
            self._pending.append(observation)
        self._wake_scheduler()

    def record_declared_health(
        self,
        plugin_id: str,
        status: str,
        *,
        message: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> None:
        """Observe a voluntary ``set_health`` report (arch. 16 §3).

        The declared health is **added** to the observed one (stored and
        returned by the API), never substituted: a ``degraded``/``unhealthy``
        declaration raises an incident with its cause; a ``healthy`` one
        clears the declaration.
        """
        self._observe_declared(plugin_id, status, message, details)

    def record_abandoned_thread(self, plugin_id: str, *, operation: str = "handler") -> None:
        """Journalise an abandoned sync thread after a timeout (MON-006).

        In-process a timed-out sync computation keeps its thread: the
        accumulation is a process degradation signal, never a recovery.
        """
        with self._lock:
            self._abandoned_threads += 1
            count = self._abandoned_threads
        self.record_failure(
            plugin_id,
            IncidentKind.HANDLER_TIMEOUT,
            f"Sync {operation} of plugin {plugin_id!r} was abandoned after a timeout "
            f"(the thread cannot be reclaimed in-process, MON-006); "
            f"{count} abandoned thread(s) accumulated",
            details={"abandoned_threads": count, "operation": operation},
        )

    # ------------------------------------------------------- scheduler ------

    async def run_once(self) -> None:
        """One full supervision tick (the scheduler body, also a diagnostic).

        Drains the queued detections, measures the loop lag against the
        planned tick, runs the periodic checks and processes the pending
        restarts/disables. Never raises on a plugin fault: a failing
        ``health_check`` becomes an incident, not a monitor crash.
        """
        self._measure_loop_lag()
        # Checks first so the incidents they detect are processed in the same
        # tick (the queue is drained once, after every detection source).
        await self._run_checks()
        await self._drain_pending()
        await self._process_restarts()
        await self._process_disables()

    async def _run_scheduler(self) -> None:
        while not self._stopping:
            try:
                assert self._wake is not None
                await asyncio.wait_for(self._wake.wait(), timeout=self._interval)
            except TimeoutError:
                pass
            except asyncio.CancelledError:
                raise
            if self._wake is not None:
                self._wake.clear()
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:  # pragma: no cover - a tick must never kill the monitor
                logger.exception("HealthMonitor tick failed")

    def _wake_scheduler(self) -> None:
        loop = self._loop
        wake = self._wake
        if loop is None or wake is None or loop.is_closed():
            return
        with contextlib.suppress(RuntimeError):  # loop closed concurrently
            loop.call_soon_threadsafe(wake.set)

    def _measure_loop_lag(self) -> None:
        """Compare the planned tick with the real execution time (16 §2)."""
        now = self._clock()
        if self._next_tick is None:
            self._next_tick = now + self._interval
            return
        lag = now - self._next_tick
        self._next_tick = now + self._interval
        if lag <= self._loop_lag_threshold:
            return
        suspect = self._last_active_plugin
        if suspect is not None:
            cause = (
                f"Asyncio loop lag of {lag:.2f}s detected; suspect plugin "
                f"{suspect!r} (last active handler) — correlation only, "
                "not a certainty (DEC-P11, arch. 16 §2)"
            )
            plugin_id = suspect
            details = {"lag_seconds": round(lag, 3), "suspect": suspect}
        else:
            cause = f"Asyncio loop lag of {lag:.2f}s detected; no suspect could be correlated"
            plugin_id = "core"
            details = {"lag_seconds": round(lag, 3)}
        self.record_failure(plugin_id, IncidentKind.LOOP_LAG, cause, details=details)

    # --------------------------------------------------------- detection ----

    async def _drain_pending(self) -> None:
        while True:
            with self._lock:
                if not self._pending:
                    return
                observation = self._pending.popleft()
            await self._handle_incident(observation)

    async def _run_checks(self) -> None:
        """Periodic checks of every active plugin (16 §2/§3)."""
        now = self._clock()
        for summary in self._plugin_registry.list_summaries():
            if summary.state not in {PluginState.ACTIVE, PluginState.PAUSED, PluginState.DEGRADED}:
                continue
            plugin_id = summary.plugin_id
            self._check_declared_health(plugin_id)
            self._check_heartbeat(plugin_id, now)
            await self._check_health_probe(plugin_id, now)

    def _check_declared_health(self, plugin_id: str) -> None:
        """Poll the activation inventory: declared health is added, never
        substituted (arch. 16 §3, 07 §4)."""
        snapshot = self._lifecycle.health_inventory_snapshot(plugin_id)
        health = snapshot.get("health") if snapshot else None
        if not isinstance(health, Mapping):
            return
        self._observe_declared(
            plugin_id,
            str(health.get("status", "")),
            str(health.get("message", "")),
            health.get("details") if isinstance(health.get("details"), Mapping) else None,
        )

    def _observe_declared(
        self,
        plugin_id: str,
        status: str,
        message: str,
        details: Mapping[str, Any] | None,
    ) -> None:
        status = status.strip().lower()
        if status not in {"healthy", "degraded", "unhealthy"}:
            return
        with self._lock:
            previous = self._declared.get(plugin_id)
            self._declared[plugin_id] = (status, message)
        if status == "healthy":
            return
        if previous is not None and previous[0] == status and previous[1] == message:
            return
        kind = (
            IncidentKind.DECLARED_UNHEALTHY
            if status == "unhealthy"
            else IncidentKind.DECLARED_DEGRADED
        )
        cause = message or f"Plugin {plugin_id!r} declared itself {status!r}"
        self.record_failure(
            plugin_id,
            kind,
            cause,
            details={"declared_status": status, **dict(details or {})},
        )

    def _check_heartbeat(self, plugin_id: str, now: float) -> None:
        with self._lock:
            if plugin_id not in self._heartbeat_watched:
                return
            last = self._last_heartbeat.get(plugin_id)
            if last is None:
                return
            policy = self._policy_resolver.for_plugin(plugin_id)
            window = policy.heartbeat_interval * (policy.miss_tolerance + 1)
            if now - last <= window:
                return
            # One incident per silence: the next heartbeat re-arms the watch.
            self._heartbeat_watched.discard(plugin_id)
            self._last_heartbeat[plugin_id] = now
        self.record_failure(
            plugin_id,
            IncidentKind.HEARTBEAT_MISSING,
            f"No heartbeat from plugin {plugin_id!r} for more than "
            f"{window:.1f}s ({policy.miss_tolerance} missed interval(s))",
            details={"since_seconds": round(now - last, 3)},
        )

    async def _check_health_probe(self, plugin_id: str, now: float) -> None:
        policy = self._policy_resolver.for_plugin(plugin_id)
        with self._lock:
            last = self._last_check.get(plugin_id)
        if last is not None and now - last < policy.check_interval:
            return
        loaded = self._loader.get_loaded(plugin_id)
        instance = getattr(loaded, "instance", None) if loaded is not None else None
        probe = getattr(instance, "health_check", None)
        if probe is None:
            return
        with self._lock:
            self._last_check[plugin_id] = now
        try:
            report = await self._probe(probe)
        except TimeoutError:
            self.record_failure(
                plugin_id,
                IncidentKind.HEALTH_CHECK_TIMEOUT,
                f"health_check() of plugin {plugin_id!r} exceeded "
                f"{self._check_timeout:.1f}s (MON-006)",
                details={"timeout_seconds": self._check_timeout},
            )
            return
        except Exception as error:
            self.record_failure(
                plugin_id,
                IncidentKind.HEALTH_CHECK_ERROR,
                f"health_check() of plugin {plugin_id!r} raised "
                f"{type(error).__name__}: {_sanitize(str(error))}",
                details={"error_type": type(error).__name__},
            )
            return
        self.record_heartbeat(plugin_id)
        status = getattr(report, "status", None) if report is not None else None
        if status is not None:
            self._observe_declared(
                plugin_id,
                str(status),
                str(getattr(report, "message", "") or ""),
                getattr(report, "details", None),
            )

    async def _probe(self, probe: Callable[[], Any]) -> Any:
        """Run one ``health_check`` under the configured timeout.

        A sync probe runs off the loop (DEC-P02) so a slow check never blocks
        the scheduler; an async one is awaited under the same timeout.
        """
        if asyncio.iscoroutinefunction(probe):
            return await asyncio.wait_for(probe(), self._check_timeout)
        return await asyncio.wait_for(asyncio.to_thread(probe), self._check_timeout)

    # --------------------------------------------------- incident machine ---

    async def _handle_incident(self, observation: _Observation) -> None:
        plugin_id = observation.plugin_id
        policy = self._policy_resolver.for_plugin(plugin_id)
        severity = severity_of(observation.kind)
        with self._lock:
            previous = self._status.get(plugin_id, HealthStatus.HEALTHY)
            count = self._consecutive.get(plugin_id, 0) + 1
            self._consecutive[plugin_id] = count
            status = (
                HealthStatus.FAILED
                if severity == "failure" or count >= policy.max_consecutive_failures
                else HealthStatus.DEGRADED
            )
            self._status[plugin_id] = status
            self._cause[plugin_id] = observation.message
        incident = HealthIncident(
            incident_id=new_incident_id(),
            plugin_id=plugin_id,
            timestamp=utc_now_iso(),
            kind=observation.kind,
            severity=severity,
            message=observation.message,
            details=dict(observation.details),
            invocation_id=observation.invocation_id,
            action=None,
            result="recorded",
            consecutive_failures=count,
        )
        self._persist(incident)
        self._publish_health_changed(plugin_id, previous, status, incident, count)
        logger.warning(
            "Health incident %s on plugin %r (%s, consecutive=%d): %s",
            incident.incident_id,
            plugin_id,
            observation.kind.value,
            count,
            observation.message,
        )
        if observation.kind not in _INTERNAL_KINDS:
            self._notify_incident(incident, status)

        if count >= policy.max_consecutive_failures:
            result = await self._request_disable(
                plugin_id,
                reason=(
                    f"Automatic disable after {count} consecutive failure(s) "
                    f"(policy max_consecutive_failures={policy.max_consecutive_failures}): "
                    f"{observation.message}"
                ),
            )
            self._store_update(incident.incident_id, action="disable", result=result)
            return

        action = policy.on_failure if severity == "failure" else policy.on_degraded
        if action is HealthAction.ALERT:
            self._store_update(incident.incident_id, action="alert", result="degradation followed")
        elif action is HealthAction.RESTART:
            delay = self._schedule_restart(plugin_id, policy)
            if delay is None:
                self._store_update(
                    incident.incident_id,
                    action="alert",
                    result="restart backoff cap reached: alert instead of a restart loop (MON-004)",
                )
                self._notify_backoff_cap(plugin_id, policy)
            else:
                self._store_update(
                    incident.incident_id,
                    action="restart",
                    result=f"restart scheduled in {delay:.1f}s",
                )
        elif action is HealthAction.DISABLE:
            result = await self._request_disable(plugin_id, reason=observation.message)
            self._store_update(incident.incident_id, action="disable", result=result)

    # ---------------------------------------------------------- restart -----

    def _schedule_restart(self, plugin_id: str, policy: HealthPolicy) -> float | None:
        with self._lock:
            attempts = self._restart_attempts.get(plugin_id, 0)
            delay = policy.restart_delay(attempts)
            if delay is None:
                return None
            self._restart_attempts[plugin_id] = attempts + 1
            self._next_restart[plugin_id] = self._clock() + delay
            self._pending_restart.add(plugin_id)
        return delay

    async def _process_restarts(self) -> None:
        """Run the due restarts, deferring while a transition is in progress
        (MON-002: never superposed on the LifecycleManager's transition)."""
        for plugin_id in list(self._pending_restart):
            if plugin_id in self._restart_in_progress:
                continue
            if self._clock() < self._next_restart.get(plugin_id, 0.0):
                continue
            if self._lifecycle.is_transition_in_progress(plugin_id):
                logger.info(
                    "Restart of %r deferred: a lifecycle transition is in progress (MON-002)",
                    plugin_id,
                )
                continue
            self._restart_in_progress.add(plugin_id)
            try:
                await self._perform_restart(plugin_id)
            finally:
                self._restart_in_progress.discard(plugin_id)

    async def _perform_restart(self, plugin_id: str) -> None:
        record = self._plugin_registry.get(plugin_id)
        if record is None:
            self._pending_restart.discard(plugin_id)
            return
        state = record.state
        if state is PluginState.DISABLED or (
            state is PluginState.INSTALLED and plugin_id not in self._restart_retry_start
        ):
            # Defined behaviour: nothing to restart, no exception (the incident
            # stays recorded and the policy result is explicit).
            self._pending_restart.discard(plugin_id)
            with self._lock:
                self._restart_attempts[plugin_id] = 0
            await self._record_internal(
                plugin_id,
                IncidentKind.RESTART_SKIPPED,
                f"Restart requested while plugin {plugin_id!r} is not running "
                f"(state {state.value!r}): no transition requested",
            )
            return
        if state in TRANSIENT_STATES:
            return  # deferred by _process_restarts
        try:
            if state is PluginState.FAILED:
                await self._transition(plugin_id, PluginState.INSTALLED)  # reset
            elif state in {PluginState.ACTIVE, PluginState.PAUSED, PluginState.DEGRADED}:
                await self._transition(plugin_id, PluginState.INSTALLED)  # stop forced
            elif state is PluginState.INSTALLED:
                # A previous restart failed at Start: retry the start (the
                # counter and the backoff already account for it).
                pass
            else:
                self._pending_restart.discard(plugin_id)
                await self._record_internal(
                    plugin_id,
                    IncidentKind.RESTART_SKIPPED,
                    f"Restart impossible from state {state.value!r}",
                )
                return
            await self._transition(plugin_id, PluginState.ACTIVE)  # start
        except TransitionInProgressError:
            return  # MON-002: keep pending, retried on the next tick
        except (LifecycleTransitionFailed, IllegalTransitionError) as error:
            # A failed restart counts as a new consecutive failure: the
            # backoff applies and the counter may reach the auto-disable.
            record = self._plugin_registry.get(plugin_id)
            if record is not None and record.state is PluginState.INSTALLED:
                # Start failed: retry the Start on the next attempt.
                self._restart_retry_start.add(plugin_id)
            await self._handle_incident(
                _Observation(
                    plugin_id=plugin_id,
                    kind=IncidentKind.LIFECYCLE_OPERATION_FAILED,
                    message=_sanitize(
                        f"Health-driven restart failed: {type(error).__name__}: {error}"
                    ),
                    details={"error_type": type(error).__name__},
                )
            )
            return
        self._pending_restart.discard(plugin_id)
        self._restart_retry_start.discard(plugin_id)
        self._reset_counters(plugin_id)
        logger.info("Health-driven restart of %r succeeded (stop forced + start)", plugin_id)

    async def _transition(self, plugin_id: str, target: PluginState) -> PluginState:
        handle = self._lifecycle.request_transition(plugin_id, target)
        # Shield the lifecycle-owned task: a cancelled monitor must never
        # cancel a transition the LifecycleManager owns (LC-001/LC-002).
        return await asyncio.shield(handle.task)

    # ---------------------------------------------------------- disable -----

    async def _request_disable(self, plugin_id: str, *, reason: str) -> str:
        record = self._plugin_registry.get(plugin_id)
        if record is None:
            return "unknown plugin"
        state = record.state
        if state is PluginState.DISABLED:
            self._notify_disable(plugin_id, reason, already=True)
            return "already disabled"
        if state in TRANSIENT_STATES:
            self._pending_disable.add(plugin_id)
            return "deferred (transition in progress)"
        try:
            await self._transition(plugin_id, PluginState.DISABLED)
        except TransitionInProgressError:
            self._pending_disable.add(plugin_id)
            return "deferred (transition in progress)"
        except Exception as error:
            result = f"failed: {type(error).__name__}"
            logger.error("Automatic disable of %r failed: %s", plugin_id, error)
            self._notify_disable(plugin_id, reason, failed=result)
            return result
        with self._lock:
            self._status[plugin_id] = HealthStatus.FAILED
            self._cause[plugin_id] = reason
        self._notify_disable(plugin_id, reason)
        self._publish_health_changed(
            plugin_id,
            HealthStatus.FAILED,
            HealthStatus.FAILED,
            None,
            self.consecutive_failures(plugin_id),
        )
        return "disabled"

    async def _process_disables(self) -> None:
        for plugin_id in list(self._pending_disable):
            if self._lifecycle.is_transition_in_progress(plugin_id):
                continue
            self._pending_disable.discard(plugin_id)
            result = await self._request_disable(
                plugin_id, reason=self.cause(plugin_id) or "automatic disable"
            )
            if result.startswith("deferred"):
                self._pending_disable.add(plugin_id)

    # ------------------------------------------------------- event inputs ---

    async def _on_state_changed(self, event: OrbitEvent) -> None:
        data = event.data
        plugin_id = str(data.get("plugin_id", ""))
        new_state = str(data.get("new_state", ""))
        if new_state == PluginState.ACTIVE.value:
            self._reset_counters(plugin_id)
        elif new_state == PluginState.DISABLED.value:
            logger.info("Plugin %r disabled (health state kept for diagnosis)", plugin_id)

    async def _on_process_killed(self, event: OrbitEvent) -> None:
        data = event.data
        plugin_id = str(data.get("plugin_id", ""))
        details = dict(data.get("details") or {})
        details.update(
            {
                "exit_code": data.get("exit_code"),
                "signal": data.get("signal"),
                "reason": data.get("reason"),
                "pid": data.get("pid"),
            }
        )
        self.record_failure(
            plugin_id,
            IncidentKind.PROCESS_KILLED,
            f"Subprocess of plugin {plugin_id!r} exited unexpectedly "
            f"({data.get('reason', 'unknown')}, pid={data.get('pid')})",
            details=details,
        )

    def _reset_counters(self, plugin_id: str) -> None:
        with self._lock:
            self._consecutive[plugin_id] = 0
            self._restart_attempts[plugin_id] = 0
            self._next_restart.pop(plugin_id, None)
            self._pending_restart.discard(plugin_id)
            self._restart_retry_start.discard(plugin_id)
            if self._status.get(plugin_id) in {HealthStatus.DEGRADED, HealthStatus.FAILED}:
                self._status[plugin_id] = HealthStatus.HEALTHY
                self._cause[plugin_id] = None

    # ------------------------------------------------------------ record ----

    async def _record_internal(self, plugin_id: str, kind: IncidentKind, message: str) -> None:
        """Record a monitor-owned incident without policy escalation."""
        incident = HealthIncident(
            incident_id=new_incident_id(),
            plugin_id=plugin_id,
            timestamp=utc_now_iso(),
            kind=kind,
            severity=severity_of(kind),
            message=message,
            details={},
            invocation_id=None,
            action="alert",
            result="recorded",
            consecutive_failures=self.consecutive_failures(plugin_id),
        )
        self._persist(incident)

    def _persist(self, incident: HealthIncident) -> None:
        try:
            self._store.insert(incident, limit=self._history_limit)
        except Exception:  # pragma: no cover - persistence is best-effort
            logger.exception("Cannot persist health incident %s", incident.incident_id)

    def _store_update(self, incident_id: str, *, action: str, result: str) -> None:
        try:
            self._store.update_action(incident_id, action=action, result=result)
        except Exception:  # pragma: no cover - persistence is best-effort
            logger.exception("Cannot update health incident %s", incident_id)

    # --------------------------------------------------------- publishing ---

    def _publish_health_changed(
        self,
        plugin_id: str,
        previous: HealthStatus,
        status: HealthStatus,
        incident: HealthIncident | None,
        consecutive: int,
    ) -> None:
        payload = {
            "plugin_id": plugin_id,
            "status": status.value,
            "previous_status": previous.value,
            "cause": incident.message if incident is not None else self.cause(plugin_id),
            "incident_id": incident.incident_id if incident is not None else None,
            "consecutive_failures": consecutive,
        }
        try:
            self._event_bus.publish(
                f"plugin.{plugin_id}.health.changed", payload, producer=self._producer
            )
        except EventBusNotRunningError:  # pragma: no cover - best-effort bus
            logger.debug("EventBus not running: health change of %r not published", plugin_id)

    def _notify_incident(self, incident: HealthIncident, status: HealthStatus) -> None:
        level = (
            NotificationLevel.ERROR if status is HealthStatus.FAILED else NotificationLevel.WARNING
        )
        self._notify(
            title=f"Plugin {incident.plugin_id} health incident",
            body=incident.message,
            level=level,
            priority=NotificationPriority.NORMAL,
        )

    def _notify_disable(
        self, plugin_id: str, reason: str, *, already: bool = False, failed: str | None = None
    ) -> None:
        if failed is not None:
            body = f"The automatic disable of plugin {plugin_id} failed ({failed}): {reason}"
            level = NotificationLevel.ERROR
        elif already:
            body = f"Plugin {plugin_id} is already disabled: {reason}"
            level = NotificationLevel.WARNING
        else:
            body = (
                f"Plugin {plugin_id} was automatically disabled after repeated failures. "
                f"It stays visible and can be re-activated manually after a policy review. "
                f"Cause: {reason}"
            )
            level = NotificationLevel.ERROR
        self._notify(
            title=f"Plugin {plugin_id} automatically disabled",
            body=body,
            level=level,
            priority=NotificationPriority.CRITICAL,
        )

    def _notify_backoff_cap(self, plugin_id: str, policy: HealthPolicy) -> None:
        self._notify(
            title=f"Plugin {plugin_id}: restart backoff cap reached",
            body=(
                f"The exponential backoff reached its cap ({policy.restart_backoff_max:.1f}s): "
                "no further automatic restart is attempted (MON-004); an operator decision "
                "is required."
            ),
            level=NotificationLevel.ERROR,
            priority=NotificationPriority.CRITICAL,
        )

    def _notify(
        self,
        *,
        title: str,
        body: str,
        level: NotificationLevel,
        priority: NotificationPriority,
    ) -> None:
        center = self._notification_center
        if center is None:
            return
        try:
            center.emit(
                # The NotificationCenter only accepts the canonical origins
                # (``core`` or ``plugin:<id>``, CUI-1301): a dotted producer
                # name like ``core.health`` is refused before any write.
                source="core",
                title=title,
                body=body,
                level=level,
                priority=priority,
            )
        except Exception:  # pragma: no cover - notification is best-effort
            logger.exception("Cannot emit the health notification %r", title)


def _plugin_id_of(principal: str) -> str | None:
    """Extract the plugin id of a verified principal (``plugin:<id>``)."""
    if principal.startswith("plugin:"):
        candidate = principal.removeprefix("plugin:").strip()
        return candidate or None
    return None


def _sanitize(message: str) -> str:
    """Collapse whitespace and bound the message (no stack, ERR-003)."""
    return " ".join(str(message).split())[:1000]


def _sanitize_details(details: Mapping[str, Any] | None) -> dict[str, Any]:
    """Keep only JSON-ready scalar observations (never a traceback object)."""
    if not details:
        return {}
    clean: dict[str, Any] = {}
    for key, value in details.items():
        if isinstance(value, (str, int, float, bool)) or value is None:
            clean[str(key)] = value
        elif isinstance(value, (list, tuple)):
            clean[str(key)] = [item for item in value if isinstance(item, (str, int, float, bool))]
        elif isinstance(value, Mapping):
            clean[str(key)] = {
                str(k): v
                for k, v in value.items()
                if isinstance(v, (str, int, float, bool)) or v is None
            }
    return clean
