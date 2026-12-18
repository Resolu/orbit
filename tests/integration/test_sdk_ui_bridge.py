"""Lifecycle integration coverage for prompt 03-02."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import LifecycleStack, register_lifecycle_plugin
from orbit.core.plugins.lifecycle.manager import LifecycleTransitionFailed
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.factory import SdkContextFactory
from orbit.sdk.errors import PluginUnloadedError

pytestmark = pytest.mark.integration


def _manifest(plugin_id: str, *, navigation: bool = True, version: str = "1.0.0") -> str:
    lines = [
        "apiVersion: 1",
        f"id: {plugin_id}",
        "name: UI Demo",
        "version: 0.1.0",
        "description: UI bridge integration fixture.",
        "orbit:",
        '  min: "0.1.0"',
        "sdk:",
        '  min: "1.0.0"',
        "entry:",
        "  module: plugin",
        "  factory: create_plugin",
        "ui:",
        f'  version: "{version}"',
    ]
    if navigation:
        lines += [
            "  navigation:",
            "    - id: main",
            "      label: Main",
            "      icon: bot",
            f"      route: /plugins/{plugin_id}/main",
        ]
    return "\n".join(lines) + "\n"


def _entry(*, late: bool = False, fail_initialize: bool = False) -> str:
    late_call = (
        '        ctx.ui.register_view(id="main", label="Main", icon="bot", '
        'route="/plugins/ui-demo/main")\n'
        if late
        else ""
    )
    init_tail = '        raise RuntimeError("initialize boom")\n' if fail_initialize else ""
    register = (
        '        self.view_id = ctx.ui.register_view(id="main", label="Main", '
        'icon="bot", route="/plugins/ui-demo/main")\n'
        if not late
        else ""
    )
    start_body = late_call or "        pass\n"
    return f"""\
from orbit.sdk import PluginContext


class Plugin:
    def on_initialize(self, ctx: PluginContext):
        self.ctx = ctx
{register}{init_tail}    def on_start(self, ctx: PluginContext):
{start_body}    def on_stop(self, ctx: PluginContext):
        self.stop_registrations = ctx.registrations()


def create_plugin():
    return Plugin()
"""


async def _wire_ui_factory(stack: LifecycleStack) -> Any:
    factory = SdkContextFactory(event_bus=stack.bus, storage=stack.storage)
    stack.manager._context_factory = factory
    assert factory.ui_bridge is not None
    return factory.ui_bridge


async def test_ui_view_lifecycle_events_removal_order_and_destroy(
    lifecycle_stack_factory: Any, write_plugin_dir: Any
) -> None:
    stack: LifecycleStack = await lifecycle_stack_factory()
    bridge = await _wire_ui_factory(stack)
    folder = write_plugin_dir(
        stack.plugins_dir,
        "ui-demo",
        manifest=_manifest("ui-demo"),
        entry=_entry(),
    )
    register_lifecycle_plugin(stack, folder, "ui-demo")

    await stack.manager.request_transition("ui-demo", PluginState.ACTIVE).result()
    instance = stack.loader.get_loaded("ui-demo").instance
    context = instance.ctx
    assert [view.view_id for view in bridge.views("ui-demo")] == ["ui-demo.main"]
    added = [event for event in stack.bus.recent_events() if event.type == "ui.navigation.changed"]
    assert len(added) == 1
    assert added[0].data["operation"] == "added"

    await stack.manager.request_transition("ui-demo", PluginState.INSTALLED).result()
    assert bridge.views("ui-demo") == ()
    assert instance.stop_registrations == ()
    changed = [
        event for event in stack.bus.recent_events() if event.type == "ui.navigation.changed"
    ]
    assert [event.data["operation"] for event in changed] == ["added", "removed"]
    with pytest.raises(PluginUnloadedError):
        context.ui.register_view(id="late", label="Late", icon="bot", route="/plugins/ui-demo/late")


async def test_initialize_failure_compensates_view_registration(
    lifecycle_stack_factory: Any, write_plugin_dir: Any
) -> None:
    stack: LifecycleStack = await lifecycle_stack_factory()
    bridge = await _wire_ui_factory(stack)
    folder = write_plugin_dir(
        stack.plugins_dir,
        "ui-demo",
        manifest=_manifest("ui-demo"),
        entry=_entry(fail_initialize=True),
    )
    register_lifecycle_plugin(stack, folder, "ui-demo")

    with pytest.raises(LifecycleTransitionFailed):
        await stack.manager.request_transition("ui-demo", PluginState.ACTIVE).result()
    assert bridge.views("ui-demo") == ()
    changed = [
        event for event in stack.bus.recent_events() if event.type == "ui.navigation.changed"
    ]
    assert [event.data["operation"] for event in changed] == ["added", "removed"]
    assert stack.registry.get("ui-demo").state is PluginState.FAILED


async def test_late_start_registration_is_rejected(
    lifecycle_stack_factory: Any, write_plugin_dir: Any
) -> None:
    stack: LifecycleStack = await lifecycle_stack_factory()
    bridge = await _wire_ui_factory(stack)
    folder = write_plugin_dir(
        stack.plugins_dir,
        "ui-demo",
        manifest=_manifest("ui-demo", navigation=False),
        entry=_entry(late=True),
    )
    register_lifecycle_plugin(stack, folder, "ui-demo")

    with pytest.raises(LifecycleTransitionFailed) as excinfo:
        await stack.manager.request_transition("ui-demo", PluginState.ACTIVE).result()
    assert "Initialize" in excinfo.value.failure_cause.message
    assert bridge.views("ui-demo") == ()
