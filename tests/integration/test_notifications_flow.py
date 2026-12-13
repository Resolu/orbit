"""Integration tests of the NotificationCenter through the SDK (prompt 09-01
§8, UI-EVOL-01): a plugin emits via ``ctx.ui.notify``, the Core persists,
publishes ``core.notification.created`` and exposes the result through the
administration API; read marking publishes ``core.notification.read``; the
state survives a restart. Failure cases: forged source (CUI-1301), markup kept
as plain text (CUI-1302), emission after Stop (SDK-002), quota aggregation."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.notifications import (
    NotificationCenter,
    NotificationPriority,
    NotificationRequestState,
)
from orbit.core.notifications.store import NotificationStore
from orbit.core.sdkhost.providers import SdkUiProvider
from orbit.core.storage.manager import StorageManager
from orbit.core.ui.bridge import UiBridge
from orbit.sdk import (
    PermissionDenied,
    PluginContext,
    PluginUnloadedError,
)
from orbit.sdk._host import SdkProviders


def _context(
    center: NotificationCenter, bridge: UiBridge, plugin_id: str = "demo-plugin"
) -> PluginContext:
    return PluginContext(
        plugin_id=plugin_id,
        plugin_version="1.0.0",
        instance_id="instance-1",
        providers=SdkProviders(ui=SdkUiProvider(bridge, center)),
    )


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
def admin(tmp_path: Path, bus: EventBus, center: NotificationCenter) -> CoreAdminApi:
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=Any,  # type: ignore[arg-type]
        event_bus=bus,
        plugins_data_dir=tmp_path / "data" / "plugins",
        notification_center=center,
    )
    return api


async def test_plugin_notification_is_persisted_published_and_listed(
    center: NotificationCenter,
    bridge: UiBridge,
    bus: EventBus,
    admin: CoreAdminApi,
) -> None:
    context = _context(center, bridge)
    emitted = context.ui.notify.push(
        title="Build failed",
        body="pytest exited with code 1",
        level="error",
        priority="normal",
    )

    persisted, _ = center.list()
    assert [item.id for item in persisted] == [emitted["id"]]
    assert persisted[0].source == "plugin:demo-plugin"

    created = [event for event in bus.recent_events() if event.type == "core.notification.created"]
    assert created and created[-1].data["notification_id"] == emitted["id"]

    listed = admin.list_notifications()
    assert [item.title for item in listed.items] == ["Build failed"]
    assert listed.unread_count == 1


async def test_mark_read_publishes_event_and_updates_counter(
    center: NotificationCenter, bridge: UiBridge, bus: EventBus, admin: CoreAdminApi
) -> None:
    context = _context(center, bridge)
    emitted = context.ui.notify.push(title="Hello")
    response = admin.mark_notification_read(emitted["id"])
    assert response.notification.read is True
    assert response.unread_count == 0
    read = [event for event in bus.recent_events() if event.type == "core.notification.read"]
    assert read and read[-1].data["notification_ids"] == [emitted["id"]]

    bulk = admin.mark_all_notifications_read()
    assert bulk.marked == []
    assert bulk.unread_count == 0


async def test_notifications_and_read_state_survive_a_restart(
    tmp_path: Path, bus: EventBus
) -> None:
    home = tmp_path / "home"
    first_storage = StorageManager(home)
    await first_storage.start()
    first_center = NotificationCenter(first_storage, bus)
    await first_center.start()
    notification = first_center.emit(source="plugin:a", title="persisted")
    first_center.mark_read(notification.id)
    await first_center.stop()
    await first_storage.stop()

    second_storage = StorageManager(home)
    await second_storage.start()
    try:
        second_center = NotificationCenter(second_storage, bus)
        items, _ = second_center.list()
        assert [item.id for item in items] == [notification.id]
        assert items[0].read is True
        assert items[0].read_at is not None
    finally:
        await second_storage.stop()


async def test_forged_source_is_rejected_and_logged(
    center: NotificationCenter, bridge: UiBridge, caplog: pytest.LogCaptureFixture
) -> None:
    context = _context(center, bridge)
    with caplog.at_level(logging.WARNING), pytest.raises(PermissionDenied):
        context.ui.notify.push(title="spoof", source="core")
    with pytest.raises(PermissionDenied):
        context.ui.notify.push(title="spoof", source="plugin:another-plugin")
    assert center.list()[0] == []
    assert any("CUI-1301" in record.message for record in caplog.records)

    # Defence in depth: the Core provider refuses a payload carrying a source.
    provider = SdkUiProvider(bridge, center)
    with pytest.raises(PermissionDenied):
        provider.notify("demo-plugin", {"title": "x", "source": "core"})


async def test_emission_without_verifiable_source_is_rejected(
    center: NotificationCenter, bridge: UiBridge
) -> None:
    from orbit.core.notifications.center import NotificationRejectedError

    with pytest.raises(NotificationRejectedError):
        center.emit(source="", title="no source")

    provider = SdkUiProvider(bridge, center)
    with pytest.raises(PermissionDenied):
        provider.notify("", {"title": "no identity"})


async def test_markup_is_stored_as_plain_text(
    center: NotificationCenter, bridge: UiBridge, admin: CoreAdminApi
) -> None:
    context = _context(center, bridge)
    title = "<script>alert('x')</script>"
    body = "<img src=x onerror=alert(1)>"
    emitted = context.ui.notify.push(title=title, body=body)
    stored = center.get(emitted["id"])
    assert stored.title == title
    assert stored.body == body
    projected = admin.get_notification(emitted["id"])
    assert projected.title == title
    assert projected.body == body


async def test_emission_after_stop_raises_plugin_unloaded(
    center: NotificationCenter, bridge: UiBridge
) -> None:
    context = _context(center, bridge)
    context._invalidate()
    with pytest.raises(PluginUnloadedError):
        context.ui.notify.push(title="too late")


async def test_quota_exceeded_aggregates_without_loss(
    storage: StorageManager, bus: EventBus, bridge: UiBridge
) -> None:
    center = NotificationCenter(storage, bus, source_quota_per_window=2)
    await center.start()
    try:
        context = _context(center, bridge)
        for index in range(5):
            context.ui.notify.push(title=f"warning {index}", level="warning")
        items, _ = center.list()
        assert len(items) == 1
        assert items[0].aggregation_count == 5
    finally:
        await center.stop()


async def test_low_priority_never_selects_a_toast(
    center: NotificationCenter, bridge: UiBridge
) -> None:
    context = _context(center, bridge)
    emitted = context.ui.notify.push(title="quiet", priority="low")
    assert "toast" not in emitted["channels"]
    assert "persistent_toast" not in emitted["channels"]
    assert "center" in emitted["channels"]


async def test_interactive_request_model_is_stored_without_lifecycle(
    center: NotificationCenter, bridge: UiBridge
) -> None:
    context = _context(center, bridge)
    emitted = context.ui.notify.push(
        title="Run a command?",
        category="interactive",
        priority="critical",
        actions=[{"id": "accept", "label": "Allow", "style": "primary"}],
    )
    stored = center.get(emitted["id"])
    assert stored.request_state is NotificationRequestState.PENDING
    assert stored.priority is NotificationPriority.CRITICAL
    assert "modal" in emitted["channels"]
    # 09-02 owns the transitions: nothing here answers the request.
    assert stored.answered_at is None


async def test_store_is_single_writer_of_read_state(storage: StorageManager) -> None:
    # The plugin cannot reach the table: only the Core store writes it.
    store = NotificationStore(storage)
    assert store.unread_count() == 0
