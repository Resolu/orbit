"""CORS allowance for the Tauri desktop webview (prompt 13-02).

The desktop client is cross-origin to the loopback Core; these tests pin the
narrow allowlist and verify that authentication is unchanged.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app

TOKEN = "test-loopback-token"

pytestmark = pytest.mark.unit


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {"http-server": "running"}


class _PluginManager:
    def list_plugins(self) -> list[Any]:
        return []

    def get_state(self, plugin_id: str) -> Any:
        raise KeyError(plugin_id)

    def add(self, *args: Any, **kwargs: Any) -> None:
        return None

    def remove(self, *args: Any, **kwargs: Any) -> None:
        return None


@pytest.fixture
def app() -> FastAPI:
    return create_core_http_app(_Snapshot())


@pytest.fixture
async def authed_app(tmp_path: Path) -> Any:
    bus = EventBus()
    await bus.start()
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=_PluginManager(),  # type: ignore[arg-type]
        event_bus=bus,
        plugins_data_dir=tmp_path / "data",
        started_at=datetime.now(UTC),
    )
    api._token_store._token = TOKEN
    application = create_core_http_app(_Snapshot(), admin_api=api)
    application.state.core_admin_api = api
    yield application
    await bus.stop()


async def _get(app: FastAPI, path: str, headers: dict[str, str]) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, headers=headers)


async def _options(app: FastAPI, path: str, headers: dict[str, str]) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.options(path, headers=headers)


class TestTauriCors:
    async def test_allowed_desktop_origin_is_echoed(self, app: FastAPI) -> None:
        response = await _get(app, "/api/core/health", {"Origin": "tauri://localhost"})
        assert response.headers["access-control-allow-origin"] == "tauri://localhost"
        assert response.headers["vary"] == "Origin"

    async def test_webview_origin_on_windows_is_allowed(self, app: FastAPI) -> None:
        response = await _get(app, "/api/core/health", {"Origin": "http://tauri.localhost"})
        assert response.headers["access-control-allow-origin"] == "http://tauri.localhost"

    async def test_unknown_origin_gets_no_cors_header(self, app: FastAPI) -> None:
        response = await _get(app, "/api/core/health", {"Origin": "https://evil.example"})
        assert "access-control-allow-origin" not in response.headers

    async def test_preflight_is_answered_without_a_token(self, app: FastAPI) -> None:
        response = await _options(
            app,
            "/api/core/version",
            {
                "Origin": "tauri://localhost",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )
        assert response.status_code == 204
        assert response.headers["access-control-allow-origin"] == "tauri://localhost"
        assert "GET" in response.headers["access-control-allow-methods"]
        assert "Authorization" in response.headers["access-control-allow-headers"]

    async def test_preflight_from_unknown_origin_is_not_short_circuited(self, app: FastAPI) -> None:
        response = await _options(
            app,
            "/api/core/version",
            {
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert "access-control-allow-origin" not in response.headers

    async def test_authentication_is_still_required(self, authed_app: FastAPI) -> None:
        """The allowance never replaces the loopback token (API-AUTH-001)."""
        origin = {"Origin": "tauri://localhost"}
        denied = await _get(authed_app, "/api/core/version", origin)
        assert denied.status_code == 401
        assert denied.headers["access-control-allow-origin"] == "tauri://localhost"

        allowed = await _get(
            authed_app,
            "/api/core/version",
            {**origin, "Authorization": f"Bearer {TOKEN}"},
        )
        assert allowed.status_code == 200
