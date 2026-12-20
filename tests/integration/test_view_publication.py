"""Integration tests of the SDK view publication and its restart resume
(prompt 15-07).

A real :class:`OrbitApp` starts an in-process fixture that publishes its
descriptor from ``on_start``. The descriptor is served with no operator
``PUT``, survives a full Core restart because the plugin republishes it, and
disappears when the plugin is deactivated.
"""

from __future__ import annotations

import asyncio
import shutil
import socket
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx
import pytest

from orbit.core.app import OrbitApp

pytestmark = pytest.mark.integration

_WAIT_TIMEOUT = 20.0
_PLUGIN_ID = "publication-demo"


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
        await asyncio.sleep(0.05)
        result = predicate()
        if isinstance(result, Awaitable):
            result = await result


@pytest.fixture
def orbit_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "orbit-home"
    monkeypatch.setenv("ORBIT_HOME", str(home))
    monkeypatch.delenv("ORBIT_PLUGINS_DIR", raising=False)
    plugins_dir = home / "plugins"
    plugins_dir.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).parents[1] / "fixtures" / "publishing_plugin"
    shutil.copytree(source, plugins_dir / _PLUGIN_ID, ignore=shutil.ignore_patterns("__pycache__"))
    return home


def _make_app(port: int) -> OrbitApp:
    from orbit.core.paths import resolve_orbit_paths

    return OrbitApp(
        resolve_orbit_paths(),
        overrides={"server": {"port": port}, "plugins": {"stop_timeout_seconds": 5.0}},
    )


async def _assert_served(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    """Wait until the active plugin has republished, then check idempotence.

    The plugin state alone is not enough: a durable ``active`` row can be read
    before the fresh activation republished the descriptor, so the served
    descriptor itself is the condition.
    """
    served: httpx.Response | None = None

    async def _is_served() -> bool:
        nonlocal served
        served = await client.get(
            f"/api/plugins/{_PLUGIN_ID}/ui/views/main/descriptor", headers=headers
        )
        return served.status_code == 200

    await _wait_until(_is_served)
    assert served is not None
    assert served.json()["state"]["message"] == "served by the active plugin"
    # The GET is idempotent: reading twice never bumps the revision.
    revision = served.json()["revision"]
    again = await client.get(f"/api/plugins/{_PLUGIN_ID}/ui/views/main/descriptor", headers=headers)
    assert again.json()["revision"] == revision


class TestViewPublication:
    async def test_restart_resume_and_deactivation(self, orbit_home: Path) -> None:
        _ = orbit_home
        first_port = _free_port()
        first = _make_app(first_port)
        await first.start()
        try:
            headers = {"Authorization": f"Bearer {first.loopback_token}"}
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{first_port}") as client:
                await _assert_served(client, headers)
        finally:
            await first.stop()

        # Full Core restart on the same home: the plugin is active again and
        # republishes from on_start; no operator PUT ever ran.
        second_port = _free_port()
        restarted = _make_app(second_port)
        await restarted.start()
        try:
            headers = {"Authorization": f"Bearer {restarted.loopback_token}"}
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{second_port}") as client:
                await _assert_served(client, headers)

                # A disabled plugin serves nothing.
                deactivate = await client.post(
                    f"/api/core/plugins/{_PLUGIN_ID}/deactivate", headers=headers
                )
                assert deactivate.status_code == 202, deactivate.text

                async def _is_disabled() -> bool:
                    detail = await client.get(f"/api/core/plugins/{_PLUGIN_ID}", headers=headers)
                    return detail.json().get("state") == "disabled"

                await _wait_until(_is_disabled)
                gone: httpx.Response | None = None

                async def _is_gone() -> bool:
                    nonlocal gone
                    gone = await client.get(
                        f"/api/plugins/{_PLUGIN_ID}/ui/views/main/descriptor", headers=headers
                    )
                    return gone.status_code == 404

                await _wait_until(_is_gone)
        finally:
            await restarted.stop()
