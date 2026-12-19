"""Unit tests of the orbit.sdk context and canonical errors (prompt 03-01):
SDK-001 identity immutability, SDK-002 invalidation over the six service
families (captured proxies included), non-exposed surfaces."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from orbit.sdk import (
    CapabilityUnavailable,
    Event,
    PluginContext,
    PluginUnloadedError,
    SdkError,
    SDK_VERSION,
)
from orbit.sdk._host import SdkProviders
from orbit.sdk.errors import (
    CapabilityNotFound,
    OperationTimeout,
    PermissionDenied,
    QuotaExceeded,
)

from sdk_fakes import (
    FakeConfigProvider,
    FakeEventProvider,
    FakeLifecycleProvider,
    FakeLoggerProvider,
    FakeResourceProvider,
    FakeStorageProvider,
)


def make_context(**kwargs: object) -> PluginContext:
    providers = SdkProviders(
        logger=FakeLoggerProvider(),
        config=FakeConfigProvider({"poll_interval_seconds": 30}),
        storage=FakeStorageProvider(),
        events=FakeEventProvider(),
        resources=FakeResourceProvider(root=Path(".")),
        lifecycle=FakeLifecycleProvider(),
    )
    return PluginContext(
        plugin_id=str(kwargs.pop("plugin_id", "fake-plugin")),
        plugin_version=str(kwargs.pop("plugin_version", "1.2.3")),
        instance_id=str(kwargs.pop("instance_id", "instance-1")),
        providers=providers,  # type: ignore[arg-type]
        **kwargs,  # type: ignore[arg-type]
    )


@pytest.mark.unit
class TestIdentitySdk001:
    def test_identity_fields_are_read_only(self) -> None:
        context = make_context()
        assert context.plugin_id == "fake-plugin"
        assert context.plugin_version == "1.2.3"
        assert context.instance_id == "instance-1"
        # 1.6.0 adds ctx.secrets and MCP consumption (prompt 08-02) on top
        # of the MCP exposure surface (prompt 08-01, SDK-1.5).
        assert context.sdk_version == SDK_VERSION == "1.13.0"
        with pytest.raises(AttributeError):
            context.plugin_id = "other-plugin"  # type: ignore[misc]
        with pytest.raises(AttributeError):
            context.plugin_version = "9.9.9"  # type: ignore[misc]
        with pytest.raises(AttributeError):
            context.instance_id = "forged"  # type: ignore[misc]
        with pytest.raises(AttributeError):
            context.sdk_version = "0.0.1"  # type: ignore[misc]
        with pytest.raises(AttributeError):
            del context.plugin_id  # type: ignore[misc]

    def test_identity_fields_differ_per_activation(self) -> None:
        first = make_context()
        second = make_context(instance_id="instance-2")
        assert first.instance_id != second.instance_id
        assert first._state is not second._state

    def test_internal_state_is_not_writable(self) -> None:
        context = make_context()
        with pytest.raises(AttributeError):
            context._state = object()  # type: ignore[assignment]


@pytest.mark.unit
class TestSurfacesNotExposed:
    def test_unwired_secrets_surface_refuses_at_use_time(self) -> None:
        # SDK 1.6: the surface exists, but a deployment without the encrypted
        # store keeps it closed (CapabilityUnavailable at use time).
        context = make_context()
        assert context.secrets is not None
        with pytest.raises(CapabilityUnavailable):
            context.secrets.get("github_token")

    def test_exposed_services_only(self) -> None:
        context = make_context()
        for service in (
            "logger",
            "config",
            "storage",
            "resources",
            "events",
            "lifecycle",
            "ui",
            "capabilities",  # SDK 1.1 (prompt 05-01): the surface exists; its
            # provider may be unwired — refusal then happens at use time.
            "permissions",  # SDK 1.2 (prompt 05-03): same pattern.
            "tools",  # SDK 1.3 (prompt 06-01): same pattern.
            "api",  # SDK 1.4 (prompt 07-01): same pattern.
            "mcp",  # SDK 1.5 (prompt 08-01): same pattern.
            "secrets",  # SDK 1.6 (prompt 08-02): same pattern.
        ):
            assert getattr(context, service) is not None


@pytest.mark.unit
class TestInvalidationSdk002:
    async def test_all_six_service_families_raise_after_destroy(self) -> None:
        context = make_context()
        context._invalidate()

        # logger
        with pytest.raises(PluginUnloadedError):
            context.logger.info("hello")
        # config
        with pytest.raises(PluginUnloadedError):
            context.config.value()
        with pytest.raises(PluginUnloadedError):
            await context.config.get_async("poll_interval_seconds")
        # storage
        with pytest.raises(PluginUnloadedError):
            context.storage.get("col", "key")
        with pytest.raises(PluginUnloadedError):
            await context.storage.set_async("col", "key", {"a": 1})
        # resources
        with pytest.raises(PluginUnloadedError):
            context.resources.read_text("asset.txt")
        with pytest.raises(PluginUnloadedError):
            await context.resources.read_bytes_async("asset.txt")
        # events
        with pytest.raises(PluginUnloadedError):
            context.events.publish("event.fake-plugin.tick", {})
        with pytest.raises(PluginUnloadedError):
            context.events.subscribe("event.fake-plugin.*", lambda event: None)
        # lifecycle
        with pytest.raises(PluginUnloadedError):
            context.lifecycle.set_health("healthy")
        pending = asyncio.sleep(0)
        with pytest.raises(PluginUnloadedError):
            context.lifecycle.create_task(pending, name="task")
        pending.close()  # never started: close it cleanly

    async def test_captured_proxies_die_with_the_context(self) -> None:
        """A proxy captured in a closure (a plugin forgetting to release it)
        is invalidated by the same shared state (SDK-002)."""
        context = make_context()
        captured_logger = context.logger
        captured_storage = context.storage
        captured_events = context.events
        context._invalidate()
        with pytest.raises(PluginUnloadedError):
            captured_logger.warning("late call")
        with pytest.raises(PluginUnloadedError):
            captured_storage.get("col", "key")
        with pytest.raises(PluginUnloadedError):
            captured_events.publish("event.fake-plugin.tick", {})

    async def test_no_ghost_delivery_to_forgotten_subscriptions(self) -> None:
        """A subscription the plugin never cancelled is withdrawn at the Stop
        teardown (SDK-002, prompt §12: leaked references)."""
        context = make_context()
        event_provider = context._providers.events
        assert isinstance(event_provider, FakeEventProvider)
        received: list[Event] = []
        context.events.subscribe(
            "event.fake-plugin.*", lambda event: received.append(event)
        )
        await context._teardown()
        event_provider.deliver(
            Event(type="event.fake-plugin.tick", payload={"n": 1})
        )
        assert received == []

    async def test_invalidation_is_idempotent(self) -> None:
        context = make_context()
        context._invalidate()
        context._invalidate()
        with pytest.raises(PluginUnloadedError):
            context.storage.get("col", "key")


@pytest.mark.unit
class TestUnwiredServices:
    def test_unwired_service_raises_capability_unavailable(self) -> None:
        context = PluginContext(
            plugin_id="fake-plugin",
            plugin_version="1.0.0",
            instance_id="instance-1",
            providers=SdkProviders(),
        )
        with pytest.raises(CapabilityUnavailable):
            context.storage.get("col", "key")
        with pytest.raises(CapabilityUnavailable):
            context.config.value()
        with pytest.raises(CapabilityUnavailable):
            context.events.publish("event.fake-plugin.tick", {})
        with pytest.raises(CapabilityUnavailable):
            context.logger.info("hello")
        with pytest.raises(CapabilityUnavailable):
            context.resources.read_text("asset.txt")
        with pytest.raises(CapabilityUnavailable):
            context.lifecycle.on_state_change(lambda change: None)
        with pytest.raises(CapabilityUnavailable):
            context.api.register("GET", "/x", lambda request: None, name="x")


@pytest.mark.unit
class TestCanonicalErrors:
    def test_hierarchy(self) -> None:
        for error_class in (
            PermissionDenied,
            CapabilityNotFound,
            CapabilityUnavailable,
            OperationTimeout,
            PluginUnloadedError,
            QuotaExceeded,
        ):
            assert issubclass(error_class, SdkError)
            assert issubclass(error_class, Exception)

    def test_plugin_unloaded_error_is_the_sdk_one(self) -> None:
        # The Core-internal error of the phase 02 must not leak: the SDK
        # raises its own public class.
        from orbit.core.plugins.lifecycle.manager import PluginUnloadedError as CorePluginUnloadedError

        assert PluginUnloadedError is not CorePluginUnloadedError
        assert not issubclass(CorePluginUnloadedError, SdkError)
