"""Unit tests of ``ctx.config`` (prompt 03-01, arch. 07 §3.2, CFG-001/002):
merged values, dotted get, on_change + unsubscription, SDK-002/003."""

from __future__ import annotations

import pytest

from orbit.sdk._host import SdkProviders
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import OperationTimeout, PluginUnloadedError

from sdk_fakes import FakeConfigProvider


@pytest.fixture(name="config_context")
def _config_context() -> tuple[PluginContext, FakeConfigProvider]:
    provider = FakeConfigProvider({"poll_interval_seconds": 30, "filters": {"drafts": False}})
    context = PluginContext(
        plugin_id="fake-plugin",
        plugin_version="1.0.0",
        instance_id="inst-1",
        providers=SdkProviders(config=provider),
        operation_timeout=0.2,
    )
    return context, provider


@pytest.mark.unit
class TestConfigReads:
    def test_value_returns_a_copy(self, config_context) -> None:
        context, provider = config_context
        value = context.config.value()
        value["poll_interval_seconds"] = 1
        assert context.config.value()["poll_interval_seconds"] == 30

    def test_get_top_level_and_dotted(self, config_context) -> None:
        context, _provider = config_context
        assert context.config.get("poll_interval_seconds") == 30
        assert context.config.get("filters.drafts") is False
        assert context.config.get("filters.missing") is None
        assert context.config.get("missing", "default") == "default"

    async def test_async_variants(self, config_context) -> None:
        context, _provider = config_context
        assert await context.config.get_async("poll_interval_seconds") == 30
        assert (await context.config.value_async())["filters"] == {"drafts": False}

    async def test_slow_sync_read_on_the_loop_is_bounded(self, config_context) -> None:
        """A long sync read made on the loop is detected and bounded by the
        timeout (DEC-P02, SDK-003) instead of blocking the loop unboundedly."""
        context, provider = config_context
        provider.slow = 1.0
        with pytest.raises(OperationTimeout):
            context.config.value()  # sync call running on the loop thread

    async def test_slow_async_read_raises_operation_timeout(self, config_context) -> None:
        context, provider = config_context
        provider.slow = 1.0
        with pytest.raises(OperationTimeout):
            await context.config.value_async()


@pytest.mark.unit
class TestConfigOnChange:
    def test_on_change_receives_one_change_per_value(self, config_context) -> None:
        context, provider = config_context
        received: list[tuple[str, object, object]] = []
        unsubscribe = context.config.on_change(
            lambda change: received.append((change.path, change.old, change.new))
        )
        provider.fire("poll_interval_seconds", 30, 60)
        provider.fire("filters.drafts", False, True)
        assert received == [("poll_interval_seconds", 30, 60), ("filters.drafts", False, True)]
        unsubscribe()
        provider.fire("poll_interval_seconds", 60, 90)
        assert len(received) == 2  # unsubscribed

    async def test_async_callback(self, config_context) -> None:
        context, provider = config_context
        received: list[str] = []

        async def callback(change) -> None:  # type: ignore[no-untyped-def]
            received.append(change.path)

        context.config.on_change(callback)
        provider.fire("key", 1, 2)
        await _drain()
        assert received == ["key"]

    def test_unsubscribe_is_idempotent(self, config_context) -> None:
        context, provider = config_context
        unsubscribe = context.config.on_change(lambda change: None)
        unsubscribe()
        unsubscribe()  # idempotent
        assert provider.callbacks == []

    def test_no_delivery_after_destroy(self, config_context) -> None:
        context, provider = config_context
        received: list[str] = []
        context.config.on_change(lambda change: received.append(change.path))
        context._invalidate()
        provider.fire("key", 1, 2)
        assert received == []

    async def test_teardown_withdraws_subscriptions_and_stops_watcher(
        self, config_context
    ) -> None:
        context, provider = config_context
        received: list[str] = []
        context.config.on_change(lambda change: received.append(change.path))
        await context._teardown()
        assert provider.stop_calls == 1
        provider.fire("key", 1, 2)
        assert received == []


async def _drain() -> None:
    import asyncio

    await asyncio.sleep(0.01)


@pytest.mark.unit
class TestConfigWrites:
    """15-10: ctx.config.save/revision, active-state gate and default deny."""

    def test_save_and_revision_round_trip(self, config_context) -> None:
        context, _provider = config_context
        context._end_initialize()
        revision = context.config.revision()
        result = context.config.save({"poll_interval_seconds": 60}, if_revision=revision)
        assert result["config"]["poll_interval_seconds"] == 60
        assert result["revision"] != revision

    async def test_async_save(self, config_context) -> None:
        context, _provider = config_context
        context._end_initialize()
        result = await context.config.save_async(
            {"poll_interval_seconds": 45}, if_revision=context.config.revision()
        )
        assert result["config"]["poll_interval_seconds"] == 45

    def test_stale_revision_is_refused(self, config_context) -> None:
        from orbit.sdk.errors import ValidationFailed

        context, _provider = config_context
        context._end_initialize()
        with pytest.raises(ValidationFailed, match="conflict"):
            context.config.save({"poll_interval_seconds": 1}, if_revision="0" * 64)

    def test_refused_before_initialize_ends(self, config_context) -> None:
        from orbit.sdk.errors import CapabilityUnavailable

        context, _provider = config_context
        context._state.initializing = True
        with pytest.raises(CapabilityUnavailable):
            context.config.save({"k": 1})

    def test_refused_after_stop(self, config_context) -> None:
        from orbit.sdk.errors import CapabilityUnavailable

        context, _provider = config_context
        context._state.stopped = True
        with pytest.raises(CapabilityUnavailable):
            context.config.save({"k": 1})

    def test_provider_not_wired_is_explicit(self) -> None:
        from orbit.sdk._host import SdkProviders
        from orbit.sdk.context import PluginContext
        from orbit.sdk.errors import CapabilityUnavailable

        context = PluginContext(
            plugin_id="fake-plugin",
            plugin_version="1.0.0",
            instance_id="inst-2",
            providers=SdkProviders(config=None),
            operation_timeout=0.2,
        )
        with pytest.raises(CapabilityUnavailable):
            context.config.save({"k": 1})

    def test_default_provider_refuses_writes(self) -> None:
        from orbit.sdk._host import ConfigProvider
        from orbit.sdk.errors import CapabilityUnavailable

        provider = ConfigProvider()
        with pytest.raises(CapabilityUnavailable):
            provider.save("fake-plugin", {"k": 1}, None)
        with pytest.raises(CapabilityUnavailable):
            provider.revision("fake-plugin")
