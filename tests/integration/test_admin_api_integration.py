"""Integration tests of the Core admin API (prompt 04-04) on a real
bootstrap: ``OrbitApp`` with the ``hello-world`` demonstration plugin.

Scenarios (prompt §8): plugin list/detail with exact states through the
full lifecycle (installed → active → disabled), delegation of the actions
to the ``PluginManager`` facade, WebSocket ``/api/core/events`` carrying
``plugin.<id>.state.changed``, authentication (401 without/with a wrong
token, 200 with the loopback token), the LC-008 uninstall semantics
(data kept) and the extended health report.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import websockets

from orbit.core.app import OrbitApp
from orbit.core.paths import resolve_orbit_paths
from orbit.core.plugins.registry.states import PluginState

pytestmark = pytest.mark.integration

_WAIT_TIMEOUT = 15.0


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _wait_until(
    predicate: Callable[[], bool | Awaitable[bool]], timeout: float = _WAIT_TIMEOUT
) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    result = predicate()
    if isinstance(result, Awaitable):
        result = await result
    while not result:
        if loop.time() > deadline:
            msg = "condition not reached in time"
            raise AssertionError(msg)
        await asyncio.sleep(0.02)
        result = predicate()
        if isinstance(result, Awaitable):
            result = await result


@pytest.fixture
def orbit_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "orbit-home"
    monkeypatch.setenv("ORBIT_HOME", str(home))
    monkeypatch.delenv("ORBIT_PLUGINS_DIR", raising=False)
    return home


@pytest.fixture
def plugins_dir_with_hello(orbit_home: Path) -> Path:
    """A plugins directory seeded with the ``hello-world`` example."""
    plugins_dir = orbit_home / "plugins"
    plugins_dir.mkdir(parents=True, exist_ok=True)
    example = Path(__file__).parents[2] / "examples" / "hello-world"
    shutil.copytree(
        example,
        plugins_dir / "hello-world",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    return plugins_dir


@pytest.fixture
def port() -> int:
    return _free_port()


@pytest.fixture
def make_app(orbit_home: Path, port: int, plugins_dir_with_hello: Path) -> Callable[[], OrbitApp]:
    def _make() -> OrbitApp:
        paths = resolve_orbit_paths()
        return OrbitApp(
            paths,
            overrides={"server": {"port": port}, "plugins": {"stop_timeout_seconds": 5.0}},
        )

    return _make


@pytest.fixture
async def running_app(make_app: Callable[[], OrbitApp]) -> AsyncIterator[OrbitApp]:
    app = make_app()
    await app.start()
    yield app
    await app.stop()
    # Test hygiene: the Core shutdown never unloads plugin code
    # (LifecycleManager.stop(), prompt 02-04) and the loader's unload keeps
    # the real-name modules (orbit_plugin.*) — leaving hello-world stale in
    # sys.modules would poison the tests of the same session that import
    # plugin code (e.g. test_hello_world_plugin.py). Drop the residuals.
    for name in [
        module
        for module in sys.modules
        if module == "orbit_plugin"
        or module.startswith("orbit_plugin.")
        or module.startswith("_orbit_plugin_")
    ]:
        del sys.modules[name]


async def _plugin_state(
    client: httpx.AsyncClient, headers: dict[str, str], plugin_id: str
) -> str | None:
    response = await client.get(f"/api/core/plugins/{plugin_id}", headers=headers)
    if response.status_code != 200:
        return None
    payload: dict[str, Any] = response.json()
    state = payload.get("state")
    return str(state) if state is not None else None


async def _state_is(
    client: httpx.AsyncClient, headers: dict[str, str], plugin_id: str, expected: str
) -> bool:
    return await _plugin_state(client, headers, plugin_id) == expected


def _tombstoned(app: OrbitApp, plugin_id: str) -> bool:
    """The registry has withdrawn the live row: either absent, or reduced to
    the ``uninstalled_data`` tombstone (DEC-V17 — data kept)."""
    record = app.plugin_registry.get(plugin_id)
    return record is None or record.state is PluginState.UNINSTALLED_DATA


class TestAdminApiIntegration:
    async def test_full_admin_surface_on_real_bootstrap(
        self,
        running_app: OrbitApp,
        port: int,
        orbit_home: Path,
    ) -> None:
        app = running_app
        token = app.loopback_token
        headers = {"Authorization": f"Bearer {token}"}
        base_url = f"http://127.0.0.1:{port}"

        # --- hello-world is discovered and auto-activated at startup.
        async with httpx.AsyncClient(base_url=base_url) as client:
            await _wait_until(lambda: _state_is(client, headers, "hello-world", "active"))
            listing = await client.get("/api/core/plugins", headers=headers)
        assert listing.status_code == 200
        body = listing.json()
        states = {item["plugin_id"]: item["state"] for item in body["items"]}
        assert states["hello-world"] == "active"

        # --- detail: diagnostics + the view registered through the SDK
        # --- (UiBridge, prompt 03-02) + data summary.
        async with httpx.AsyncClient(base_url=base_url) as client:
            detail = await client.get("/api/core/plugins/hello-world", headers=headers)
        assert detail.status_code == 200
        detail_body = detail.json()
        assert detail_body["state"] == "active"
        assert detail_body["transition_in_progress"] is False
        view_routes = [view["route"] for view in detail_body["views"]]
        assert "/plugins/hello-world/main" in view_routes
        assert detail_body["data"]["data_dir_exists"] is True

        # --- plugin health: active → healthy.
        async with httpx.AsyncClient(base_url=base_url) as client:
            health = await client.get("/api/core/plugins/hello-world/health", headers=headers)
        assert health.status_code == 200
        assert health.json()["status"] == "healthy"

        # --- WebSocket: the state.changed events of the lifecycle are
        # --- multiplexed on /api/core/events (DEC-T05), Core-side filter on.
        ws_url = f"ws://127.0.0.1:{port}/api/core/events?token={token}"
        async with websockets.connect(ws_url, max_size=None) as websocket:
            async with httpx.AsyncClient(base_url=base_url) as client:
                accepted = await client.post(
                    "/api/core/plugins/hello-world/deactivate", headers=headers
                )
            assert accepted.status_code == 202
            assert accepted.json()["operation_id"].startswith("op_")
            assert accepted.json()["status"] == "accepted"

            # Drain the frames until the deactivate-related event shows up.
            frames: list[dict[str, Any]] = []
            loop = asyncio.get_running_loop()
            deadline = loop.time() + _WAIT_TIMEOUT
            while loop.time() < deadline:
                raw = await asyncio.wait_for(websocket.recv(), timeout=_WAIT_TIMEOUT)
                frame = json.loads(raw)
                frames.append(frame)
                if (
                    frame.get("type") == "plugin.hello-world.state.changed"
                    and frame.get("payload", {}).get("new_state") == "disabled"
                ):
                    break
            else:  # pragma: no cover - defensive
                msg = "state.changed 'disabled' event not received in time"
                raise AssertionError(msg)
            assert all(set(frame) == {"seq", "type", "ts", "payload"} for frame in frames)
            # Core-side filter: only UI families are multiplexed.
            assert all(not str(frame.get("type", "")).startswith("event.") for frame in frames)

        # The plugin really went through the facade (LC-002, LC-004).
        assert app.plugin_manager.get_state("hello-world") is PluginState.DISABLED

        # --- uninstall keeps the data space (LC-008).
        data_dir = orbit_home / "data" / "plugins" / "hello-world"
        marker = data_dir / "keep-me.txt"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("data kept", encoding="utf-8")
        async with httpx.AsyncClient(base_url=base_url) as client:
            uninstall = await client.post(
                "/api/core/plugins/hello-world/uninstall", headers=headers
            )
            assert uninstall.status_code == 202
            await _wait_until(
                lambda: (
                    (not (orbit_home / "plugins" / "hello-world").exists())
                    and _tombstoned(app, "hello-world")
                )
            )
        assert marker.exists(), "LC-008: the data space must be kept"

    async def test_authentication_refuses_by_default(
        self, running_app: OrbitApp, port: int
    ) -> None:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            no_token = await client.get("/api/core/plugins")
            bad_token = await client.get(
                "/api/core/plugins", headers={"Authorization": "Bearer wrong"}
            )
            good = await client.get(
                "/api/core/plugins",
                headers={"Authorization": f"Bearer {running_app.loopback_token}"},
            )
        assert no_token.status_code == 401
        assert no_token.json()["error"]["code"] == "UNAUTHENTICATED"
        assert bad_token.status_code == 401
        assert bad_token.json()["error"]["code"] == "UNAUTHENTICATED"
        assert good.status_code == 200

    async def test_websocket_handshake_requires_the_token(
        self, running_app: OrbitApp, port: int
    ) -> None:
        with pytest.raises(Exception, match=r"403|rejected|denied|handshake"):
            async with websockets.connect(f"ws://127.0.0.1:{port}/api/core/events"):
                pass  # pragma: no cover - the handshake must fail
        # A wrong token is refused the same way.
        with pytest.raises(Exception, match=r"403|rejected|denied|handshake"):
            async with websockets.connect(f"ws://127.0.0.1:{port}/api/core/events?token=wrong"):
                pass  # pragma: no cover

    async def test_websocket_reconciliation_contract(
        self, running_app: OrbitApp, port: int
    ) -> None:
        """Reconnection: the client resumes its cursor and reconciles by GET
        (DEC-T13) — the server never replays a lost history."""
        token = running_app.loopback_token
        ws_url = f"ws://127.0.0.1:{port}/api/core/events?token={token}"
        async with websockets.connect(ws_url, max_size=None) as first:
            # Client cursor protocol: announce the last seen seq.
            await first.send(json.dumps({"type": "resume", "last_seq": 100}))
            first_frame = json.loads(await asyncio.wait_for(first.recv(), timeout=5))
        assert first_frame["seq"] >= 101, "the numbering continues after the cursor"

        # Reconciliation by GET: the state is rebuilt, not replayed.
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            response = await client.get("/api/core/plugins", headers=headers)
        assert response.status_code == 200

    async def test_extended_health_report(self, running_app: OrbitApp, port: int) -> None:
        headers = {"Authorization": f"Bearer {running_app.loopback_token}"}
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            # hello-world is auto-activated asynchronously after start().
            await _wait_until(lambda: _state_is(client, headers, "hello-world", "active"))
            response = await client.get("/api/core/health", headers=headers)
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "running"
        assert body["plugin_total"] >= 1
        assert "active" in body["plugins_by_state"]
        assert body["uptime_seconds"] >= 0
        assert body["timestamp"].endswith("+00:00")

    async def test_request_id_is_correlated_to_the_logs(
        self,
        running_app: OrbitApp,
        port: int,
        orbit_home: Path,
    ) -> None:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            refused = await client.get("/api/core/plugins")
        request_id = refused.headers["X-Request-Id"]
        assert request_id.startswith("req_")

        log_file = orbit_home / "logs" / "orbit.log"
        assert log_file.exists()
        content = log_file.read_text(encoding="utf-8")
        assert request_id in content, "the request_id must reach the Core logs"

    async def test_openapi_contract_is_served(self, running_app: OrbitApp, port: int) -> None:
        headers = {"Authorization": f"Bearer {running_app.loopback_token}"}
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            response = await client.get("/api/core/openapi.json", headers=headers)
        assert response.status_code == 200
        paths = response.json()["paths"]
        assert "/api/core/plugins" in paths
        assert "/api/core/plugins/{plugin_id}" in paths
        assert "/api/core/plugins/{plugin_id}/health" in paths
        assert "/api/core/health" in paths
