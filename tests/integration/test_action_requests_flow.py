"""Integration tests of the action-request flow (prompt 09-02 §8).

A plugin creates a request through ``ctx.ui.notify.request`` (SDK proxy), the
Core persists it pending, the human answers through the administration API,
the Core records the single answer, publishes ``core.notification.request.
resolved`` and relays the response to the emitter, and the notification detail
keeps the decision history. The second answer is idempotent.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.notifications import (
    ActionRequestManager,
    NotificationCenter,
    NotificationRequestState,
)
from orbit.core.sdkhost.providers import SdkUiProvider
from orbit.core.storage.manager import StorageManager
from orbit.core.ui.bridge import UiBridge
from orbit.sdk import PluginContext
from orbit.sdk._host import SdkProviders

pytestmark = pytest.mark.integration

_TOKEN = "test-loopback-token"
_PLUGIN = "demo-plugin"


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
def bridge(bus: EventBus) -> UiBridge:
    return UiBridge(bus)


@pytest.fixture
async def manager(
    storage: StorageManager, center: NotificationCenter, bus: EventBus, bridge: UiBridge
) -> ActionRequestManager:
    requests = ActionRequestManager(
        storage,
        center,
        bus,
        ui_bridge=bridge,
        plugin_active=lambda _plugin_id: True,
    )
    await requests.start()
    yield requests
    await requests.stop()


@pytest.fixture
def admin(
    tmp_path: Path,
    bus: EventBus,
    center: NotificationCenter,
    manager: ActionRequestManager,
) -> CoreAdminApi:
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=Any,  # type: ignore[arg-type]
        event_bus=bus,
        plugins_data_dir=tmp_path / "data" / "plugins",
        notification_center=center,
        action_request_manager=manager,
    )
    api._token_store._token = _TOKEN
    return api


@pytest.fixture
def app(admin: CoreAdminApi) -> FastAPI:
    application = create_core_http_app(_Snapshot(), admin_api=admin)
    application.state.core_admin_api = admin
    return application


def _context(
    center: NotificationCenter, bridge: UiBridge, manager: ActionRequestManager
) -> PluginContext:
    return PluginContext(
        plugin_id=_PLUGIN,
        plugin_version="1.0.0",
        instance_id="instance-1",
        providers=SdkProviders(ui=SdkUiProvider(bridge, center, manager)),
    )


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_TOKEN}"}


async def test_full_cycle_request_answer_relay_and_history(
    center: NotificationCenter,
    bridge: UiBridge,
    manager: ActionRequestManager,
    bus: EventBus,
    app: FastAPI,
) -> None:
    received: list[dict[str, Any]] = []
    unsubscribe = bus.subscribe(
        f"event.{_PLUGIN}.notification.request.resolved",
        lambda event: received.append(dict(event.data)),
        consumer=f"plugin.{_PLUGIN}",
    )
    context = _context(center, bridge, manager)
    request_id = context.ui.notify.request(
        title="Run a command?",
        body="rm -rf ./build",
        priority="critical",
        actions=[
            {"id": "allow", "label": "Allow", "style": "primary"},
            {"id": "deny", "label": "Deny", "style": "danger"},
        ],
    )

    stored = center.get(request_id)
    assert stored.request_state is NotificationRequestState.PENDING
    assert stored.source == f"plugin:{_PLUGIN}"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            f"/api/core/notifications/requests/{request_id}/respond",
            json={"action_id": "allow", "decision": "accepted", "answered_by": "user"},
            headers=_headers(),
        )
        detail = await client.get(
            f"/api/core/notifications/requests/{request_id}", headers=_headers()
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["changed"] is True
    assert body["relayed"] is True
    assert body["request"]["state"] == "accepted"
    assert body["request"]["action_id"] == "allow"
    assert body["request"]["relay_state"] == "delivered"

    assert center.get(request_id).request_state is NotificationRequestState.ACCEPTED
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["answered_by"] == "user"
    assert detail_body["answered_at"] is not None
    assert detail_body["notification"]["answered_by"] == "user"

    await asyncio.sleep(0.05)
    resolved = [
        event for event in bus.recent_events() if event.type == "core.notification.request.resolved"
    ]
    assert resolved and resolved[-1].data["action_id"] == "allow"
    assert received and received[-1]["request_id"] == request_id
    assert received[-1]["action_id"] == "allow"
    assert received[-1]["state"] == "accepted"
    unsubscribe()


async def test_second_answer_is_idempotent(
    center: NotificationCenter,
    bridge: UiBridge,
    manager: ActionRequestManager,
    app: FastAPI,
) -> None:
    context = _context(center, bridge, manager)
    request_id = context.ui.notify.request(
        title="Delete?",
        actions=[{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}],
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = await client.post(
            f"/api/core/notifications/requests/{request_id}/respond",
            json={"action_id": "yes", "decision": "accepted"},
            headers=_headers(),
        )
        second = await client.post(
            f"/api/core/notifications/requests/{request_id}/respond",
            json={"action_id": "no", "decision": "rejected"},
            headers=_headers(),
        )

    assert first.json()["changed"] is True
    assert second.status_code == 200
    assert second.json()["changed"] is False
    assert second.json()["request"]["state"] == "accepted"
    assert second.json()["request"]["action_id"] == "yes"
    assert manager.get(request_id).state is NotificationRequestState.ACCEPTED


async def test_unknown_request_answers_404(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/core/notifications/requests/does-not-exist/respond",
            json={"action_id": "x", "decision": "accepted"},
            headers=_headers(),
        )
    assert response.status_code == 404


async def test_listing_by_state(
    center: NotificationCenter,
    bridge: UiBridge,
    manager: ActionRequestManager,
    app: FastAPI,
) -> None:
    context = _context(center, bridge, manager)
    first = context.ui.notify.request(title="One", actions=[{"id": "ok", "label": "OK"}])
    second = context.ui.notify.request(title="Two", actions=[{"id": "ok", "label": "OK"}])
    manager.respond(first, action_id="ok", accepted=True)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        pending = await client.get(
            "/api/core/notifications/requests",
            params={"state": "pending"},
            headers=_headers(),
        )
        accepted = await client.get(
            "/api/core/notifications/requests",
            params={"state": "accepted"},
            headers=_headers(),
        )

    assert [item["request_id"] for item in pending.json()["items"]] == [second]
    assert [item["request_id"] for item in accepted.json()["items"]] == [first]
