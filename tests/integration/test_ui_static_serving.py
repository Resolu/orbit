"""Integration test of the Core serving the web UI build (prompt 13-01 §8).

Boots the real ``OrbitApp`` HTTP server with ``ORBIT_WEB_DIR`` pointing at a
seeded static build, then checks that the UI is served by the Core (DEC-T04)
while the administration API keeps answering (DEC-T15 CSP/cache included).
"""

from __future__ import annotations

import socket
from pathlib import Path

import httpx
import pytest

from orbit.core.app import AppState, OrbitApp
from orbit.core.paths import resolve_orbit_paths

pytestmark = pytest.mark.integration


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def web_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "orbit-home"
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><div id='app'>served</div>", encoding="utf-8")
    (web / "assets" / "index-ABCD1234.js").write_text("console.log('ui')\n", encoding="utf-8")
    monkeypatch.setenv("ORBIT_HOME", str(home))
    monkeypatch.setenv("ORBIT_WEB_DIR", str(web))
    monkeypatch.delenv("ORBIT_PLUGINS_DIR", raising=False)
    return web


async def test_core_serves_ui_and_api_together(web_dir: Path) -> None:
    port = _free_port()
    app = OrbitApp(
        resolve_orbit_paths(),
        overrides={
            "server": {"port": port},
            "plugins": {"stop_timeout_seconds": 2.0},
        },
    )
    await app.start()
    assert app.state is AppState.RUNNING
    try:
        headers = {"Authorization": f"Bearer {app.loopback_token}"}
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            index = await client.get("/")
            asset = await client.get("/assets/index-ABCD1234.js")
            health = await client.get("/api/core/health", headers=headers)

        assert index.status_code == 200
        assert "served" in index.text
        assert index.headers["cache-control"] == "no-cache"
        assert "default-src 'self'" in index.headers["content-security-policy"]

        assert asset.status_code == 200
        assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"

        assert health.status_code == 200
        assert health.json()["status"] == "running"
    finally:
        await app.stop()
