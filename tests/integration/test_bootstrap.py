"""Integration tests for the Core bootstrap and the minimal HTTP server
(prompt 01-02).

Scenarios (prompt §8): nominal start + health endpoint, graceful stop with a
clean exit, stop with a long-running task past the stop timeout, a degraded
component that must not block availability (GLOB-004), an occupied port, and
the health endpoint called after shutdown (common error format, arch. 10 §9).
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import socket
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from orbit.core.app import AppState, OrbitApp, OrbitStartupError
from orbit.core.paths import resolve_orbit_paths
from orbit.core.services import Service


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def orbit_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "orbit-home"
    monkeypatch.setenv("ORBIT_HOME", str(home))
    monkeypatch.delenv("ORBIT_PLUGINS_DIR", raising=False)
    return home


@pytest.fixture
def port() -> int:
    return _free_port()


@pytest.fixture
def make_app(orbit_home: Path, port: int) -> Callable[..., OrbitApp]:
    def _make(**kwargs: object) -> OrbitApp:
        paths = resolve_orbit_paths()
        typed_kwargs = {
            "overrides": {
                "server": {"port": port},
                "plugins": {"stop_timeout_seconds": 2.0},
            },
            **kwargs,  # type: ignore[arg-type]
        }
        return OrbitApp(paths, **typed_kwargs)  # type: ignore[arg-type]

    return _make


class BrokenService(Service):
    """Component that always fails to start (GLOB-004 test double)."""

    async def start(self) -> None:
        msg = "simulated component failure"
        raise RuntimeError(msg)

    async def stop(self) -> None: ...


class SlowStopService(Service):
    """Component whose stop ignores cancellation past the shutdown timeout."""

    def __init__(self) -> None:
        super().__init__("slow-component")
        self.forced = False

    async def start(self) -> None: ...

    async def stop(self) -> None:
        await asyncio.shield(asyncio.sleep(0.6))
        self.forced = False  # never reached within the timeout


async def test_nominal_start_running_and_health_endpoint(
    make_app: Callable[..., OrbitApp], port: int
) -> None:
    app = make_app()

    await app.start()

    assert app.state is AppState.RUNNING
    headers = {"Authorization": f"Bearer {app.loopback_token}"}
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
        response = await client.get("/api/core/health", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "running"
    components = {component["name"]: component["state"] for component in body["components"]}
    assert components["http-server"] == "running"

    await app.stop()
    assert app.state is AppState.STOPPED


async def test_health_reflects_component_states_after_degraded_component(
    make_app: Callable[..., OrbitApp], port: int
) -> None:
    app = make_app()
    app.registry.register(BrokenService("broken-component"))

    await app.start()

    headers = {"Authorization": f"Bearer {app.loopback_token}"}
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
        response = await client.get("/api/core/health", headers=headers)
    assert response.status_code == 200
    body = response.json()
    components = {component["name"]: component["state"] for component in body["components"]}
    assert components["broken-component"] == "failed"
    assert components["http-server"] == "running"

    await app.stop()


async def test_health_after_stop_uses_common_error_format(
    make_app: Callable[..., OrbitApp],
) -> None:
    app = make_app()
    await app.start()
    await app.stop()

    transport = httpx.ASGITransport(app=app.http_app)
    headers = {"Authorization": f"Bearer {app.loopback_token}"}
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/api/core/health", headers=headers)

    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "CAPABILITY_UNAVAILABLE"
    assert "stopped" in error["message"]
    assert error["request_id"].startswith("req_")
    assert "Traceback" not in response.text


async def test_stop_timeout_forces_stop_without_hanging(
    make_app: Callable[..., OrbitApp],
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = make_app(overrides={"plugins": {"stop_timeout_seconds": 0.1}})
    app.registry.register(SlowStopService())
    await app.start()

    with caplog.at_level(logging.ERROR, logger="orbit.core.services"):
        await asyncio.wait_for(app.stop(), timeout=5.0)

    assert app.state is AppState.STOPPED
    assert any("forced stop" in record.message for record in caplog.records)


async def test_occupied_port_fails_startup_explicitly(
    orbit_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        occupied_port = int(blocker.getsockname()[1])
        monkeypatch.setenv("ORBIT_HOME", str(orbit_home))
        app = OrbitApp(resolve_orbit_paths(), overrides={"server": {"port": occupied_port}})

        with pytest.raises(OrbitStartupError, match="HTTP server"):
            await app.start()

    assert app.state is AppState.FAILED


@pytest.mark.skipif(
    not hasattr(signal, "SIGTERM") or os.name != "posix",
    reason="signal-based shutdown requires a POSIX loop signal handler",
)
async def test_sigterm_triggers_graceful_stop(orbit_home: Path, port: int) -> None:
    paths = resolve_orbit_paths()
    app = OrbitApp(paths, overrides={"server": {"port": port}})

    async def scenario() -> AppState:
        loop = asyncio.get_running_loop()
        stop_event = asyncio.Event()
        loop.add_signal_handler(signal.SIGTERM, stop_event.set)
        await app.start()
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(stop_event.wait(), timeout=5.0)
        await app.stop()
        return app.state

    assert await scenario() is AppState.STOPPED


async def test_startup_failure_on_unwritable_home(
    orbit_home: Path, port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    import stat

    orbit_home.mkdir()
    orbit_home.chmod(stat.S_IRUSR | stat.S_IXUSR)
    monkeypatch.setenv("ORBIT_HOME", str(orbit_home))
    paths = resolve_orbit_paths()
    app = OrbitApp(paths, overrides={"server": {"port": port}})
    try:
        with pytest.raises(Exception, match="not writable"):
            await app.start()
        assert app.state is AppState.FAILED
    finally:
        orbit_home.chmod(stat.S_IRWXU)


async def test_no_residual_tasks_after_stop(make_app: Callable[..., OrbitApp], port: int) -> None:
    app = make_app()
    await app.start()
    await app.stop()

    residual = [task for task in asyncio.all_tasks() if task is not asyncio.current_task()]
    # Filter out the test-runner/pytest-asyncio machinery tasks.
    orbit_tasks = [task for task in residual if (task.get_name() or "").startswith("orbit-")]
    await asyncio.gather(*residual, return_exceptions=True)
    assert orbit_tasks == []
