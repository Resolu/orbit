"""End-to-end contract test for a plugin consuming only ``orbit.sdk``."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from conftest import LifecycleStack, build_permission_stack, register_lifecycle_plugin
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.factory import SdkContextFactory
from orbit.sdk.errors import PluginUnloadedError
from orbit.sdk.version import SDK_VERSION

pytestmark = pytest.mark.integration


async def test_plugin_sdk_contract_cycle(
    lifecycle_stack_factory: Any,
    make_lifecycle_plugin: Any,
) -> None:
    stack: LifecycleStack = await lifecycle_stack_factory()
    # Since 05-02 the SDK host is wired with the real authorization stack:
    # the plugin's own event space is the PERM-001 exception, everything
    # else is denied by default (prompt 05-02, arch. 12 §3).
    stack.permissions = await build_permission_stack(stack.storage)
    stack.manager._context_factory = SdkContextFactory(
        event_bus=stack.bus,
        storage=stack.storage,
        permission_manager=stack.permissions.manager,
        audit_log=stack.permissions.audit,
    )
    source = """\
import asyncio

from orbit.sdk import PluginContext


class Plugin:
    def __init__(self):
        self.ctx = None
        self.received = []

    async def on_initialize(self, ctx: PluginContext):
        self.ctx = ctx
        ctx.events.subscribe(
            "event.fake-plugin.*", lambda event: self.received.append(event)
        )
        await ctx.storage.set_async("state", "initialized", {"ok": True})

    async def on_start(self, ctx: PluginContext):
        ctx.events.publish("event.fake-plugin.started", {"sdk": ctx.sdk_version})
        await asyncio.sleep(0)

    async def on_stop(self, ctx: PluginContext):
        await asyncio.sleep(0)


def create_plugin():
    return Plugin()
"""
    folder = make_lifecycle_plugin(stack.plugins_dir, "fake-plugin", entry=source)
    register_lifecycle_plugin(stack, folder, "fake-plugin")

    loaded = stack.loader.get_loaded("fake-plugin")
    assert loaded is None
    active = stack.manager.request_transition("fake-plugin", PluginState.ACTIVE)
    assert await active.result() is PluginState.ACTIVE
    instance = stack.loader.get_loaded("fake-plugin").instance
    context = instance.ctx
    assert context.sdk_version == SDK_VERSION
    assert await context.storage.get_async("state", "initialized") == {"ok": True}

    for _ in range(20):
        await asyncio.sleep(0.01)
        if instance.received:
            break
    assert [event.type for event in instance.received] == ["event.fake-plugin.started"]

    stopped = stack.manager.request_transition("fake-plugin", PluginState.INSTALLED)
    assert await stopped.result() is PluginState.INSTALLED
    with pytest.raises(PluginUnloadedError):
        await context.storage.get_async("state", "initialized")
    with pytest.raises(PluginUnloadedError):
        context.events.publish("event.fake-plugin.after-destroy")
