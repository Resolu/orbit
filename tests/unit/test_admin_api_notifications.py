"""Unit tests of the notification administration endpoints (prompt 09-01
task 10, ui 13 §2, CUI-1303/1305): list with filters and pagination, single
and global read marking with the ``core.notification.read`` publication,
counters and the explicit unwired answer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.notifications import (
    NotificationCenter,
    NotificationLevel,
    NotificationPriority,
)
from orbit.core.storage.manager import StorageManager

_TOKEN = "test-loopback-token"


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {}


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


@pytest.fixture
async def bus() -> EventBus:
    event_bus = EventBus()
    await event_bus.start()
    yield event_bus
    await event_bus.stop()


@pytest.fixture
async def center(storage: StorageManager, bus: EventBus) -> NotificationCenter:
    notification_center = NotificationCenter(storage, bus)
    await notification_center.start()
    yield notification_center
    await notification_center.stop()


@pytest.fixture
async def admin(tmp_path: Path, bus: EventBus, center: NotificationCenter) -> CoreAdminApi:
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=Any,  # type: ignore[arg-type]
        event_bus=bus,
        plugins_data_dir=tmp_path / "data" / "plugins",
        notification_center=center,
    )
    api._token_store._token = _TOKEN
    return api


@pytest.fixture
def app(admin: CoreAdminApi) -> FastAPI:
    application = create_core_http_app(_Snapshot(), admin_api=admin)
    application.state.core_admin_api = admin
    return application


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_TOKEN}"}


async def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


class TestListNotifications:
    async def test_list_projects_persisted_notifications(
        self, app: FastAPI, center: NotificationCenter
    ) -> None:
        center.emit(source="plugin:ci-monitor", title="Build failed", level=NotificationLevel.ERROR)
        async with await _client(app) as client:
            response = await client.get("/api/core/notifications", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert len(body["items"]) == 1
        assert body["items"][0]["source"] == "plugin:ci-monitor"
        assert body["items"][0]["read"] is False
        assert body["unread_count"] == 1

    async def test_filters_by_priority_and_source(
        self, app: FastAPI, center: NotificationCenter
    ) -> None:
        center.emit(source="plugin:a", title="low one", priority=NotificationPriority.LOW)
        center.emit(source="plugin:b", title="critical one", priority=NotificationPriority.CRITICAL)
        async with await _client(app) as client:
            by_priority = await client.get(
                "/api/core/notifications",
                params={"priority": "critical"},
                headers=_headers(),
            )
            by_source = await client.get(
                "/api/core/notifications",
                params={"source": "plugin:a"},
                headers=_headers(),
            )
        assert [item["title"] for item in by_priority.json()["items"]] == ["critical one"]
        assert [item["title"] for item in by_source.json()["items"]] == ["low one"]

    async def test_pagination_returns_a_cursor(
        self, app: FastAPI, center: NotificationCenter
    ) -> None:
        levels = (NotificationLevel.INFO, NotificationLevel.SUCCESS, NotificationLevel.WARNING)
        for index, level in enumerate(levels):
            center.emit(source="plugin:a", title=f"n{index}", level=level)
        async with await _client(app) as client:
            first = await client.get(
                "/api/core/notifications", params={"limit": 2}, headers=_headers()
            )
            cursor = first.json()["next_cursor"]
            assert cursor is not None
            second = await client.get(
                "/api/core/notifications",
                params={"limit": 2, "cursor": cursor},
                headers=_headers(),
            )
        assert len(first.json()["items"]) == 2
        assert len(second.json()["items"]) == 1
        assert second.json()["next_cursor"] is None


class TestReadMarking:
    async def test_mark_one_read_publishes_event_and_updates_counter(
        self, app: FastAPI, center: NotificationCenter, bus: EventBus
    ) -> None:
        notification = center.emit(source="plugin:a", title="hello")
        async with await _client(app) as client:
            response = await client.post(
                f"/api/core/notifications/{notification.id}/read", headers=_headers()
            )

        assert response.status_code == 200
        body = response.json()
        assert body["notification"]["read"] is True
        assert body["unread_count"] == 0
        read_events = [
            event for event in bus.recent_events() if event.type == "core.notification.read"
        ]
        assert read_events
        assert read_events[-1].data["notification_ids"] == [notification.id]

    async def test_mark_all_read_is_global(self, app: FastAPI, center: NotificationCenter) -> None:
        first = center.emit(source="plugin:a", title="one")
        second = center.emit(source="plugin:b", title="two")
        async with await _client(app) as client:
            response = await client.post("/api/core/notifications/read-all", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert sorted(body["marked"]) == sorted([first.id, second.id])
        assert body["unread_count"] == 0
        assert center.unread_count() == 0

    async def test_unknown_notification_answers_404(self, app: FastAPI) -> None:
        async with await _client(app) as client:
            response = await client.post(
                "/api/core/notifications/does-not-exist/read", headers=_headers()
            )
        assert response.status_code == 404


class TestUnwired:
    async def test_unwired_center_answers_capability_unavailable(
        self, tmp_path: Path, bus: EventBus
    ) -> None:
        api = CoreAdminApi(
            home=tmp_path,
            plugin_manager=Any,  # type: ignore[arg-type]
            event_bus=bus,
            plugins_data_dir=tmp_path / "data" / "plugins",
        )
        api._token_store._token = _TOKEN
        application = create_core_http_app(_Snapshot(), admin_api=api)
        application.state.core_admin_api = api
        async with await _client(application) as client:
            response = await client.get("/api/core/notifications", headers=_headers())
        assert response.status_code == 503
