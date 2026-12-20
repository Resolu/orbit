"""Integration tests: the event bus is wired to the Core service registry
(prompt 01-03, task 8) and starts/stops with the Core (prompt 01-02 anchor).

Scenarios:
- `OrbitApp` registers the event bus as a component; it reaches `running`;
- publish/subscribe work through the registry while the Core is running;
- a Core shutdown stops the bus first (reverse order), pending events are
  abandoned with a logged count (best-effort, arch. 03 §5.2);
- publish after shutdown raises an explicit error.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from pathlib import Path

import pytest

from orbit.core.app import OrbitApp
from orbit.core.events.bus import EventBus, EventBusNotRunningError
from orbit.core.paths import resolve_orbit_paths
from orbit.core.services import ServiceState


@pytest.fixture
def orbit_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "orbit-home"
    monkeypatch.setenv("ORBIT_HOME", str(home))
    monkeypatch.delenv("ORBIT_PLUGINS_DIR", raising=False)
    return home


@pytest.fixture
def port() -> int:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def make_app(orbit_home: Path, port: int) -> Callable[[], OrbitApp]:
    def _make() -> OrbitApp:
        return OrbitApp(
            resolve_orbit_paths(),
            overrides={"server": {"port": port}, "plugins": {"stop_timeout_seconds": 2.0}},
        )

    return _make


async def test_bus_is_registered_and_running_with_the_core(make_app) -> None:
    app = make_app()
    await app.start()
    try:
        bus = app.registry.get(EventBus)
        assert bus.state is ServiceState.RUNNING
        assert app.component_states()["event_bus"] == ServiceState.RUNNING.value
    finally:
        await app.stop()


async def test_publish_subscribe_through_the_running_core(make_app) -> None:
    app = make_app()
    await app.start()
    try:
        bus = app.registry.get(EventBus)
        received: list[object] = []
        done = asyncio.Event()

        async def handler(event: object) -> None:
            received.append(event)
            done.set()

        bus.subscribe("core.config.changed", handler, consumer="core.test")
        producer = bus.create_producer("core.test")
        event = bus.publish(
            "core.config.changed", {"changed_keys": ["server.port"]}, producer=producer
        )
        await asyncio.wait_for(done.wait(), timeout=2.0)
        assert received == [event]
        # `changes` defaults to an empty tuple when absent (refined payload,
        # prompt 01-04; `changed_keys` kept for 01-03 compatibility).
        assert received[0].data == {"changed_keys": ["server.port"], "changes": []}  # type: ignore[attr-defined]
    finally:
        await app.stop()


async def test_core_shutdown_stops_bus_and_abandons_pending_events(make_app, caplog) -> None:
    app = make_app()
    await app.start()
    bus = app.registry.get(EventBus)
    release = asyncio.Event()

    async def slow_handler(event: object) -> None:
        await release.wait()

    bus.subscribe("core.config.changed", slow_handler, consumer="slow")
    producer = bus.create_producer("core.test")
    bus.publish("core.config.changed", {"changed_keys": ["a"]}, producer=producer)
    await asyncio.sleep(0.05)
    bus.publish("core.config.changed", {"changed_keys": ["b"]}, producer=producer)
    bus.publish("core.config.changed", {"changed_keys": ["c"]}, producer=producer)

    with caplog.at_level(logging.INFO, logger="orbit.core.events"):
        await app.stop()
    release.set()

    assert bus.state is ServiceState.STOPPED
    assert any(
        "pending" in record.getMessage() and "abandoned" in record.getMessage()
        for record in caplog.records
    )
    with pytest.raises(EventBusNotRunningError):
        bus.publish("core.config.changed", {"changed_keys": ["d"]}, producer=producer)


async def test_bus_stops_before_the_http_server(make_app) -> None:
    """Reverse-order stop: the event bus (registered after the server) stops first."""
    app = make_app()
    await app.start()

    stop_order: list[str] = []
    from orbit.core.services import Service

    for service in app.registry._services:
        original_stop = service.stop

        async def wrapped(service: Service = service, original_stop=original_stop) -> None:
            await original_stop()
            stop_order.append(service.name)

        service.stop = wrapped  # type: ignore[method-assign]
    await app.stop()
    # Reverse-order stop: the components registered after the server stop
    # first; since 01-04 the configuration manager stops before the bus.
    # Since 01-05 the LoggingSystem is registered (and started) first, so it
    # stops last and keeps logging during the whole shutdown (arch. 02 §4.1).
    # Since 01-06 the StorageManager is registered last: it stops first,
    # before the other components read their state (arch. 02 §4.1).
    # Since 02-02 the PluginRegistry is registered after the StorageManager:
    # it stops first and releases its storage-layer reference before the
    # StorageManager closes the database (prompt 02-02 §5.8).
    # Since 02-03 the PluginLoader is registered after the PluginRegistry:
    # it stops right before it (prompt 02-03 §5.8 wiring).
    # Since 02-05 the LifecycleManager and the InstallationWatcher are
    # registered after the PluginLoader; the watcher stops first so no
    # installation event is processed while the other components shut down
    # (arch. 02 §4.1, arch. 08 §2).
    # Since 02-06 the PluginManager (administration facade) is registered
    # last: it owns nothing that runs, so it stops first, before the
    # components it reads through (arch. 03 §8, prompt 02-06).
    # Since 03-05 the RuntimeManager is registered before the
    # LifecycleManager (which delegates its subprocess satellites to it): it
    # therefore stops right after the lifecycle manager and before the
    # plugin loader (prompt 03-05 §5).
    # Since 04-04 the CoreAdminApi is registered after the PluginManager
    # (it consumes the facade and the event bus): it stops first, before
    # any component it reads through (prompt 04-04 §5).
    # Since 04-07 the ViewDescriptorRegistry is registered after the
    # CoreAdminApi (it consumes the plugin registry and the event bus): it
    # stops first, before the components it reads through (prompt 04-07,
    # view-descriptor-spec.md §7).
    # Since 05-01 the permission truth layer (AuditLog, CapabilityRegistry,
    # AuthorizationRegistry, CapabilityAvailabilityWatcher) is registered
    # after the StorageManager and before the PluginRegistry: these
    # components stop right after the plugin registry and before the
    # StorageManager closes the internal base (CORE-003).
    # Since 05-02 the PermissionManager (the authorization engine) is
    # registered right after the AuthorizationRegistry (it reads its grants
    # through): it stops just before it (prompt 05-02, arch. 12 §2).
    # Since 05-03 the AccessRequestRegistry is registered right after the
    # PermissionManager (it reads the authorization truth through): it
    # stops just before it (prompt 05-03, arch. 11 §4).
    # Since 06-01 the tool system (ToolRegistry then ToolManager) is
    # registered right after the permission truth layer and before the
    # PluginRegistry: the manager stops first (it reads the permission
    # layer through), then the registry releases its storage-layer
    # reference (prompt 06-01, arch. 14 §3, CORE-003).
    # Since 07-01 the ApiGateway is registered right after the
    # PluginRegistry (it reads the plugin states through for its 404/503
    # gate): it stops just before the registry it reads (prompt 07-01,
    # arch. 10 §3).
    # Since 15-03 the WebSessionRegistry is registered after the view
    # descriptor registry (it consumes the UI bridge, the plugin states and
    # the event bus): it stops first, before every component it reads.
    # Since 15-06 the ViewActionRegistry is registered right after the view
    # descriptor registry (same lifecycle subscription): it stops after the
    # web sessions and before the descriptor registry.
    assert stop_order == [
        "web-sessions",
        "view-actions",
        "view-descriptors",
        "core-admin-api",
        "plugin-manager",
        "installation-watcher",
        # Since 10-01 the HealthMonitor is registered right after the
        # LifecycleManager it drives through: it stops before it.
        "health-monitor",
        "lifecycle-manager",
        "runtime-manager",
        "plugin-loader",
        # Since 09-02 the action-request manager is registered right after
        # the NotificationCenter it extends: it stops before it.
        "action-requests",
        # Since 09-01 the NotificationCenter is registered after the loader:
        # it stops right after it, before the MCP gateway.
        "notification-center",
        # Since 08-01 the McpGateway is registered after the ApiGateway: it
        # stops first, before the components it reads through (arch. 13).
        "mcp-gateway",
        # Since 08-02 the MCP consumption manager and the encrypted secret
        # store are registered just before the gateway: they stop right
        # after it (the consumption terminates its external processes, the
        # secret store releases its cipher before the storage closes).
        "mcp-consumption",
        "secrets-manager",
        "api-gateway",
        "plugin-registry",
        "tool-manager",
        "tool-registry",
        "capability-availability",
        "access-request-registry",
        "permission-manager",
        "authorization-registry",
        "capability-registry",
        "audit-log",
        "storage",
        "configuration_manager",
        "event_bus",
        "http-server",
        "logging",
    ]
