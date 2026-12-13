"""Unit tests of the ``/api/core/events`` WebSocket hub (prompt 04-04).

Core-side filtering (17 §1), DEC-T15 envelope, per-connection ``seq``,
heartbeat, bounded queue with slow-client disconnection (DEC-T13/T15),
``resume`` cursor and CUI-210 coalescing of ``state.changed`` bursts.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest

from orbit.core.api.events_ws import (
    CLOSE_TRY_AGAIN_LATER,
    CONNECTION_QUEUE_SIZE,
    UiEventFilter,
    UiEventHub,
    run_connection,
)
from orbit.core.events.bus import EventBus

pytestmark = pytest.mark.unit


async def _drain(connection: Any, websocket: FakeWebSocket) -> None:
    """Minimal sender loop mirroring :func:`run_connection`'s sender task."""
    while True:
        envelope = await connection.queue.get()
        await websocket.send_json(envelope.as_dict())


class FakeWebSocket:
    """Minimal starlette-WebSocket double (send_json/receive/close)."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.close_code: int | None = None
        self._receive: Callable[[], Any] | None = None

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)

    async def receive(self) -> dict[str, Any]:
        if self._receive is not None:
            return await self._receive()
        await asyncio.Event().wait()  # blocked until cancelled
        raise AssertionError("unreachable")  # pragma: no cover

    def close(self, code: int = 1000) -> None:
        self.close_code = code


@pytest.fixture
async def bus() -> EventBus:
    event_bus = EventBus()
    await event_bus.start()
    yield event_bus  # type: ignore[misc]
    await event_bus.stop()


def _publish(bus: EventBus, event_type: str, data: dict[str, Any]) -> None:
    bus.publish(event_type, data, producer=bus.create_producer("test"))


class TestCoreSideFilter:
    def test_ui_families_are_allowed(self) -> None:
        filter_ = UiEventFilter()
        assert filter_.allows("plugin.demo.state.changed")
        assert filter_.allows("plugin.demo.started")
        assert filter_.allows("plugin.demo.stopping")
        assert filter_.allows("plugin.demo.stopped")
        assert filter_.allows("plugin.demo.process_killed")
        assert filter_.allows("plugin.demo.health.changed")
        assert filter_.allows("ui.navigation.changed")
        assert filter_.allows("core.config.changed")
        assert filter_.allows("core.config.invalid")

    def test_authorization_and_capability_families_are_allowed(self) -> None:
        # 06-03: the /permissions (05-04) and /tools pages consume the
        # grant, access-request, capability-withdrawal (CUI-602) and tool
        # recommendation families live — they leave the Core.
        filter_ = UiEventFilter()
        assert filter_.allows("core.grant.changed")
        assert filter_.allows("core.access.request.created")
        assert filter_.allows("core.access.request.decided")
        assert filter_.allows("plugin.demo.capability.registered")
        assert filter_.allows("plugin.demo.capability.withdrawn")
        assert filter_.allows("core.tool.recommended")
        # 09-01 (UI-EVOL-01): the NotificationCenter families feed the bell
        # badge and the panel in real time (CUI-1303/1304).
        assert filter_.allows("core.notification.created")
        assert filter_.allows("core.notification.read")

    def test_everything_else_is_filtered_out(self) -> None:
        filter_ = UiEventFilter()
        assert not filter_.allows("event.demo.greeting")  # plugin business event
        assert not filter_.allows("tool.invoked")
        assert not filter_.allows("core.mcp.session.state")
        assert not filter_.allows("plugin.demo.custom")


class TestEnvelopeAndFanOut:
    async def test_allowed_event_reaches_the_client_in_dec_t15_envelope(
        self, bus: EventBus
    ) -> None:
        hub = UiEventHub(state_coalesce_seconds=0.01)
        hub.start(bus)
        websocket = FakeWebSocket()
        connection = hub.register(websocket)
        drain = asyncio.create_task(_drain(connection, websocket))
        try:
            _publish(
                bus,
                "plugin.demo.state.changed",
                {"plugin_id": "demo", "old_state": "installed", "new_state": "active"},
            )
            await asyncio.sleep(0.05)
        finally:
            drain.cancel()
            hub.unregister(connection)
            hub.stop()

        assert len(websocket.sent) == 1
        envelope = websocket.sent[0]
        assert set(envelope) == {"seq", "type", "ts", "payload"}
        assert envelope["seq"] == 1
        assert envelope["type"] == "plugin.demo.state.changed"
        assert envelope["payload"]["new_state"] == "active"
        # TIME-001: ISO 8601 UTC with offset.
        datetime.fromisoformat(envelope["ts"])
        assert envelope["ts"].endswith("+00:00")

    async def test_filtered_event_never_reaches_the_client(self, bus: EventBus) -> None:
        hub = UiEventHub(state_coalesce_seconds=0.01)
        hub.start(bus)
        websocket = FakeWebSocket()
        connection = hub.register(websocket)
        try:
            _publish(bus, "event.demo.greeting", {"text": "hello"})
            _publish(bus, "tool.invoked", {"tool_id": "t", "caller": "c"})
            await asyncio.sleep(0.05)
        finally:
            hub.unregister(connection)
            hub.stop()

        assert websocket.sent == []

    async def test_seq_is_monotonic_per_connection(self, bus: EventBus) -> None:
        hub = UiEventHub(state_coalesce_seconds=0.01)
        hub.start(bus)
        websocket = FakeWebSocket()
        connection = hub.register(websocket)
        drain = asyncio.create_task(_drain(connection, websocket))
        try:
            _publish(bus, "plugin.demo.started", {"plugin_id": "demo"})
            _publish(
                bus,
                "ui.navigation.changed",
                {
                    "operation": "added",
                    "plugin_id": "demo",
                    "view_id": "demo.panel",
                    "label": "Panel",
                    "icon": "puzzle",
                    "route": "/plugins/demo/panel",
                    "section": "default",
                    "ui_version": "1.0",
                },
            )
            await asyncio.sleep(0.05)
        finally:
            drain.cancel()
            hub.unregister(connection)
            hub.stop()

        assert [message["seq"] for message in websocket.sent] == [1, 2]

    async def test_resume_cursor_continues_numbering_without_replay(self, bus: EventBus) -> None:
        hub = UiEventHub(state_coalesce_seconds=0.01)
        hub.start(bus)
        websocket = FakeWebSocket()
        connection = hub.register(websocket, last_seq=41)
        drain = asyncio.create_task(_drain(connection, websocket))
        try:
            _publish(bus, "plugin.demo.started", {"plugin_id": "demo"})
            await asyncio.sleep(0.05)
        finally:
            drain.cancel()
            hub.unregister(connection)
            hub.stop()

        assert websocket.sent[0]["seq"] == 42  # numbering continues, no replay


class TestCoalescing:
    async def test_state_changed_bursts_are_coalesced_per_plugin(self, bus: EventBus) -> None:
        hub = UiEventHub(state_coalesce_seconds=0.05)
        hub.start(bus)
        websocket = FakeWebSocket()
        connection = hub.register(websocket)
        drain = asyncio.create_task(_drain(connection, websocket))
        try:
            for state in ("loading", "starting", "active"):
                _publish(
                    bus,
                    "plugin.demo.state.changed",
                    {"plugin_id": "demo", "old_state": None, "new_state": state},
                )
            await asyncio.sleep(0.15)
        finally:
            drain.cancel()
            hub.unregister(connection)
            hub.stop()

        payloads = [message["payload"]["new_state"] for message in websocket.sent]
        assert payloads == ["active"]  # only the latest state within the window

    async def test_different_plugins_are_not_coalesced_together(self, bus: EventBus) -> None:
        hub = UiEventHub(state_coalesce_seconds=0.05)
        hub.start(bus)
        websocket = FakeWebSocket()
        connection = hub.register(websocket)
        drain = asyncio.create_task(_drain(connection, websocket))
        try:
            for plugin_id in ("a", "b"):
                _publish(
                    bus,
                    f"plugin.{plugin_id}.state.changed",
                    {"plugin_id": plugin_id, "new_state": "active"},
                )
            await asyncio.sleep(0.15)
        finally:
            drain.cancel()
            hub.unregister(connection)
            hub.stop()

        assert {message["payload"]["plugin_id"] for message in websocket.sent} == {"a", "b"}


class TestBackpressure:
    async def test_slow_client_is_disconnected_with_1013(self, bus: EventBus) -> None:
        hub = UiEventHub(state_coalesce_seconds=0.01)
        hub.start(bus)
        websocket = FakeWebSocket()
        connection = hub.register(websocket)
        # Saturate the queue manually: the client is not draining.
        for index in range(CONNECTION_QUEUE_SIZE):
            connection.queue.put_nowait(
                type("E", (), {"seq": index, "as_dict": lambda self=None: {}})()  # type: ignore[misc]
            )
        try:
            _publish(bus, "plugin.demo.started", {"plugin_id": "demo"})
            await asyncio.sleep(0.05)  # let the bus deliver to the hub
        finally:
            hub.stop()

        assert websocket.close_code == CLOSE_TRY_AGAIN_LATER
        assert hub.connection_count == 0


class TestHeartbeatAndConnection:
    async def test_heartbeat_is_emitted_periodically(self, bus: EventBus) -> None:
        hub = UiEventHub()
        hub.start(bus)
        websocket = FakeWebSocket()
        connection = hub.register(websocket)
        serve_task = asyncio.create_task(
            run_connection(connection, heartbeat_seconds=0.05, hub=hub)
        )
        try:
            await asyncio.sleep(0.2)
        finally:
            serve_task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await serve_task
            hub.unregister(connection)
            hub.stop()

        heartbeats = [message for message in websocket.sent if message["type"] == "heartbeat"]
        assert len(heartbeats) >= 2
        assert all(set(message) == {"seq", "type", "ts", "payload"} for message in heartbeats)
        # Heartbeats share the monotonic seq space of the connection.
        assert [message["seq"] for message in heartbeats] == sorted(
            message["seq"] for message in heartbeats
        )

    async def test_resume_message_from_client_is_handled(self, bus: EventBus) -> None:
        hub = UiEventHub()
        hub.start(bus)
        websocket = FakeWebSocket()
        connection = hub.register(websocket)

        async def client_says_resume() -> dict[str, Any]:
            await asyncio.sleep(0.05)
            return {"type": "websocket.receive", "text": '{"type": "resume", "last_seq": 7}'}

        websocket._receive = client_says_resume
        serve_task = asyncio.create_task(
            run_connection(connection, heartbeat_seconds=30.0, hub=hub)
        )
        try:
            await asyncio.sleep(0.15)
            # The cursor is applied: the next event will be seq 8.
            assert connection.next_seq == 8
        finally:
            serve_task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await serve_task
            hub.unregister(connection)
            hub.stop()

    async def test_double_start_is_refused(self, bus: EventBus) -> None:
        hub = UiEventHub()
        hub.start(bus)
        try:
            with pytest.raises(RuntimeError, match="already started"):
                hub.start(bus)
        finally:
            hub.stop()

    async def test_stop_disconnects_every_client(self, bus: EventBus) -> None:
        hub = UiEventHub()
        hub.start(bus)
        websockets = [FakeWebSocket() for _ in range(3)]
        connections = [hub.register(websocket) for websocket in websockets]

        hub.stop()

        assert all(ws.close_code == 1000 for ws in websockets)
        assert hub.connection_count == 0
        for connection in connections:
            hub.unregister(connection)
