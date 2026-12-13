"""Integration tests of the HealthMonitor on real components (prompt 10-01
§8, arch. 16 §2/§3/§4/§9).

Scenarios: the complete reference path (timeout incident → restart = stop
forced + start observed through ``plugin.<id>.state.changed`` → respite),
the MON-002 deferral during a transition, the automatic disable after
``max_consecutive_failures`` (visible, notified, reversible), the exponential
capped backoff (MON-004), the six detection modes (heartbeat, health_check,
loop lag with a correlated suspect, declared health, subprocess exit) and the
"restart requested while stopped" defined behaviour.

The monitor is driven manually (``scheduler_enabled=False`` + ``run_once``)
with an injected monotonic clock: deterministic, no wall-clock waits.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import register_lifecycle_plugin
from orbit.core.health.model import HealthStatus, IncidentKind
from orbit.core.health.monitor import HealthMonitor
from orbit.core.health.policy import HealthAction, HealthPolicy
from orbit.core.plugins.registry.states import PluginState

pytestmark = pytest.mark.integration


class FakeClock:
    """Controllable monotonic clock."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FixedResolver:
    """Policy resolver returning one fixed policy (tests only)."""

    def __init__(self, policy: HealthPolicy) -> None:
        self._policy = policy

    def for_plugin(self, plugin_id: str) -> HealthPolicy:
        return self._policy

    def configured(self, plugin_id: str) -> bool:
        return True


class RecordingNotifications:
    """NotificationCenter look-alike recording the emitted notifications."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def emit(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)


def _policy(**overrides: Any) -> HealthPolicy:
    base: dict[str, Any] = {
        "restart_backoff": 0.0,
        "restart_backoff_max": 60.0,
        "max_consecutive_failures": 5,
        "on_failure": HealthAction.RESTART,
        "on_degraded": HealthAction.ALERT,
    }
    base.update(overrides)
    return HealthPolicy(**base)


async def _start_monitor(
    stack: Any,
    *,
    clock: FakeClock,
    policy: HealthPolicy,
    notifications: RecordingNotifications | None = None,
    history_limit: int = 100,
    check_timeout: float = 0.2,
    loop_lag_threshold: float = 100.0,
    scheduler_interval: float = 3600.0,
) -> HealthMonitor:
    monitor = HealthMonitor(
        plugin_registry=stack.registry,
        lifecycle=stack.manager,
        loader=stack.loader,
        event_bus=stack.bus,
        storage=stack.storage,
        notification_center=notifications,
        clock=clock,
        policy_resolver=FixedResolver(policy),
        scheduler_interval=scheduler_interval,
        check_timeout=check_timeout,
        loop_lag_threshold=loop_lag_threshold,
        history_limit=history_limit,
        scheduler_enabled=False,
    )
    await monitor.start()
    return monitor


async def _wait_for(predicate: Callable[[], bool], timeout: float = 3.0) -> None:
    import asyncio

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            msg = "condition not reached in time"
            raise AssertionError(msg)
        await asyncio.sleep(0.01)


def _collect(bus: Any, pattern: str) -> list[Any]:
    events: list[Any] = []
    bus.subscribe(pattern, lambda event: events.append(event), consumer="test-health")
    return events


async def _activate(stack: Any, plugin_id: str) -> None:
    await stack.manager.request_transition(plugin_id, PluginState.ACTIVE).result()


class TestReferenceScenario:
    async def test_timeout_restarts_then_respites(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        stack = await lifecycle_stack_factory()
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        monitor = await _start_monitor(stack, clock=clock, policy=_policy())
        await _activate(stack, "demo-plugin")
        state_events = _collect(stack.bus, "plugin.*.state.changed")
        health_events = _collect(stack.bus, "plugin.*.health.changed")
        state_events.clear()

        # A handler timeout is a failure incident.
        monitor.record_failure(
            "demo-plugin",
            IncidentKind.HANDLER_TIMEOUT,
            "handler exceeded its timeout",
            details={"timeout": True},
        )
        await monitor.run_once()
        await _wait_for(lambda: stack.registry.get("demo-plugin").state is PluginState.ACTIVE)

        # MON-001: restart is a real stop then start, observable on the bus.
        await _wait_for(
            lambda: bool(state_events) and state_events[-1].data["new_state"] == "active"
        )
        transitions = [event.data["new_state"] for event in state_events]
        assert transitions[0] == "stopping"
        assert "installed" in transitions
        assert transitions[-1] == "active"
        assert "loading" in transitions and "starting" in transitions
        # Respite: the counters are reset after the successful restart.
        assert monitor.status("demo-plugin") is HealthStatus.HEALTHY
        assert monitor.consecutive_failures("demo-plugin") == 0
        # The incident and its health change are recorded.
        assert monitor.incidents_total("demo-plugin") == 1
        incident = monitor.history("demo-plugin")[0]
        assert incident.kind is IncidentKind.HANDLER_TIMEOUT
        assert incident.action == "restart"
        assert health_events and health_events[0].data["status"] == "failed"
        assert health_events[0].data["consecutive_failures"] == 1

    async def test_restart_is_deferred_during_a_transition(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        stack = await lifecycle_stack_factory()
        entry = make_lifecycle_entry_source(pause="import asyncio\nawait asyncio.sleep(0.3)")
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin", entry=entry)
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        monitor = await _start_monitor(stack, clock=clock, policy=_policy())
        await _activate(stack, "demo-plugin")
        state_events = _collect(stack.bus, "plugin.*.state.changed")
        state_events.clear()

        # A slow Pause transition is in progress when the restart is decided.
        pause = stack.manager.request_transition("demo-plugin", PluginState.PAUSED)
        monitor.record_failure("demo-plugin", IncidentKind.HANDLER_TIMEOUT, "handler timeout")
        await monitor.run_once()
        await _wait_for(lambda: any(event.data["new_state"] == "pausing" for event in state_events))
        # No stop/start was superposed on the running Pause transition.
        assert [event.data["new_state"] for event in state_events] == ["pausing"]
        assert stack.registry.get("demo-plugin").state is PluginState.PAUSING

        await pause.result()
        await monitor.run_once()
        await _wait_for(lambda: stack.registry.get("demo-plugin").state is PluginState.ACTIVE)
        # Exactly one transition at a time: the restart only started after the
        # pause completed (MON-002/LC-001).
        assert monitor.restart_attempts("demo-plugin") == 0


class TestAutoDisable:
    async def test_repeated_failures_disable_visibly_and_reversibly(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        stack = await lifecycle_stack_factory()
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        notifications = RecordingNotifications()
        monitor = await _start_monitor(
            stack,
            clock=clock,
            policy=_policy(max_consecutive_failures=1),
            notifications=notifications,
        )
        await _activate(stack, "demo-plugin")
        health_events = _collect(stack.bus, "plugin.*.health.changed")

        monitor.record_failure(
            "demo-plugin", IncidentKind.PROCESS_KILLED, "subprocess exited (signal 9)"
        )
        await monitor.run_once()

        # MON-003: the automatic disable is a persisted, visible Disabled state.
        assert stack.registry.get("demo-plugin").state is PluginState.DISABLED
        assert monitor.snapshot("demo-plugin").cause is not None
        assert notifications.calls, "the user must be notified of the auto-disable"
        assert notifications.calls[-1]["priority"].value == "critical"
        # CUI-1301: the source is the canonical Core origin, never a dotted
        # producer name (``core.health`` was refused by the real center).
        assert notifications.calls[-1]["source"] == "core"
        assert health_events and health_events[-1].data["status"] == "failed"

        # ... and reversible: the administrator can activate it again.
        await _activate(stack, "demo-plugin")
        assert stack.registry.get("demo-plugin").state is PluginState.ACTIVE


class TestBackoff:
    async def test_backoff_is_exponential_and_capped_then_alerts(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        stack = await lifecycle_stack_factory()
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        monitor = await _start_monitor(
            stack,
            clock=clock,
            policy=_policy(
                restart_backoff=1.0,
                restart_backoff_max=1.0,
                max_consecutive_failures=100,
            ),
        )
        await _activate(stack, "demo-plugin")

        # First failure: a restart is scheduled with the base delay.
        monitor.record_failure("demo-plugin", IncidentKind.HANDLER_TIMEOUT, "timeout 1")
        await monitor.run_once()
        assert monitor.history("demo-plugin")[0].result is not None
        assert "restart scheduled" in (monitor.history("demo-plugin")[0].result or "")
        assert monitor.restart_attempts("demo-plugin") == 1

        # The pending restart is not due yet: a second failure exceeds the cap.
        monitor.record_failure("demo-plugin", IncidentKind.HANDLER_TIMEOUT, "timeout 2")
        await monitor.run_once()
        latest = monitor.history("demo-plugin")[0]
        assert latest.action == "alert"
        assert "backoff cap" in (latest.result or "")
        # No new restart attempt was scheduled (MON-004: alert, not a loop).
        assert monitor.restart_attempts("demo-plugin") == 1


class TestDetections:
    async def test_heartbeat_missing_after_miss_tolerance(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        stack = await lifecycle_stack_factory()
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        monitor = await _start_monitor(
            stack,
            clock=clock,
            policy=_policy(heartbeat_interval=1.0, miss_tolerance=1),
        )
        await _activate(stack, "demo-plugin")
        monitor.record_heartbeat("demo-plugin")
        clock.advance(3.0)  # > 1.0 * (1 + 1)
        await monitor.run_once()

        incident = monitor.history("demo-plugin")[0]
        assert incident.kind is IncidentKind.HEARTBEAT_MISSING
        assert monitor.status("demo-plugin") is HealthStatus.DEGRADED

    async def test_health_check_exception_is_an_incident_not_a_crash(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        stack = await lifecycle_stack_factory()
        entry = make_lifecycle_entry_source()
        # Inject health_check as a top-level method of the generated class.
        entry = entry.replace(
            "    async def on_pause(self, ctx):",
            '    def health_check(self):\n        raise RuntimeError("probe down")\n\n'
            "    async def on_pause(self, ctx):",
        )
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin", entry=entry)
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        monitor = await _start_monitor(
            stack,
            clock=clock,
            policy=_policy(check_interval=0.0, on_failure=HealthAction.ALERT),
        )
        await _activate(stack, "demo-plugin")
        await monitor.run_once()

        incident = monitor.history("demo-plugin")[0]
        assert incident.kind is IncidentKind.HEALTH_CHECK_ERROR
        assert incident.details["error_type"] == "RuntimeError"
        # The monitor itself is still alive and the next tick works.
        await monitor.run_once()

    async def test_loop_lag_names_a_correlated_suspect(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        stack = await lifecycle_stack_factory()
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        monitor = await _start_monitor(
            stack,
            clock=clock,
            policy=_policy(),
            loop_lag_threshold=1.0,
            scheduler_interval=0.5,
        )
        await _activate(stack, "demo-plugin")
        monitor.record_activity("plugin:demo-plugin")
        await monitor.run_once()  # arms the next tick
        clock.advance(5.0)
        await monitor.run_once()

        incident = monitor.history("demo-plugin")[0]
        assert incident.kind is IncidentKind.LOOP_LAG
        assert incident.details["suspect"] == "demo-plugin"
        assert "suspect" in incident.message

    async def test_declared_degraded_health_is_visible(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
        make_lifecycle_entry_source: Callable[..., str],
    ) -> None:
        stack = await lifecycle_stack_factory()
        entry = make_lifecycle_entry_source(
            start='ctx.lifecycle.set_health("degraded", message="slow upstream")'
        )
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin", entry=entry)
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        monitor = await _start_monitor(stack, clock=clock, policy=_policy())
        await _activate(stack, "demo-plugin")
        await monitor.run_once()

        snapshot = monitor.snapshot("demo-plugin")
        assert snapshot.declared_status == "degraded"
        assert snapshot.declared_message == "slow upstream"
        assert snapshot.status is HealthStatus.DEGRADED
        assert monitor.history("demo-plugin")[0].kind is IncidentKind.DECLARED_DEGRADED

    async def test_process_exit_is_detected_from_the_runtime_event(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        stack = await lifecycle_stack_factory()
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        monitor = await _start_monitor(stack, clock=clock, policy=_policy())
        await _activate(stack, "demo-plugin")

        producer = stack.bus.create_producer("runtime-manager")
        stack.bus.publish(
            "plugin.demo-plugin.process_killed",
            {
                "plugin_id": "demo-plugin",
                "pid": 4242,
                "exit_code": None,
                "signal": 9,
                "reason": "signal",
                "graceful": False,
                "details": {"exit_code": None, "signal": 9},
            },
            producer=producer,
        )
        await _wait_for(lambda: monitor._pending)
        await monitor.run_once()

        incident = monitor.history("demo-plugin")[0]
        assert incident.kind is IncidentKind.PROCESS_KILLED
        assert incident.details["signal"] == 9


class TestDefinedEdgeCases:
    async def test_restart_on_a_stopped_plugin_is_defined(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        stack = await lifecycle_stack_factory()
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        monitor = await _start_monitor(stack, clock=clock, policy=_policy())
        # The plugin is Installed (never activated): a restart is requested.
        monitor.record_failure("demo-plugin", IncidentKind.HANDLER_TIMEOUT, "timeout while stopped")
        await monitor.run_once()  # must not raise

        assert stack.registry.get("demo-plugin").state is PluginState.INSTALLED
        kinds = [incident.kind for incident in monitor.history("demo-plugin")]
        assert IncidentKind.RESTART_SKIPPED in kinds

    async def test_abandoned_sync_thread_is_a_journalised_degradation(
        self,
        lifecycle_stack_factory: Callable[..., Any],
        make_lifecycle_plugin: Callable[..., Path],
    ) -> None:
        stack = await lifecycle_stack_factory()
        folder = make_lifecycle_plugin(stack.plugins_dir, "demo-plugin")
        register_lifecycle_plugin(stack, folder, "demo-plugin")
        clock = FakeClock()
        monitor = await _start_monitor(
            stack, clock=clock, policy=_policy(on_failure=HealthAction.ALERT)
        )
        await _activate(stack, "demo-plugin")
        monitor.record_abandoned_thread("demo-plugin")
        await monitor.run_once()

        incident = monitor.history("demo-plugin")[0]
        assert incident.kind is IncidentKind.HANDLER_TIMEOUT
        assert incident.details["abandoned_threads"] == 1
        assert "MON-006" in incident.message

    async def test_history_is_bounded(self, lifecycle_stack_factory: Callable[..., Any]) -> None:
        stack = await lifecycle_stack_factory()
        clock = FakeClock()
        monitor = await _start_monitor(stack, clock=clock, policy=_policy(), history_limit=3)
        for index in range(6):
            monitor.record_failure(
                "core", IncidentKind.LOOP_LAG, f"lag {index}", details={"lag_seconds": index}
            )
        await monitor.run_once()
        assert monitor.incidents_total() == 3
