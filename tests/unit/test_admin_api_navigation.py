"""Unit tests of the navigation snapshot endpoint (prompt 04-08, écart
corrigé dans le périmètre 04-04).

The vertical slice must be able to open the UI Host **after** the Core has
already registered plugin views (the journey of `prompts/README.md` §6:
démarrage → découverte → … → l'utilisateur ouvre l'UI). The navigation
registry of the UI is otherwise fed only by the live
``ui.navigation.changed`` events, so a client connecting late would never
see the plugin pages (DEC-T13: reconciliation by GET, never an event
replay). ``GET /api/core/navigation`` returns the read-only snapshot of the
UiBridge (navigation metadata only, CUI-1502) plus the plugin states map.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.plugins.registry.states import PluginState
from orbit.core.plugins.registry.summary import PluginSummary
from orbit.core.ui.bridge import RegisteredView

pytestmark = pytest.mark.unit

_TOKEN = "test-loopback-token"


class FakeUiBridge:
    """Duck-typed UiBridge: only ``views()`` is consumed by the endpoint."""

    def __init__(self, views: tuple[RegisteredView, ...]) -> None:
        self._views = views

    def views(self, plugin_id: str | None = None) -> tuple[RegisteredView, ...]:
        if plugin_id is None:
            return self._views
        return tuple(view for view in self._views if view.plugin_id == plugin_id)


class FakePluginManager:
    def __init__(self, summaries: list[PluginSummary]) -> None:
        self._summaries = summaries

    def list_plugins(self) -> list[PluginSummary]:
        return list(self._summaries)


def _summary(plugin_id: str, state: PluginState) -> PluginSummary:
    return PluginSummary(
        plugin_id=plugin_id,
        name=plugin_id.title(),
        version="1.0.0",
        state=state,
        cause=None,
        execution_mode="in-process",
        installed_at="2026-12-02T10:00:00+00:00",
        state_changed_at="2026-12-02T10:01:00+00:00",
        folder_path=f"/plugins/{plugin_id}",
    )


def _view(plugin_id: str, view_id: str) -> RegisteredView:
    return RegisteredView(
        view_id=f"{plugin_id}.{view_id}",
        plugin_id=plugin_id,
        label="Hello World",
        icon="bot",
        route=f"/plugins/{plugin_id}/{view_id}",
        section="default",
        permission=None,
        title=None,
        description=None,
        shortcuts=(),
        ui_version="1.0.0",
    )


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {"http-server": "running", "plugin-manager": "running"}


@pytest.fixture
async def admin(tmp_path: Any) -> CoreAdminApi:
    bus = EventBus()
    await bus.start()
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=FakePluginManager(
            [
                _summary("hello-world", PluginState.ACTIVE),
                _summary("other", PluginState.DISABLED),
            ]
        ),  # type: ignore[arg-type]
        event_bus=bus,
        ui_bridge=FakeUiBridge((_view("hello-world", "main"),)),  # type: ignore[arg-type]
        plugins_data_dir=tmp_path / "data" / "plugins",
        started_at=datetime.now(UTC) - timedelta(seconds=12),
    )
    api._token_store._token = _TOKEN
    yield api  # type: ignore[misc]
    await bus.stop()


@pytest.fixture
def app(admin: CoreAdminApi) -> FastAPI:
    application = create_core_http_app(_Snapshot(), admin_api=admin)
    application.state.core_admin_api = admin
    return application


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_TOKEN}"}


class TestNavigationSnapshot:
    async def test_snapshot_requires_the_loopback_token(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/navigation")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"

    async def test_snapshot_returns_registered_views_and_states(self, app: FastAPI) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/core/navigation", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert [view["view_id"] for view in body["views"]] == ["hello-world.main"]
        view = body["views"][0]
        # Navigation metadata only (CUI-1502) — no view content.
        assert view["label"] == "Hello World"
        assert view["icon"] == "bot"
        assert view["route"] == "/plugins/hello-world/main"
        assert view["section"] == "default"
        assert view["ui_version"] == "1.0.0"
        assert body["plugins"] == {
            "hello-world": "active",
            "other": "disabled",
        }

    async def test_snapshot_without_ui_bridge_is_empty_but_valid(self, tmp_path: Any) -> None:
        bus = EventBus()
        await bus.start()
        try:
            api = CoreAdminApi(
                home=tmp_path,
                plugin_manager=FakePluginManager([]),  # type: ignore[arg-type]
                event_bus=bus,
                plugins_data_dir=tmp_path / "data" / "plugins",
                started_at=datetime.now(UTC),
            )
            api._token_store._token = _TOKEN
            application = create_core_http_app(_Snapshot(), admin_api=api)
            application.state.core_admin_api = api
            transport = httpx.ASGITransport(app=application)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.get("/api/core/navigation", headers=_headers())
            assert response.status_code == 200
            assert response.json() == {"views": [], "plugins": {}}
        finally:
            await bus.stop()
