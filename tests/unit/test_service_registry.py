"""Unit tests for the internal service registry (prompt 01-02).

Rules under test:
- registration order defines the start order; dependencies must be registered
  first (declared-dependency wiring, architecture 03 §8);
- stop runs in reverse order;
- access by type; a failing component is isolated (GLOB-004);
- each stop is bounded by a timeout, with a logged forced stop past it.
"""

from __future__ import annotations

import asyncio
import logging

import pytest

from orbit.core.services import (
    Service,
    ServiceNotFoundError,
    ServiceRegistrationError,
    ServiceRegistry,
    ServiceState,
)


class RecordingService(Service):
    """Test double recording start/stop calls, with configurable failures."""

    def __init__(
        self,
        name: str,
        dependencies: tuple[str, ...] = (),
        *,
        fail_on_start: bool = False,
        fail_on_stop: bool = False,
        stop_delay: float = 0.0,
        ignore_stop_cancellation: bool = False,
    ) -> None:
        super().__init__(name, dependencies)
        self.fail_on_start = fail_on_start
        self.fail_on_stop = fail_on_stop
        self.stop_delay = stop_delay
        self.ignore_stop_cancellation = ignore_stop_cancellation
        self.calls: list[str] = []

    async def start(self) -> None:
        if self.fail_on_start:
            msg = f"component {self.name} failed to start"
            raise RuntimeError(msg)
        self.calls.append("start")

    async def stop(self) -> None:
        if self.stop_delay > 0.0:
            inner = asyncio.sleep(self.stop_delay)
            if self.ignore_stop_cancellation:
                await asyncio.shield(inner)
            else:
                await inner
        if self.fail_on_stop:
            msg = f"component {self.name} failed to stop"
            raise RuntimeError(msg)
        self.calls.append("stop")


class TestRegistration:
    def test_register_and_list_names(self) -> None:
        registry = ServiceRegistry()
        registry.register(RecordingService("http-server"))
        registry.register(RecordingService("event-bus", ("http-server",)))

        assert registry.names == ("http-server", "event-bus")

    def test_duplicate_name_is_rejected(self) -> None:
        registry = ServiceRegistry()
        registry.register(RecordingService("http-server"))

        with pytest.raises(ServiceRegistrationError, match="already registered"):
            registry.register(RecordingService("http-server"))

    def test_missing_dependency_is_rejected(self) -> None:
        registry = ServiceRegistry()

        with pytest.raises(ServiceRegistrationError, match="not registered"):
            registry.register(RecordingService("event-bus", ("http-server",)))


class TestAccessByType:
    def test_get_by_type(self) -> None:
        registry = ServiceRegistry()
        server = RecordingService("http-server")
        registry.register(server)

        assert registry.get(RecordingService) is server

    def test_get_unknown_type_raises(self) -> None:
        registry = ServiceRegistry()
        registry.register(RecordingService("http-server"))

        class OtherService(Service):
            async def start(self) -> None: ...

            async def stop(self) -> None: ...

        with pytest.raises(ServiceNotFoundError):
            registry.get(OtherService)


class TestLifecycle:
    async def test_start_runs_in_registration_order(self) -> None:
        registry = ServiceRegistry()
        first = RecordingService("http-server")
        second = RecordingService("event-bus", ("http-server",))
        registry.register(first)
        registry.register(second)

        failures = await registry.start_all()

        assert failures == []
        assert first.calls == ["start"]
        assert second.calls == ["start"]
        assert first.state is ServiceState.RUNNING
        assert second.state is ServiceState.RUNNING

    async def test_stop_runs_in_reverse_order(self) -> None:
        registry = ServiceRegistry()
        first = RecordingService("http-server")
        second = RecordingService("event-bus", ("http-server",))
        registry.register(first)
        registry.register(second)
        await registry.start_all()

        failures = await registry.stop_all(timeout=5.0)

        assert failures == []
        assert second.calls == ["start", "stop"]
        assert first.calls == ["start", "stop"]
        assert first.state is ServiceState.STOPPED
        assert second.state is ServiceState.STOPPED

    async def test_failing_start_does_not_block_other_components(self) -> None:
        registry = ServiceRegistry()
        failing = RecordingService("broken", fail_on_start=True)
        healthy = RecordingService("healthy", ("broken",))
        registry.register(failing)
        registry.register(healthy)

        failures = await registry.start_all()

        assert [name for name, _exc in failures] == ["broken"]
        assert failing.state is ServiceState.FAILED
        assert healthy.state is ServiceState.RUNNING
        assert healthy.calls == ["start"]

    async def test_stop_failure_is_reported_and_does_not_block_others(self) -> None:
        registry = ServiceRegistry()
        failing = RecordingService("broken", fail_on_stop=True)
        healthy = RecordingService("healthy", ("broken",))
        registry.register(failing)
        registry.register(healthy)
        await registry.start_all()

        failures = await registry.stop_all(timeout=5.0)

        assert failures[0][0] == "broken"
        assert healthy.calls == ["start", "stop"]
        assert healthy.state is ServiceState.STOPPED

    async def test_stop_timeout_forces_stop_and_continues(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        registry = ServiceRegistry()
        slow = RecordingService("slow", stop_delay=0.5, ignore_stop_cancellation=True)
        registry.register(slow)
        await registry.start_all()

        with caplog.at_level(logging.ERROR, logger="orbit.core.services"):
            failures = await registry.stop_all(timeout=0.05)

        assert failures == []
        assert slow.state is ServiceState.STOPPED
        assert any("forced stop" in record.message for record in caplog.records)

    async def test_service_that_never_started_is_stopped_anyway(self) -> None:
        registry = ServiceRegistry()
        service = RecordingService("http-server")
        registry.register(service)

        failures = await registry.stop_all(timeout=5.0)

        assert failures == []
        assert service.state is ServiceState.STOPPED

    def test_states_snapshot(self) -> None:
        registry = ServiceRegistry()
        registry.register(RecordingService("http-server"))

        assert registry.states() == {"http-server": "stopped"}

    def test_state_of_unknown_service_raises(self) -> None:
        registry = ServiceRegistry()

        with pytest.raises(ServiceNotFoundError):
            registry.state_of("nope")
