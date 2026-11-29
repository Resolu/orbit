"""Internal service registry for the Core component wiring (prompt 01-02).

The registry is the single place where Core components are registered in
dependency order, started on the unique Core asyncio loop (DEC-P02) and
stopped in reverse order with a per-component timeout. Future components
(EventBus, ConfigurationManager, StorageManager, plugin system, ...) will
register here in their own prompts; this module provides the wiring
mechanism only (CORE-001: one responsibility per component).
"""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from collections.abc import Sequence
from enum import StrEnum
from typing import TypeVar

logger = logging.getLogger("orbit.core.services")

_TService = TypeVar("_TService", bound="Service")


class ServiceState(StrEnum):
    """Lifecycle state of a registered component, as exposed by /api/core/health."""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"


class ServiceError(RuntimeError):
    """Base class for service-registry errors."""


class ServiceRegistrationError(ServiceError):
    """Raised when a component cannot be registered (duplicate, missing dependency)."""


class ServiceNotFoundError(ServiceError):
    """Raised when no registered component matches the request."""


class Service(ABC):
    """Base class of the Core components managed by the :class:`ServiceRegistry`.

    A component declares its dependencies by name (they must be registered
    first, which fixes a dependency-compatible start order) and implements
    async ``start``/``stop`` running on the single Core asyncio loop (DEC-P02).
    """

    def __init__(self, name: str, dependencies: Sequence[str] = ()) -> None:
        self._name = name
        self._dependencies = tuple(dependencies)
        self._state = ServiceState.STOPPED

    @property
    def name(self) -> str:
        return self._name

    @property
    def dependencies(self) -> tuple[str, ...]:
        return self._dependencies

    @property
    def state(self) -> ServiceState:
        return self._state

    @abstractmethod
    async def start(self) -> None:
        """Start the component. May raise; a failure is isolated by the registry."""

    @abstractmethod
    async def stop(self) -> None:
        """Stop the component. Must not raise for a never-started component."""

    def _set_state(self, state: ServiceState) -> None:
        self._state = state


def _consume_forced_stop_result(task: asyncio.Task[None]) -> None:
    """Consume the result of a forced-stop task without blocking the shutdown."""
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error("Forced-stop task raised after cancellation: %s", exc)


class ServiceRegistry:
    """Ordered container that wires the Core components together.

    Registration order defines the start order; stopping runs in reverse
    order. A component failure is isolated (GLOB-004): it never prevents the
    other components from starting, except when the caller decides otherwise
    (e.g. the blocking failure of the HTTP server itself).
    """

    def __init__(self) -> None:
        self._services: list[Service] = []
        self._by_name: dict[str, Service] = {}

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._by_name)

    def register(self, service: Service) -> None:
        """Register a component; its dependencies must already be registered.

        Raises:
            ServiceRegistrationError: On duplicate name or missing dependency.
        """
        if service.name in self._by_name:
            msg = f"A service named {service.name!r} is already registered"
            raise ServiceRegistrationError(msg)
        for dependency in service.dependencies:
            if dependency not in self._by_name:
                msg = (
                    f"Service {service.name!r} declares dependency {dependency!r}, "
                    "which is not registered yet"
                )
                raise ServiceRegistrationError(msg)
        self._services.append(service)
        self._by_name[service.name] = service

    def get(self, service_type: type[_TService]) -> _TService:
        """Return the registered component of the given type.

        Raises:
            ServiceNotFoundError: If no component matches.
        """
        for service in self._services:
            if isinstance(service, service_type):
                return service
        msg = f"No registered service of type {service_type.__name__}"
        raise ServiceNotFoundError(msg)

    def state_of(self, name: str) -> ServiceState:
        """Return the state of the component registered under ``name``.

        Raises:
            ServiceNotFoundError: If no component matches.
        """
        try:
            return self._by_name[name].state
        except KeyError:
            msg = f"No registered service named {name!r}"
            raise ServiceNotFoundError(msg) from None

    def states(self) -> dict[str, str]:
        """Snapshot of every component state, keyed by name."""
        return {service.name: service.state.value for service in self._services}

    async def start_all(self) -> list[tuple[str, Exception]]:
        """Start every component in registration order.

        A component that fails to start is marked ``failed`` and journaled;
        the remaining components still start (GLOB-004).

        Returns:
            The list of ``(component name, exception)`` failures.
        """
        failures: list[tuple[str, Exception]] = []
        for service in self._services:
            service._set_state(ServiceState.STARTING)
            logger.info("Starting component '%s'...", service.name)
            try:
                await service.start()
            except Exception as exc:
                service._set_state(ServiceState.FAILED)
                logger.exception("Component '%s' failed to start: %s", service.name, exc)
                failures.append((service.name, exc))
            else:
                service._set_state(ServiceState.RUNNING)
                logger.info("Component '%s' started", service.name)
        return failures

    async def stop_all(self, timeout: float) -> list[tuple[str, BaseException]]:
        """Stop every component in reverse registration order.

        Each stop is bounded by ``timeout`` seconds; past the timeout the stop
        is forced and journaled, and the shutdown never blocks indefinitely
        (a task ignoring asyncio cancellation is abandoned, not awaited).

        Returns:
            The list of ``(component name, exception)`` failures.
        """
        failures: list[tuple[str, BaseException]] = []
        for service in reversed(self._services):
            service._set_state(ServiceState.STOPPING)
            logger.info("Stopping component '%s'...", service.name)
            task = asyncio.create_task(service.stop(), name=f"orbit-stop-{service.name}")
            done, _pending = await asyncio.wait({task}, timeout=timeout)
            if task not in done:
                task.cancel()
                task.add_done_callback(_consume_forced_stop_result)
                logger.error(
                    "Component '%s' did not stop within %.1fs: forced stop",
                    service.name,
                    timeout,
                )
                service._set_state(ServiceState.STOPPED)
                continue
            if task.cancelled():
                service._set_state(ServiceState.FAILED)
                logger.error("Component '%s' stop task was cancelled", service.name)
                continue
            exc = task.exception()
            if exc is not None:
                service._set_state(ServiceState.FAILED)
                logger.error("Component '%s' raised during stop: %s", service.name, exc)
                failures.append((service.name, exc))
            else:
                service._set_state(ServiceState.STOPPED)
                logger.info("Component '%s' stopped", service.name)
        return failures
