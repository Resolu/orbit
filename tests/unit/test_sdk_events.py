"""Unit tests of ``ctx.events`` (prompt 03-01, arch. 07 §3.6, CORE-005,
ARCH-004): authorization by the PermissionManager (prompt 05-02, arch. 12
§3 — the own-space exception and the default refusals), handler isolation,
stamped envelope, SDK-002."""

from __future__ import annotations

import asyncio
from pathlib import Path
from collections.abc import AsyncIterator

import pytest

from orbit.core.events.bus import EventBus
from orbit.core.permissions.audit import AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.manager import PermissionManager
from orbit.core.sdkhost.providers import SdkEventProvider
from orbit.core.storage.manager import StorageManager
from orbit.sdk._host import SdkProviders
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import PermissionDenied, PluginUnloadedError

from sdk_fakes import FakeEventProvider

PLUGIN_ID = "fake-plugin"


class EventsPermissionStack:
    """Real permission layer (storage + registers + manager) for the event
    authorization tests: the SdkEventProvider is exercised against the true
    policy engine, not a stub."""

    def __init__(self, home: Path) -> None:
        self.storage = StorageManager(home)
        self.audit = AuditLog(self.storage)
        self.capabilities = CapabilityRegistry(self.storage)
        self.authorization = AuthorizationRegistry(self.storage, self.audit)
        self.manager = PermissionManager(
            capability_registry=self.capabilities,
            authorization_registry=self.authorization,
            audit_log=self.audit,
        )

    async def start(self) -> None:
        await self.storage.start()
        await self.audit.start()
        await self.capabilities.start()
        await self.authorization.start()
        await self.manager.start()

    async def aclose(self) -> None:
        await self.manager.stop()
        await self.authorization.stop()
        await self.capabilities.stop()
        await self.audit.stop()
        await self.storage.stop()


@pytest.fixture(name="events_permission_stack")
async def _events_permission_stack(tmp_path: Path) -> AsyncIterator[EventsPermissionStack]:
    stack = EventsPermissionStack(tmp_path / "home")
    await stack.start()
    try:
        yield stack
    finally:
        await stack.aclose()


def make_context(provider: object) -> PluginContext:
    return PluginContext(
        plugin_id=PLUGIN_ID,
        plugin_version="1.0.0",
        instance_id="inst-1",
        providers=SdkProviders(events=provider),  # type: ignore[arg-type]
    )


@pytest.mark.unit
class TestEventsProxy:
    def test_publish_returns_a_core_stamped_event(self) -> None:
        provider = FakeEventProvider()
        context = make_context(provider)
        event = context.events.publish("event.fake-plugin.tick", {"n": 1})
        assert event.type == "event.fake-plugin.tick"
        assert event.payload == {"n": 1}
        assert event.producer == "plugin.fake-plugin"
        assert event.event_id  # stamped, never caller-declared
        assert len(provider.published) == 1

    def test_publish_defaults_to_an_empty_payload(self) -> None:
        provider = FakeEventProvider()
        context = make_context(provider)
        assert context.events.publish("event.fake-plugin.ping").payload == {}

    def test_subscription_delivery_and_unsubscription(self) -> None:
        provider = FakeEventProvider()
        context = make_context(provider)
        received: list[object] = []
        unsubscribe = context.events.subscribe(
            "event.fake-plugin.*", lambda event: received.append(event)
        )
        context.events.publish("event.fake-plugin.tick", {"n": 1})
        assert received == []
        # deliver an event manually through the fake bus
        from orbit.sdk.contracts import Event

        provider.deliver(Event(type="event.fake-plugin.tick", payload={"n": 2}))
        assert len(received) == 1
        assert received[0].payload == {"n": 2}
        unsubscribe()
        provider.deliver(Event(type="event.fake-plugin.tick", payload={"n": 3}))
        assert len(received) == 1
        unsubscribe()  # idempotent

    async def test_teardown_withdraws_subscriptions(self) -> None:
        provider = FakeEventProvider()
        context = make_context(provider)
        context.events.subscribe("event.fake-plugin.*", lambda event: None)
        assert len(provider.subscribers) == 1
        await context._teardown()
        assert provider.subscribers == []


@pytest.mark.unit
class TestEventsAuthorization:
    """Authorization by the PermissionManager (prompt 05-02, arch. 12 §3):
    the plugin's own event space is the PERM-001 exception, everything else
    is refused by default. Replaces the TEMPORARY namespace perimeter of
    prompt 03-01 (same observable refusals, now policy-driven and audited)."""

    async def test_publish_outside_namespace_refused(
        self, events_permission_stack: EventsPermissionStack
    ) -> None:
        bus = EventBus()
        await bus.start()
        try:
            context = make_context(
                SdkEventProvider(bus, events_permission_stack.manager)
            )
            with pytest.raises(PermissionDenied, match="denied"):
                context.events.publish("event.other-plugin.tick", {"n": 1})
            with pytest.raises(PermissionDenied, match="denied"):
                context.events.publish("core.config.changed", {"n": 1})
        finally:
            await bus.stop()

    async def test_subscribe_outside_namespace_refused(
        self, events_permission_stack: EventsPermissionStack
    ) -> None:
        bus = EventBus()
        await bus.start()
        try:
            context = make_context(
                SdkEventProvider(bus, events_permission_stack.manager)
            )
            with pytest.raises(PermissionDenied, match="denied"):
                context.events.subscribe("event.other-plugin.*", lambda event: None)
            with pytest.raises(PermissionDenied, match="denied"):
                context.events.subscribe("plugin.*.state.changed", lambda event: None)
        finally:
            await bus.stop()

    async def test_publish_in_namespace_is_delivered_to_own_subscribers(
        self, events_permission_stack: EventsPermissionStack
    ) -> None:
        bus = EventBus()
        await bus.start()
        try:
            context = make_context(
                SdkEventProvider(bus, events_permission_stack.manager)
            )
            received: list[object] = []
            context.events.subscribe(
                "event.fake-plugin.*", lambda event: received.append(event)
            )
            published = context.events.publish("event.fake-plugin.tick", {"n": 7})
            # let the bus drain task deliver
            for _ in range(10):
                await asyncio.sleep(0.01)
                if received:
                    break
            assert len(received) == 1
            assert received[0].payload == {"n": 7}
            assert received[0].event_id == published.event_id
        finally:
            await bus.stop()


@pytest.mark.unit
class TestCore005HandlerIsolation:
    async def test_failing_handler_affects_neither_producer_nor_other_subscribers(
        self, events_permission_stack: EventsPermissionStack
    ) -> None:
        bus = EventBus()
        await bus.start()
        try:
            context = make_context(
                SdkEventProvider(bus, events_permission_stack.manager)
            )
            good_received: list[object] = []

            def bad_handler(event: object) -> None:
                raise RuntimeError("handler boom")

            context.events.subscribe("event.fake-plugin.*", bad_handler)
            context.events.subscribe(
                "event.fake-plugin.*", lambda event: good_received.append(event)
            )
            published = context.events.publish("event.fake-plugin.tick", {"n": 1})
            # the producer was not affected: the event was published and stamped
            assert published.payload == {"n": 1}
            for _ in range(20):
                await asyncio.sleep(0.01)
                if len(good_received) == 1:
                    break
            # the other subscriber received the publication (the failing
            # handler ran, raised, and was isolated)
            assert len(good_received) == 1
            assert bus.recent_events()[-1].type == "event.fake-plugin.tick"
        finally:
            await bus.stop()

    async def test_failing_async_handler_is_isolated(
        self, events_permission_stack: EventsPermissionStack
    ) -> None:
        bus = EventBus()
        await bus.start()
        try:
            context = make_context(
                SdkEventProvider(bus, events_permission_stack.manager)
            )
            received: list[object] = []

            async def bad_handler(event: object) -> None:
                raise RuntimeError("async boom")

            context.events.subscribe("event.fake-plugin.*", bad_handler)
            context.events.subscribe(
                "event.fake-plugin.*", lambda event: received.append(event)
            )
            context.events.publish("event.fake-plugin.tick", {"n": 1})
            for _ in range(20):
                await asyncio.sleep(0.01)
                if received:
                    break
            assert len(received) == 1
        finally:
            await bus.stop()


@pytest.mark.unit
class TestEventsSdk002:
    def test_calls_raise_after_destroy(self) -> None:
        context = make_context(FakeEventProvider())
        context._invalidate()
        with pytest.raises(PluginUnloadedError):
            context.events.publish("event.fake-plugin.tick", {})
        with pytest.raises(PluginUnloadedError):
            context.events.subscribe("event.fake-plugin.*", lambda event: None)
