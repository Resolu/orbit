"""Unit tests of ``ctx.lifecycle`` (prompt 03-01, arch. 07 §4, PLUGIN-CLS-004):
inventoried tasks/threads, Stop teardown, state changes, health report,
inventory snapshot designed for the phase-10 HealthMonitor."""

from __future__ import annotations

import asyncio
import threading
import time

import pytest

from orbit.sdk._host import SdkProviders
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import PluginUnloadedError

from sdk_fakes import FakeLifecycleProvider


@pytest.fixture(name="lifecycle_context")
def _lifecycle_context() -> tuple[PluginContext, FakeLifecycleProvider]:
    provider = FakeLifecycleProvider()
    context = PluginContext(
        plugin_id="fake-plugin",
        plugin_version="1.0.0",
        instance_id="inst-1",
        providers=SdkProviders(lifecycle=provider),
    )
    return context, provider


@pytest.mark.unit
class TestTaskInventory:
    async def test_created_task_is_inventoried_and_cancelled_on_stop(
        self, lifecycle_context
    ) -> None:
        context, _provider = lifecycle_context
        started = asyncio.Event()

        async def worker() -> None:
            started.set()
            await asyncio.sleep(60)

        task = context.lifecycle.create_task(worker(), name="worker")
        for _ in range(50):
            if started.is_set():
                break
            await asyncio.sleep(0.01)
        snapshot = context.lifecycle.inventory_snapshot()
        assert snapshot["tasks"]["worker"]["cancel_on_stop"] is True
        await context._teardown()
        await asyncio.sleep(0.05)
        assert task.cancelled()
        assert context.lifecycle.inventory_snapshot()["tasks"].get("worker") is None

    async def test_task_with_cancel_on_stop_false_survives_teardown_signal(
        self, lifecycle_context
    ) -> None:
        context, _provider = lifecycle_context
        done = asyncio.Event()

        async def quick() -> None:
            done.set()

        context.lifecycle.create_task(quick(), name="quick", cancel_on_stop=False)
        await context._teardown()
        assert done.is_set()

    async def test_duplicate_task_name_refused(self, lifecycle_context) -> None:
        context, _provider = lifecycle_context
        context.lifecycle.create_task(asyncio.sleep(0), name="same")
        duplicate = asyncio.sleep(0)
        with pytest.raises(ValueError, match="already inventoried"):
            context.lifecycle.create_task(duplicate, name="same")
        duplicate.close()

    async def test_create_task_after_destroy_refused(self, lifecycle_context) -> None:
        context, _provider = lifecycle_context
        context._invalidate()
        pending = asyncio.sleep(0)
        with pytest.raises(PluginUnloadedError):
            context.lifecycle.create_task(pending, name="late")
        pending.close()


@pytest.mark.unit
class TestThreadInventory:
    async def test_thread_is_inventoried_and_stopped_at_teardown(
        self, lifecycle_context
    ) -> None:
        context, _provider = lifecycle_context
        handle = context.lifecycle.spawn_thread(_wait_for_stop, name="worker")
        assert handle.name == "plugin.fake-plugin.worker"
        assert handle.thread.is_alive()
        await context._teardown()
        for _ in range(50):
            if not handle.thread.is_alive():
                break
            time.sleep(0.01)
        assert not handle.thread.is_alive()

    async def test_thread_without_argument_is_supported(self, lifecycle_context) -> None:
        context, _provider = lifecycle_context
        done = threading.Event()
        context.lifecycle.spawn_thread(done.set, name="setter")
        await context._teardown()
        assert done.is_set()

    async def test_duplicate_thread_name_refused(self, lifecycle_context) -> None:
        context, _provider = lifecycle_context
        first = context.lifecycle.spawn_thread(_wait_for_stop, name="worker")
        with pytest.raises(ValueError, match="already inventoried"):
            context.lifecycle.spawn_thread(_wait_for_stop, name="worker")
        first.stop_event.set()
        first.thread.join(1)


def _wait_for_stop(handle: object) -> None:
    """A thread target honouring the stop event (PLUGIN-CLS-004)."""
    stop_event = getattr(handle, "stop_event")
    stop_event.wait(timeout=2.0)


@pytest.mark.unit
class TestStateChangeAndHealth:
    def test_on_state_change_receives_transitions(self, lifecycle_context) -> None:
        context, provider = lifecycle_context
        received: list[tuple[str | None, str]] = []
        unsubscribe = context.lifecycle.on_state_change(
            lambda change: received.append((change.old_state, change.new_state))
        )
        provider.fire(None, "starting")
        provider.fire("starting", "active")
        assert received == [(None, "starting"), ("starting", "active")]
        unsubscribe()
        provider.fire("active", "stopping")
        assert len(received) == 2

    async def test_async_state_change_callback(self, lifecycle_context) -> None:
        context, provider = lifecycle_context
        received: list[str] = []

        async def callback(change: object) -> None:
            received.append(getattr(change, "new_state"))

        context.lifecycle.on_state_change(callback)
        provider.fire(None, "starting")
        await asyncio.sleep(0.01)
        assert received == ["starting"]

    def test_set_health_recorded_in_inventory(self, lifecycle_context) -> None:
        context, _provider = lifecycle_context
        context.lifecycle.set_health("degraded", message="queue full", details={"lag": 2})
        snapshot = context.lifecycle.inventory_snapshot()
        assert snapshot["health"] == {
            "status": "degraded",
            "message": "queue full",
            "details": {"lag": 2},
        }

    def test_invalid_health_status_refused(self, lifecycle_context) -> None:
        context, _provider = lifecycle_context
        with pytest.raises(ValueError, match="Invalid health status"):
            context.lifecycle.set_health("exploded")

    def test_state_change_subscription_after_destroy_refused(
        self, lifecycle_context
    ) -> None:
        context, _provider = lifecycle_context
        context._invalidate()
        with pytest.raises(PluginUnloadedError):
            context.lifecycle.on_state_change(lambda change: None)

    async def test_teardown_withdraws_state_subscriptions(self, lifecycle_context) -> None:
        context, provider = lifecycle_context
        context.lifecycle.on_state_change(lambda change: None)
        await context._teardown()
        assert provider.dispatchers == []


@pytest.mark.unit
class TestInventoryForHealthMonitor:
    async def test_snapshot_is_plain_and_inspectable(self, lifecycle_context) -> None:
        context, _provider = lifecycle_context
        context.lifecycle.create_task(asyncio.sleep(0), name="short")
        handle = context.lifecycle.spawn_thread(_wait_for_stop, name="worker")
        context.lifecycle.set_health("healthy")
        snapshot = context.lifecycle.inventory_snapshot()
        # plain data (HealthMonitor-ready, prompt 03-01 §12): no live object
        import json

        serialised = json.dumps(snapshot)
        assert "worker" in serialised
        assert snapshot["health"]["status"] == "healthy"
        handle.stop_event.set()
        handle.thread.join(1)
