"""Orbit Core bootstrap: application state machine and startup/shutdown
sequence (prompt 01-02, architecture 02 §4.1).

The bootstrap owns the single asyncio loop usage model (DEC-P02): every
component is a :class:`orbit.core.services.Service` started/stopped by the
service registry. Orbit becomes responsive (``running``) as soon as the Core
HTTP server answers, without waiting for components that do not exist yet or,
later, for plugins (GLOB-004). Only the failure of the HTTP server itself is
blocking.
"""

from __future__ import annotations

import logging
from enum import StrEnum

from orbit.core.defaults import (
    DEFAULT_HOST,
    DEFAULT_HTTP_START_TIMEOUT_SECONDS,
    DEFAULT_PORT,
    DEFAULT_STOP_TIMEOUT_SECONDS,
)
from orbit.core.events.bus import EventBus
from orbit.core.http.server import CoreHttpServer
from orbit.core.paths import OrbitPaths
from orbit.core.services import ServiceRegistry, ServiceState

logger = logging.getLogger("orbit.core.app")


class AppState(StrEnum):
    """Lifecycle state of the whole application, exposed by /api/core/health."""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"


_ALLOWED_TRANSITIONS: dict[AppState, frozenset[AppState]] = {
    AppState.STOPPED: frozenset({AppState.STARTING}),
    AppState.STARTING: frozenset({AppState.RUNNING, AppState.FAILED}),
    AppState.RUNNING: frozenset({AppState.STOPPING}),
    AppState.STOPPING: frozenset({AppState.STOPPED, AppState.FAILED}),
    AppState.FAILED: frozenset({AppState.STARTING, AppState.STOPPING}),
}


class OrbitStateError(RuntimeError):
    """Raised on an invalid application state transition (internal error)."""


class OrbitStartupError(RuntimeError):
    """Raised when a blocking failure aborts the startup (e.g. the HTTP server)."""


class ApplicationState:
    """Simple state machine: ``starting → running → stopping → stopped``.

    ``failed`` marks a startup failure; a restart from ``failed`` is allowed.
    Every accepted transition is journaled; an invalid transition raises
    :class:`OrbitStateError`.
    """

    def __init__(self) -> None:
        self._state = AppState.STOPPED

    @property
    def value(self) -> AppState:
        return self._state

    def transition(self, target: AppState) -> None:
        """Move to ``target`` if the transition is allowed, and journal it.

        Raises:
            OrbitStateError: If the transition is not allowed.
        """
        if target not in _ALLOWED_TRANSITIONS[self._state]:
            msg = f"Invalid application state transition: {self._state.value} -> {target.value}"
            raise OrbitStateError(msg)
        logger.info("Application state: %s -> %s", self._state.value, target.value)
        self._state = target


class OrbitApp:
    """The Orbit Core application.

    Owns the resolved paths, the service registry and the startup/shutdown
    sequence. Components register on the registry; the HTTP server is
    registered and started first so that Orbit is responsive before anything
    else (GLOB-004, arch. 02 §4.1).
    """

    def __init__(
        self,
        paths: OrbitPaths,
        *,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        stop_timeout_seconds: float = DEFAULT_STOP_TIMEOUT_SECONDS,
        http_start_timeout_seconds: float = DEFAULT_HTTP_START_TIMEOUT_SECONDS,
    ) -> None:
        self._paths = paths
        self._host = host
        self._port = port
        self._stop_timeout = stop_timeout_seconds
        self._http_start_timeout = http_start_timeout_seconds
        self._state = ApplicationState()
        self._registry = ServiceRegistry()

    @property
    def state(self) -> AppState:
        return self._state.value

    @property
    def registry(self) -> ServiceRegistry:
        """The service registry; future components register here before start."""
        return self._registry

    @property
    def http_app(self) -> object:
        """The FastAPI application served by the Core (for tests and tooling)."""
        return self._registry.get(CoreHttpServer).app

    def current_state(self) -> str:
        """Application state as a plain string (health snapshot provider API)."""
        return self._state.value.value

    def component_states(self) -> dict[str, str]:
        """State of every registered component, keyed by name."""
        return self._registry.states()

    async def start(self) -> None:
        """Run the startup sequence (prompt 01-02 §5.5).

        Sequence: path resolution/directories → service registry → HTTP
        server → (anchor points for the components of prompts 01-03 to 01-06
        and phase 02). Orbit turns ``running`` as soon as the HTTP server is
        up, without waiting for the components that do not exist yet.

        Raises:
            OrbitPathError: If the Orbit directories cannot be prepared.
            OrbitStartupError: If the HTTP server itself fails (blocking).
        """
        self._state.transition(AppState.STARTING)
        server: CoreHttpServer | None = None
        try:
            self._paths.ensure_directories()
            server = CoreHttpServer(
                self,
                host=self._host,
                port=self._port,
                start_timeout=self._http_start_timeout,
            )
            self._registry.register(server)
            self._registry.register(EventBus())  # prompt 01-03 (DEC-P04)
            # --- Component anchor points (registered here by later prompts,
            # --- in the documented startup order of arch. 02 §4.1) ---------
            # 1. configuration  — prompt 01-04 (ConfigurationManager, DEC-P06)
            # 2. logging        — prompt 01-05 (LoggingSystem)
            # 3. storage        — prompt 01-06 (StorageManager, DEC-P05)
            # 4. plugin system  — phase 02 (watcher, loader, lifecycle)
            # Each of them will register before `start_all` and start with it;
            # none of them may delay the `running` transition (GLOB-004).
            failures = await self._registry.start_all()
        except Exception:
            await self._shutdown_after_failed_start()
            self._state.transition(AppState.FAILED)
            raise
        if server.state is not ServiceState.RUNNING:
            await self._shutdown_after_failed_start()
            self._state.transition(AppState.FAILED)
            msg = (
                "The Core HTTP server failed to start: startup is aborted "
                "(blocking failure, GLOB-001)"
            )
            raise OrbitStartupError(msg)
        if failures:
            names = ", ".join(name for name, _exc in failures)
            logger.warning("Orbit started with failing component(s): %s", names)
        self._state.transition(AppState.RUNNING)

    async def stop(self) -> None:
        """Run the graceful shutdown sequence (prompt 01-02 §5.8).

        Components stop in reverse dependency order, each bounded by the stop
        timeout (default 20 s); past the timeout the stop is forced and
        journaled. The application always ends in ``stopped`` unless an
        invalid internal transition occurs.
        """
        if self._state.value is AppState.STOPPED:
            return
        self._state.transition(AppState.STOPPING)
        failures = await self._registry.stop_all(self._stop_timeout)
        for name, _exc in failures:
            logger.warning("Component '%s' ended in a failed state during shutdown", name)
        self._state.transition(AppState.STOPPED)

    async def _shutdown_after_failed_start(self) -> None:
        try:
            await self._registry.stop_all(self._stop_timeout)
        except Exception:
            logger.exception("Rollback shutdown after failed startup raised")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"OrbitApp(state={self._state.value.value}, port={self._port})"
