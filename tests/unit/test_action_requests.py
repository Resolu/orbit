"""Unit tests of the action-request lifecycle (prompt 09-02 §8, ui 13 §4/§5/§8).

Covers the state machine (CUI-1310), the single-answer idempotence
(CUI-1309), the Core expiration (CUI-1312), the emitter-only cancellation,
the persistent relay to a stopped plugin, the navigation-target validation
(CUI-1317/1318) and the survival across Core restarts (CUI-1311).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from orbit.core.events.bus import EventBus
from orbit.core.manifest.model import PluginManifest
from orbit.core.notifications import (
    ActionRequestForbiddenError,
    ActionRequestManager,
    ActionRequestStateError,
    ActionRequestTargetError,
    ActionRequestValidationError,
    NotificationAction,
    NotificationCenter,
    NotificationPriority,
    NotificationRequestState,
)
from orbit.core.permissions.audit import AuditLog
from orbit.core.storage.manager import StorageManager
from orbit.core.ui.bridge import UiBridge
from orbit.sdk.ui import NavigationView

pytestmark = pytest.mark.unit

PLUGIN = "demo-plugin"
ROUTE = f"/plugins/{PLUGIN}/main"
EXTRA_ROUTE = f"/plugins/{PLUGIN}/extra"
VIEW_PERMISSION = f"plugin.{PLUGIN}.view"


def _manifest(*, targets: tuple[str, ...] | None = (ROUTE,)) -> PluginManifest:
    ui: dict[str, Any] = {
        "version": "1.0.0",
        "navigation": [
            {"id": "main", "label": "Main", "icon": "bot", "route": ROUTE},
            {
                "id": "extra",
                "label": "Extra",
                "icon": "list",
                "route": EXTRA_ROUTE,
                "permission": VIEW_PERMISSION,
            },
        ],
    }
    if targets is not None:
        ui["notifications"] = [{"id": "requests", "targets": list(targets)}]
    return PluginManifest.from_dict(
        {
            "apiVersion": 1,
            "id": PLUGIN,
            "name": "Demo",
            "version": "0.1.0",
            "description": "Demo plugin.",
            "orbit": {"min": "0.1.0"},
            "sdk": {"min": "1.0.0"},
            "entry": {"module": "plugin", "factory": "create_plugin"},
            "ui": ui,
        }
    )


def _bridge(bus: EventBus, *, targets: tuple[str, ...] | None = (ROUTE,)) -> UiBridge:
    bridge = UiBridge(bus)
    bridge.prepare_plugin(PLUGIN, _manifest(targets=targets))
    bridge.register_view(
        PLUGIN,
        NavigationView(id="main", label="Main", icon="bot", route=ROUTE),
    )
    bridge.register_view(
        PLUGIN,
        NavigationView(
            id="extra",
            label="Extra",
            icon="list",
            route=EXTRA_ROUTE,
            permission=VIEW_PERMISSION,
        ),
    )
    return bridge


def _target(**overrides: Any) -> dict[str, Any]:
    target: dict[str, Any] = {
        "plugin_id": PLUGIN,
        "view_id": f"{PLUGIN}.main",
        "params": {"id": "42", "filter": "open"},
    }
    target.update(overrides)
    return target


def _actions() -> list[NotificationAction]:
    return [
        NotificationAction(id="allow", label="Allow", style="primary"),
        NotificationAction(id="deny", label="Deny", style="danger"),
    ]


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


def _manager(
    storage: StorageManager,
    center: NotificationCenter,
    bus: EventBus,
    *,
    bridge: UiBridge | None = None,
    active: dict[str, bool] | None = None,
    permission: dict[str, bool] | None = None,
    clock: datetime | None = None,
    audit_log: AuditLog | None = None,
) -> ActionRequestManager:
    active_state = active if active is not None else {PLUGIN: True}
    permission_state = permission if permission is not None else {}
    moment = clock or datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
    return ActionRequestManager(
        storage,
        center,
        bus,
        ui_bridge=bridge,
        permission_checker=lambda _consumer, capability: permission_state.get(capability, True),
        plugin_active=lambda plugin_id: active_state.get(plugin_id, False),
        audit_log=audit_log,
        clock=lambda: moment,
    )


def _create(
    manager: ActionRequestManager,
    *,
    context: dict[str, Any] | None = None,
    expires_at: str | None = None,
    source: str = f"plugin:{PLUGIN}",
) -> Any:
    return manager.create(
        source=source,
        title="Run a command?",
        body="rm -rf ./build",
        actions=_actions(),
        priority=NotificationPriority.CRITICAL,
        expires_at=expires_at,
        context=context,
    )


class TestCreation:
    async def test_request_is_persisted_pending_with_verified_source(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        manager = _manager(storage, center, bus)
        notification = _create(manager)

        record = manager.get(notification.id)
        assert record.state is NotificationRequestState.PENDING
        assert record.source == f"plugin:{PLUGIN}"
        assert record.emitter_plugin_id == PLUGIN
        assert center.get(notification.id).request_state is NotificationRequestState.PENDING
        assert [item.request_id for item in manager.list()] == [notification.id]

    async def test_create_requires_source_and_actions(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        manager = _manager(storage, center, bus)
        with pytest.raises(ActionRequestValidationError):
            manager.create(source="", title="x", actions=_actions())
        with pytest.raises(ActionRequestValidationError):
            manager.create(source=f"plugin:{PLUGIN}", title="x", actions=[])

    async def test_duplicate_action_ids_are_refused(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        manager = _manager(storage, center, bus)
        with pytest.raises(ActionRequestValidationError):
            manager.create(
                source=f"plugin:{PLUGIN}",
                title="x",
                actions=[
                    NotificationAction(id="a", label="A"),
                    NotificationAction(id="a", label="B"),
                ],
            )


class TestSingleAnswer:
    async def test_second_answer_is_idempotent_and_does_not_transition(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        manager = _manager(storage, center, bus)
        notification = _create(manager)

        first = manager.respond(
            notification.id, action_id="allow", accepted=True, answered_by="user"
        )
        second = manager.respond(
            notification.id, action_id="deny", accepted=False, answered_by="user"
        )

        assert first.changed is True
        assert first.request.state is NotificationRequestState.ACCEPTED
        assert first.request.action_id == "allow"
        assert second.changed is False
        assert second.request.state is NotificationRequestState.ACCEPTED
        assert second.request.action_id == "allow"
        stored = center.get(notification.id)
        assert stored.request_state is NotificationRequestState.ACCEPTED
        assert stored.answered_by == "user"
        assert stored.answered_at is not None
        assert manager.get(notification.id).relayed_at is not None

    async def test_unknown_action_is_refused(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        manager = _manager(storage, center, bus)
        notification = _create(manager)
        with pytest.raises(ActionRequestValidationError):
            manager.respond(notification.id, action_id="nope", accepted=True)
        assert manager.get(notification.id).state is NotificationRequestState.PENDING

    async def test_rejection_records_the_rejected_state(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        manager = _manager(storage, center, bus)
        notification = _create(manager)
        resolution = manager.respond(notification.id, action_id="deny", accepted=False)
        assert resolution.request.state is NotificationRequestState.REJECTED


class TestExpiration:
    async def test_expiration_transitions_and_notifies_emitter(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        moment = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
        manager = _manager(storage, center, bus, clock=moment)
        notification = _create(manager, expires_at=(moment - timedelta(minutes=1)).isoformat())

        expired = manager.expire_due()

        assert [item.request.request_id for item in expired] == [notification.id]
        assert manager.get(notification.id).state is NotificationRequestState.EXPIRED
        assert center.get(notification.id).request_state is NotificationRequestState.EXPIRED
        relayed = [
            event
            for event in bus.recent_events()
            if event.type == f"event.{PLUGIN}.notification.request.resolved"
        ]
        assert relayed and relayed[-1].data["state"] == "expired"
        # The answer is now refused: the request left pending (buttons invalid).
        late = manager.respond(notification.id, action_id="allow", accepted=True)
        assert late.changed is False
        assert late.request.state is NotificationRequestState.EXPIRED

    async def test_future_deadline_is_untouched(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        moment = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
        manager = _manager(storage, center, bus, clock=moment)
        notification = _create(manager, expires_at=(moment + timedelta(minutes=5)).isoformat())
        assert manager.expire_due() == []
        assert manager.get(notification.id).state is NotificationRequestState.PENDING


class TestCancellation:
    async def test_emitter_cancels_its_request(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        manager = _manager(storage, center, bus)
        notification = _create(manager)
        resolution = manager.cancel(notification.id, plugin_id=PLUGIN)
        assert resolution.changed is True
        assert resolution.request.state is NotificationRequestState.CANCELLED
        assert center.get(notification.id).request_state is NotificationRequestState.CANCELLED

    async def test_foreign_plugin_cannot_cancel_and_is_logged(
        self,
        storage: StorageManager,
        center: NotificationCenter,
        bus: EventBus,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        manager = _manager(storage, center, bus)
        notification = _create(manager)
        with caplog.at_level(logging.WARNING), pytest.raises(ActionRequestForbiddenError):
            manager.cancel(notification.id, plugin_id="intruder")
        assert manager.get(notification.id).state is NotificationRequestState.PENDING
        assert any("CUI-1310" in record.message for record in caplog.records)

    async def test_cancel_after_answer_is_refused(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        manager = _manager(storage, center, bus)
        notification = _create(manager)
        manager.respond(notification.id, action_id="allow", accepted=True)
        with pytest.raises(ActionRequestStateError):
            manager.cancel(notification.id, plugin_id=PLUGIN)
        assert manager.get(notification.id).state is NotificationRequestState.ACCEPTED


class TestRelay:
    async def test_stopped_plugin_keeps_the_response_queued(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        active = {PLUGIN: False}
        manager = _manager(storage, center, bus, active=active)
        notification = _create(manager)
        resolution = manager.respond(notification.id, action_id="allow", accepted=True)
        assert resolution.relayed is False
        assert manager.get(notification.id).relay_state == "pending"
        assert not [
            event
            for event in bus.recent_events()
            if event.type == f"event.{PLUGIN}.notification.request.resolved"
        ]

        active[PLUGIN] = True
        assert manager.flush_relays() == 1
        assert manager.get(notification.id).relay_state == "delivered"
        relayed = [
            event
            for event in bus.recent_events()
            if event.type == f"event.{PLUGIN}.notification.request.resolved"
        ]
        assert relayed[-1].data["request_id"] == notification.id
        assert relayed[-1].data["action_id"] == "allow"

    async def test_plugin_activation_replays_the_queued_relay(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        active = {PLUGIN: False}
        manager = _manager(storage, center, bus, active=active)
        await manager.start()
        try:
            notification = _create(manager)
            manager.respond(notification.id, action_id="allow", accepted=True)
            assert manager.get(notification.id).relay_state == "pending"

            active[PLUGIN] = True
            bus.publish(
                f"plugin.{PLUGIN}.state.changed",
                {"plugin_id": PLUGIN, "new_state": "active"},
                producer=bus.create_producer("test"),
            )
            await asyncio.sleep(0.05)
            assert manager.get(notification.id).relay_state == "delivered"
        finally:
            await manager.stop()


class TestTargetValidation:
    async def test_valid_target_resolves_to_the_registered_route(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        bridge = _bridge(bus)
        manager = _manager(storage, center, bus, bridge=bridge)
        notification = _create(manager, context={"target": _target()})
        record = manager.get(notification.id)
        assert record.target_valid is True
        resolved = manager.resolve_target(notification.id)
        assert resolved.route == ROUTE
        assert resolved.params == {"id": "42", "filter": "open"}

    @pytest.mark.parametrize(
        "context",
        [
            {"target": {"plugin_id": PLUGIN, "view_id": f"{PLUGIN}.missing"}},
            {"target": {"plugin_id": "other-plugin", "view_id": "other-plugin.main"}},
            {"target": "https://evil.example/steal"},
            {
                "target": {
                    "plugin_id": PLUGIN,
                    "view_id": f"{PLUGIN}.main",
                    "params": {"q": "x" * 300},
                }
            },
            {
                "target": {
                    "plugin_id": PLUGIN,
                    "view_id": f"{PLUGIN}.main",
                    "params": {"q": "<script>"},
                }
            },
            {"target": {"plugin_id": PLUGIN, "view_id": "/plugins/../etc/passwd"}},
        ],
    )
    async def test_invalid_targets_are_never_followed_but_stay_consultable(
        self,
        storage: StorageManager,
        center: NotificationCenter,
        bus: EventBus,
        context: dict[str, Any],
    ) -> None:
        bridge = _bridge(bus)
        manager = _manager(storage, center, bus, bridge=bridge)
        notification = _create(manager, context=context)
        record = manager.get(notification.id)
        assert record.target_valid is False
        assert record.target_error
        assert center.get(notification.id) is not None
        with pytest.raises(ActionRequestTargetError):
            manager.resolve_target(notification.id)

    async def test_undeclared_route_is_refused(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        bridge = _bridge(bus)
        manager = _manager(storage, center, bus, bridge=bridge)
        notification = _create(
            manager,
            context={
                "target": {
                    "plugin_id": PLUGIN,
                    "view_id": f"{PLUGIN}.extra",
                    "params": {},
                }
            },
        )
        assert manager.get(notification.id).target_valid is False
        with pytest.raises(ActionRequestTargetError, match=r"ui\.notifications"):
            manager.resolve_target(notification.id)

    async def test_view_permission_is_applied_at_resolution(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        bridge = _bridge(bus, targets=(ROUTE, EXTRA_ROUTE))
        denied = {VIEW_PERMISSION: False}
        manager = _manager(storage, center, bus, bridge=bridge, permission=denied)
        notification = _create(
            manager,
            context={"target": {"plugin_id": PLUGIN, "view_id": f"{PLUGIN}.extra"}},
        )
        with pytest.raises(ActionRequestTargetError, match="Not authorized"):
            manager.resolve_target(notification.id)

        allowed = {VIEW_PERMISSION: True}
        manager = _manager(storage, center, bus, bridge=bridge, permission=allowed)
        resolved = manager.resolve_target(notification.id)
        assert resolved.view_id == f"{PLUGIN}.extra"


class TestRestart:
    async def test_pending_request_and_history_survive_a_restart(self, tmp_path: Path) -> None:
        home = tmp_path / "home"
        bus = EventBus()
        await bus.start()
        first_storage = StorageManager(home)
        await first_storage.start()
        first_center = NotificationCenter(first_storage, bus)
        await first_center.start()
        first_manager = _manager(first_storage, first_center, bus)
        pending = _create(first_manager)
        await first_center.stop()
        await first_storage.stop()

        second_storage = StorageManager(home)
        await second_storage.start()
        try:
            second_center = NotificationCenter(second_storage, bus)
            await second_center.start()
            second_manager = _manager(second_storage, second_center, bus)
            assert second_manager.get(pending.id).state is NotificationRequestState.PENDING
            resolution = second_manager.respond(
                pending.id, action_id="allow", accepted=True, answered_by="user"
            )
            assert resolution.request.state is NotificationRequestState.ACCEPTED
            history = second_manager.get(pending.id)
            assert history.answered_by == "user"
            assert history.answered_at is not None
            assert history.action_id == "allow"
            await second_center.stop()
        finally:
            await second_storage.stop()
            await bus.stop()


class TestAudit:
    async def test_answer_and_foreign_cancel_are_audited(
        self, storage: StorageManager, center: NotificationCenter, bus: EventBus
    ) -> None:
        audit = AuditLog(storage)
        await audit.start()
        manager = _manager(storage, center, bus, audit_log=audit)
        notification = _create(manager)
        manager.respond(notification.id, action_id="allow", accepted=True, answered_by="user")
        with pytest.raises(ActionRequestForbiddenError):
            manager.cancel(notification.id, plugin_id="intruder")
        entries = audit.query(limit=10)
        actions = [entry.action for entry in entries]
        assert "notification.request.resolved" in actions
        assert "notification.request.cancelled" in actions
        denied = [entry for entry in entries if entry.result == "denied"]
        assert denied and denied[0].principal == "plugin:intruder"
