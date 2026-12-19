"""Integration coverage of prompt 15-06 on a real lifecycle stack.

A real plugin registers a navigation view and an action during Initialize;
the descriptor is published in the real ``ViewDescriptorRegistry``; the
``ViewActionDispatcher`` runs the handler with the real ``PermissionManager``
and ``AuditLog``; the Stop transition removes the handler (LC-006).
"""

from __future__ import annotations

from typing import Any

import pytest

from conftest import LifecycleStack, build_permission_stack, register_lifecycle_plugin
from orbit.core.events.bus import EventBus
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.factory import SdkContextFactory
from orbit.core.ui.descriptors import ViewDescriptorRegistry
from orbit.core.ui.view_actions import ViewActionDispatcher, ViewActionRegistry

pytestmark = pytest.mark.integration

PLUGIN_ID = "ui-action"
INVOCATION_ID = "9c3f1b2a-4d6e-4a2f-9b41-8f0c2f1e7a55"

MANIFEST = f"""\
apiVersion: 1
id: {PLUGIN_ID}
name: UI Action Demo
version: 0.1.0
description: View-action integration fixture.
orbit:
  min: "0.1.0"
sdk:
  min: "1.0.0"
entry:
  module: plugin
  factory: create_plugin
ui:
  version: "1.1.0"
  navigation:
    - id: main
      label: Main
      icon: bot
      route: /plugins/{PLUGIN_ID}/main
"""

ENTRY = f"""\
from orbit.sdk import PluginContext


class Plugin:
    def on_initialize(self, ctx: PluginContext):
        self.ctx = ctx
        self.view_id = ctx.ui.register_view(
            id="main", label="Main", icon="bot", route="/plugins/{PLUGIN_ID}/main"
        )
        self.action_id = ctx.ui.register_action("run", self.run)

    def run(self, args):
        return {{"echo": args.get("value"), "plugin": "{PLUGIN_ID}"}}


def create_plugin():
    return Plugin()
"""

DESCRIPTOR: dict[str, Any] = {
    "format": "orbit.view/1",
    "view_id": f"{PLUGIN_ID}.main",
    "revision": 1,
    "locale": "en",
    "state": {},
    "root": {
        "id": "panel",
        "type": "Panel",
        "variant": "standard",
        "children": [
            {
                "id": "run-button",
                "type": "Button",
                "variant": "primary",
                "label": {"key": "view.main.run"},
                "action": "run",
                "a11y": {"name_key": "view.main.run"},
            }
        ],
    },
    "actions": {
        "run": {
            "kind": "invoke",
            "invocation_id": INVOCATION_ID,
            "handler": "run",
        }
    },
}


async def test_registered_action_dispatches_and_is_withdrawn_at_stop(
    lifecycle_stack_factory: Any, write_plugin_dir: Any
) -> None:
    stack: LifecycleStack = await lifecycle_stack_factory()
    permissions = await build_permission_stack(stack.storage, event_bus=stack.bus)
    stack.permissions = permissions
    actions = ViewActionRegistry(stack.bus)
    await actions.start()
    try:
        factory = SdkContextFactory(
            event_bus=stack.bus,
            storage=stack.storage,
            permission_manager=permissions.manager,
            audit_log=permissions.audit,
            view_action_registry=actions,
        )
        stack.manager._context_factory = factory
        folder = write_plugin_dir(stack.plugins_dir, PLUGIN_ID, manifest=MANIFEST, entry=ENTRY)
        register_lifecycle_plugin(stack, folder, PLUGIN_ID)
        await stack.manager.request_transition(PLUGIN_ID, PluginState.ACTIVE).result()
        assert actions.names(PLUGIN_ID) == ("run",)

        descriptors = ViewDescriptorRegistry(stack.bus, ui_bridge=factory.ui_bridge)
        await descriptors.start()
        descriptors.publish(PLUGIN_ID, dict(DESCRIPTOR))
        dispatcher = ViewActionDispatcher(
            registry=actions,
            descriptors=descriptors,
            ui_bridge=factory.ui_bridge,
            permission_manager=permissions.manager,
            audit_log=permissions.audit,
            timeout=2.0,
        )
        answer = await dispatcher.dispatch(
            plugin_id=PLUGIN_ID,
            view_id=f"{PLUGIN_ID}.main",
            action="run",
            invocation_id="1f4b9d1e-3a72-4c88-9e10-2b6d5f7a9c03",
            args={"value": 11},
            request_id="req_integration",
        )
        assert answer["status"] == "completed"
        assert answer["payload"] == {"echo": 11, "plugin": PLUGIN_ID}
        entries = permissions.audit.query(action="action.invoke")
        assert entries and entries[-1].details["decision"] == "allowed"

        await stack.manager.request_transition(PLUGIN_ID, PluginState.INSTALLED).result()
        assert actions.resolve(PLUGIN_ID, "run") is None
        await descriptors.stop()
    finally:
        await actions.stop()


async def test_lifecycle_event_drops_handlers_without_a_stop_undo() -> None:
    """Defence in depth: a plugin leaving its serving state loses its handlers."""
    bus = EventBus()
    await bus.start()
    registry = ViewActionRegistry(bus)
    await registry.start()
    try:
        registry.register(PLUGIN_ID, "run", lambda args: args)
        bus.publish(
            f"plugin.{PLUGIN_ID}.state.changed",
            {"plugin_id": PLUGIN_ID, "old_state": "active", "new_state": "disabled"},
            producer=bus.create_producer("test"),
        )
        import asyncio

        await asyncio.sleep(0.05)
        assert registry.resolve(PLUGIN_ID, "run") is None
    finally:
        await registry.stop()
        await bus.stop()
