"""Integration tests of the plugin-view descriptor contract (prompts
03-06 §5.2 and 04-07) on a real bootstrap: publication (PUT), serving
(GET source of truth), authentication, revision conflicts, the closed
failure of ``invoke`` and the plugin i18n catalogue endpoint."""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from orbit.core.app import OrbitApp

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
        from orbit.core.paths import resolve_orbit_paths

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


DESCRIPTOR: dict[str, Any] = {
    "format": "orbit.view/1",
    "view_id": "hello-world.main",
    "revision": 1,
    "locale": "en",
    "state": {"greeting": "Hello from Orbit!", "activations": 1, "ready": True},
    "root": {
        "id": "main-panel",
        "type": "Panel",
        "variant": "standard",
        "children": [
            {
                "id": "title",
                "type": "Text",
                "variant": "title-md",
                "text": {"key": "view.main.title"},
            },
        ],
    },
}


class TestPluginViewContract:
    async def test_descriptor_publish_and_serve(self, running_app: OrbitApp, port: int) -> None:
        app = running_app
        headers = {"Authorization": f"Bearer {app.loopback_token}"}
        base_url = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(base_url=base_url) as client:

            async def _is_active() -> bool:
                response = await client.get("/api/core/plugins/hello-world", headers=headers)
                return response.json().get("state") == "active"

            await _wait_until(_is_active)
            # 401 without a token (API-AUTH-001).
            anonymous = await client.get("/api/plugins/hello-world/ui/views/main/descriptor")
            assert anonymous.status_code == 401

            # 404 while nothing is published.
            missing = await client.get(
                "/api/plugins/hello-world/ui/views/main/descriptor", headers=headers
            )
            assert missing.status_code == 404

            # PUT publishes the validated descriptor.
            published = await client.put(
                "/api/plugins/hello-world/ui/views/main/descriptor",
                headers={**headers, "Content-Type": "application/json"},
                content=json.dumps(DESCRIPTOR),
            )
            assert published.status_code == 200

            # GET serves the same document (source of truth).
            served = await client.get(
                "/api/plugins/hello-world/ui/views/main/descriptor", headers=headers
            )
            assert served.status_code == 200
            assert served.json()["state"]["greeting"] == "Hello from Orbit!"

            # A non-increasing revision answers 409 (never a silent overwrite).
            conflict = await client.put(
                "/api/plugins/hello-world/ui/views/main/descriptor",
                headers={**headers, "Content-Type": "application/json"},
                content=json.dumps(DESCRIPTOR),
            )
            assert conflict.status_code == 409

            # An unknown node type is rejected with the common error format.
            invalid = json.loads(json.dumps(DESCRIPTOR))
            invalid["root"]["children"].append(
                {"id": "evil", "type": "Html", "variant": "raw", "html": "<script>"}
            )
            refused = await client.put(
                "/api/plugins/hello-world/ui/views/main/descriptor",
                headers={**headers, "Content-Type": "application/json"},
                content=json.dumps(invalid),
            )
            assert refused.status_code == 422
            assert refused.json()["error"]["code"] == "VALIDATION_FAILED"

    async def test_invoke_unknown_action_is_a_typed_refusal(
        self, running_app: OrbitApp, port: int
    ) -> None:
        app = running_app
        headers = {"Authorization": f"Bearer {app.loopback_token}"}
        base_url = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(base_url=base_url) as client:

            async def _is_active() -> bool:
                detail = await client.get("/api/core/plugins/hello-world", headers=headers)
                return detail.json().get("state") == "active"

            await _wait_until(_is_active)
            published = await client.put(
                "/api/plugins/hello-world/ui/views/main/descriptor",
                headers={**headers, "Content-Type": "application/json"},
                content=json.dumps(DESCRIPTOR),
            )
            assert published.status_code == 200
            response = await client.post(
                "/api/plugins/hello-world/ui/invoke",
                headers={**headers, "Content-Type": "application/json"},
                content=json.dumps(
                    {
                        "view_id": "hello-world.main",
                        "action": "refresh",
                        "invocation_id": "9c3f1b2a-4d6e-4a2f-9b41-8f0c2f1e7a55",
                        "args": {},
                    }
                ),
            )
            # 15-06: the registry is wired, but this descriptor declares no
            # action named "refresh": a typed NOT_FOUND, never a hang.
            assert response.status_code == 404
            assert response.json()["error"]["code"] == "NOT_FOUND"

    async def test_i18n_catalog_endpoint_serves_plugin_assets(
        self, running_app: OrbitApp, port: int
    ) -> None:
        app = running_app
        headers = {"Authorization": f"Bearer {app.loopback_token}"}
        base_url = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(base_url=base_url) as client:
            response = await client.get("/api/plugins/hello-world/ui/i18n/en", headers=headers)
            assert response.status_code == 200
            catalog = response.json()
            assert catalog.get("view.main.label") == "Hello World"
            unknown = await client.get("/api/plugins/hello-world/ui/i18n/xx", headers=headers)
            assert unknown.status_code == 404
