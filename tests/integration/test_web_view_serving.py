"""Integration test of web session serving on a real Core and a real plugin.

Boots the real :class:`OrbitApp` with an installed web-view plugin, opens a
session over HTTP, serves assets, then proves the session dies at Stop and a
new one works after re-activation (prompt 15-03 §8 lifecycle scenario).
"""

from __future__ import annotations

import asyncio
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from orbit.core.app import AppState, OrbitApp
from orbit.core.paths import resolve_orbit_paths
from orbit.core.plugins.manager.results import ResultCode
from orbit.core.plugins.registry.states import PluginState

pytestmark = pytest.mark.integration

PLUGIN_ID = "web-demo"
VIEW_ID = "board"
WAIT_TIMEOUT = 15.0

MANIFEST = f"""\
apiVersion: 1
id: {PLUGIN_ID}
name: Web Demo
version: 1.0.0
description: Integration web-view plugin.
orbit:
  min: "0.1.0"
sdk:
  min: "1.0.0"
entry:
  module: plugin
  factory: create_plugin
ui:
  version: "1.1.0"
  navigation:
    - id: board
      label: Board
      icon: bot
      route: /plugins/{PLUGIN_ID}/board
      renderer: web
      web:
        entry: index.html
        assets: web
        bridge_version: "1"
"""

PLUGIN_SOURCE = '''\
"""Integration web-view plugin (prompt 15-03)."""

from orbit.sdk.ui import WebView


class WebDemoPlugin:
    async def on_initialize(self, ctx):
        ctx.ui.register_view(
            id="board",
            label="Board",
            icon="bot",
            route="/plugins/web-demo/board",
            renderer="web",
            web=WebView(entry="index.html", assets="web"),
        )


def create_plugin():
    return WebDemoPlugin()
'''


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _wait_for(predicate: Callable[[], bool], timeout: float = WAIT_TIMEOUT) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            msg = "condition not reached in time"
            raise AssertionError(msg)
        await asyncio.sleep(0.02)


def _install_plugin(plugins_dir: Path) -> Path:
    plugin_dir = plugins_dir / PLUGIN_ID
    (plugin_dir / "web").mkdir(parents=True)
    (plugin_dir / "orbit.plugin.yaml").write_text(MANIFEST, encoding="utf-8")
    (plugin_dir / "plugin.py").write_text(PLUGIN_SOURCE, encoding="utf-8")
    (plugin_dir / "web" / "index.html").write_text(
        "<!doctype html><html><head>"
        '<script src="./__orbit__/bridge.js"></script></head>'
        "<body><h1>Web demo</h1></body></html>",
        encoding="utf-8",
    )
    (plugin_dir / "web" / "app.js").write_text("console.log('web-demo');\n", encoding="utf-8")
    return plugin_dir


@pytest.fixture
async def core(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    home = tmp_path / "orbit-home"
    monkeypatch.setenv("ORBIT_HOME", str(home))
    monkeypatch.delenv("ORBIT_PLUGINS_DIR", raising=False)
    app = OrbitApp(
        resolve_orbit_paths(),
        overrides={
            "server": {"port": _free_port()},
            "plugins": {"auto_activate": True, "stop_timeout_seconds": 5.0},
        },
    )
    _install_plugin(home / "plugins")
    await app.start()
    assert app.state is AppState.RUNNING
    yield app
    await app.stop()


async def _client(app: OrbitApp) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app.http_app), base_url="http://test"
    )


async def _open_session(client: httpx.AsyncClient, token: str) -> httpx.Response:
    return await client.post(
        f"/api/plugins/{PLUGIN_ID}/ui/views/{VIEW_ID}/web-session",
        headers={"Authorization": f"Bearer {token}"},
    )


async def test_web_session_is_revoked_at_stop_and_recreated_after_start(core: OrbitApp) -> None:
    await _wait_for(
        lambda: (
            (record := core.plugin_registry.get(PLUGIN_ID)) is not None
            and record.state is PluginState.ACTIVE
        )
    )
    token = core.loopback_token
    registry = core.http_app.state.web_sessions  # type: ignore[attr-defined]
    async with await _client(core) as client:
        opened = await _open_session(client, token)
        assert opened.status_code == 201, opened.text
        session = opened.json()
        assert token not in opened.text
        assert token not in session["ticket"]
        asset_url = f"/api/plugins/{PLUGIN_ID}/ui/web/{session['ticket']}/{session['entry_path']}"
        assert token not in asset_url

        served = await client.get(asset_url)
        assert served.status_code == 200
        assert "<h1>Web demo</h1>" in served.text
        assert token not in served.text
        assert served.headers["cache-control"] == "no-store"

        # Stop the plugin: the lifecycle event revokes the session.
        result = await core.plugin_manager.stop_plugin(PLUGIN_ID)
        assert result.code is ResultCode.OK
        assert registry.resolve(session["ticket"]) is None
        assert (await client.get(asset_url)).status_code == 404
        refused = await _open_session(client, token)
        assert refused.status_code == 409
        assert refused.json()["error"]["code"] == "PLUGIN_INACTIVE"

        # Re-activate: the view is back and a fresh session serves again.
        restarted = await core.plugin_manager.activate(PLUGIN_ID)
        assert restarted.code is ResultCode.OK
        await _wait_for(
            lambda: (
                (record := core.plugin_registry.get(PLUGIN_ID)) is not None
                and record.state is PluginState.ACTIVE
            )
        )
        reopened = await _open_session(client, token)
        assert reopened.status_code == 201, reopened.text
        fresh = reopened.json()
        assert fresh["ticket"] != session["ticket"]
        assert (
            await client.get(
                f"/api/plugins/{PLUGIN_ID}/ui/web/{fresh['ticket']}/{fresh['entry_path']}"
            )
        ).status_code == 200
