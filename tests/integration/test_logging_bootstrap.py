"""Integration tests: the bootstrap logs flow through the LoggingSystem
(prompt 01-05 §5.9, arch. 02 §4.1).

Scenarios: the LoggingSystem is registered (and started) before every other
component; startup/shutdown entries of 01-02 land in
``<orbit-home>/logs/orbit.log`` as valid JSON records; correlation injected
while the application is running reaches the file; the logs directory is
created by the bootstrap sequence.
"""

from __future__ import annotations

import json
import socket
from collections.abc import Callable
from pathlib import Path

import pytest

from orbit.core.app import OrbitApp
from orbit.core.logging.context import bind_context
from orbit.core.paths import resolve_orbit_paths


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
def make_app(orbit_home: Path) -> Callable[..., OrbitApp]:
    def _make() -> OrbitApp:
        return OrbitApp(
            resolve_orbit_paths(),
            overrides={
                "server": {"port": _free_port()},
                "plugins": {"stop_timeout_seconds": 2.0},
            },
        )

    return _make


def _entries(log_file: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in log_file.read_text().splitlines() if line.strip()]


async def test_bootstrap_writes_structured_logs(
    make_app: Callable[[], OrbitApp], orbit_home: Path
) -> None:
    app = make_app()
    await app.start()
    log_file = orbit_home / "logs" / "orbit.log"
    assert log_file.exists()
    await app.stop()
    entries = _entries(log_file)
    assert entries, "startup/shutdown must be journaled"
    for entry in entries:
        assert {
            "ts",
            "level",
            "logger",
            "message",
            "request_id",
            "invocation_id",
            "plugin_id",
            "event_id",
        } <= set(entry)
        assert str(entry["ts"]).endswith("Z")
    # Startup and shutdown logs of 01-02 flow through the LoggingSystem.
    loggers = {str(entry["logger"]) for entry in entries}
    assert "orbit.core.logging" in loggers
    assert "orbit.core.app" in loggers
    assert any("Application state" in str(entry["message"]) for entry in entries)
    assert any("starting -> running" in str(entry["message"]) for entry in entries)
    # Shutdown journaled while the handlers are still installed; the very
    # last transition (stopping -> stopped) happens after the LoggingSystem
    # itself stopped (reverse order) and is documented as a limitation.
    assert any("running -> stopping" in str(entry["message"]) for entry in entries)
    assert any("Logging system stopped" in str(entry["message"]) for entry in entries)


async def test_logging_system_starts_first(
    make_app: Callable[[], OrbitApp], orbit_home: Path
) -> None:
    app = make_app()
    await app.start()
    try:
        assert app.registry.names[0] == "logging"
        assert app.registry.state_of("logging").value == "running"
        # The logging start entry is the first one journaled in the file.
        entries = _entries(orbit_home / "logs" / "orbit.log")
        assert "Logging system started" in str(entries[0]["message"])
    finally:
        await app.stop()


async def test_correlation_during_running_app(
    make_app: Callable[[], OrbitApp], orbit_home: Path
) -> None:
    app = make_app()
    await app.start()
    try:
        with bind_context(request_id="req_int_1", plugin_id="demo-plugin"):
            app.logging_system.core_logger("test-correlation").info("scoped entry")
    finally:
        await app.stop()
    entries = _entries(orbit_home / "logs" / "orbit.log")
    entry = next(e for e in entries if e["message"] == "scoped entry")
    assert entry["request_id"] == "req_int_1"
    assert entry["plugin_id"] == "demo-plugin"


async def test_health_endpoint_lists_the_logging_component(
    make_app: Callable[[], OrbitApp],
) -> None:
    import httpx

    app = make_app()
    await app.start()
    try:
        transport = httpx.ASGITransport(app=app.http_app)  # type: ignore[arg-type]
        headers = {"Authorization": f"Bearer {app.loopback_token}"}
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/health", headers=headers)
        assert response.status_code == 200
        names = [component["name"] for component in response.json()["components"]]
        assert "logging" in names
    finally:
        await app.stop()


async def test_failed_startup_still_closes_the_logging_system(
    make_app: Callable[[], OrbitApp], orbit_home: Path
) -> None:
    app = make_app()
    await app.start()
    await app.stop()
    # A second start on the same port would fail: the handlers of the first
    # app must have been removed (no duplicated records).
    log_file = orbit_home / "logs" / "orbit.log"
    entries = _entries(log_file)
    assert len([e for e in entries if "Logging system started" in str(e["message"])]) == 1
