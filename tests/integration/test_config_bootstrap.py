"""Integration tests: the bootstrap consumes the configuration (prompt 01-04
§5.7, CFG-001) instead of hardcoded constants.

Scenarios: ``orbit.toml`` drives the HTTP server port and the stop timeout;
a valid configuration reaches ``running``; an invalid configuration blocks
the startup (CFG-001) with an explicit error, state ``failed`` and the
configuration manager registered in the service registry; no component can
read the configuration before it is validated.
"""

from __future__ import annotations

import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from orbit.core.app import AppState, OrbitApp, OrbitStartupError
from orbit.core.config.manager import ConfigurationManager
from orbit.core.paths import resolve_orbit_paths
from orbit.core.services import ServiceState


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


def write_config(home: Path, content: str) -> Path:
    config_dir = home / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "orbit.toml"
    path.write_text(content, encoding="utf-8")
    return path


@pytest.fixture
def make_app(orbit_home: Path) -> Callable[..., OrbitApp]:
    def _make(**kwargs: Any) -> OrbitApp:
        return OrbitApp(resolve_orbit_paths(), **kwargs)

    return _make


async def test_bootstrap_consumes_config_file_for_server_port(
    orbit_home: Path, make_app: Callable[..., OrbitApp]
) -> None:
    port = _free_port()
    write_config(orbit_home, f"[server]\nport = {port}\n")
    app = make_app()

    await app.start()
    try:
        assert app.state is AppState.RUNNING
        # The registered manager serves the validated configuration.
        manager = app.registry.get(ConfigurationManager)
        assert manager.get_global().server.port == port
        assert manager.state is ServiceState.RUNNING
        headers = {"Authorization": f"Bearer {app.loopback_token}"}
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            response = await client.get("/api/core/health", headers=headers)
        assert response.status_code == 200
        components = {
            component["name"]: component["state"] for component in response.json()["components"]
        }
        assert components["configuration_manager"] == "running"
    finally:
        await app.stop()


async def test_bootstrap_absent_config_starts_with_defaults(
    make_app: Callable[..., OrbitApp],
) -> None:
    app = make_app()
    await app.start()
    try:
        manager = app.registry.get(ConfigurationManager)
        assert manager.get_global().server.port == 8420  # schema defaults
        assert app.state is AppState.RUNNING
    finally:
        await app.stop()


async def test_invalid_config_blocks_startup_with_explicit_error(
    orbit_home: Path, make_app: Callable[..., OrbitApp]
) -> None:
    write_config(orbit_home, "[server]\nport = 99999\n")
    app = make_app()

    with pytest.raises(OrbitStartupError, match="CFG-001") as error:
        await app.start()

    assert app.state is AppState.FAILED
    message = str(error.value)
    assert "server.port" in message
    assert "CFG-001" in message


async def test_broken_toml_blocks_startup_listing_the_violation(
    orbit_home: Path, make_app: Callable[..., OrbitApp]
) -> None:
    write_config(orbit_home, "[server]\nport = =\n")
    app = make_app()

    with pytest.raises(OrbitStartupError, match="toml-syntax"):
        await app.start()

    assert app.state is AppState.FAILED


async def test_bootstrap_overrides_layer_beats_config_file(
    orbit_home: Path, make_app: Callable[..., OrbitApp]
) -> None:
    port = _free_port()
    write_config(orbit_home, "[server]\nport = 8420\n")
    app = make_app(overrides={"server": {"port": port}})

    await app.start()
    try:
        manager = app.registry.get(ConfigurationManager)
        assert manager.get_global().server.port == port
    finally:
        await app.stop()


async def test_bootstrap_stop_timeout_comes_from_config(
    orbit_home: Path, make_app: Callable[..., OrbitApp]
) -> None:
    write_config(orbit_home, "[plugins]\nstop_timeout_seconds = 3\n")
    app = make_app()
    await app.start()
    try:
        assert app._current_stop_timeout() == 3.0
    finally:
        await app.stop()
