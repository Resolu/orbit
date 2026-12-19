"""IPC test fixture plugin: a minimal, distinct-from-hello-world plugin.

This module is used only by the ``python -m orbit.sdk.host`` subprocess tests
(prompt 03-04). It deliberately does not ship with the ``hello-world`` example.
It exercises the real SDK proxies: registration through ``ctx.ui``, IPC
storage/config/events/log, a capability handler and a slow capability used for
timeout/incident coverage.
"""

from __future__ import annotations

import asyncio

from orbit.sdk import OrbitPlugin, PluginContext


class IpcHelloPlugin(OrbitPlugin):
    """Small plugin driven entirely over ``orbit.ipc/1``."""

    def __init__(self) -> None:
        self.context: PluginContext | None = None
        self.config_value: object = None

    async def on_initialize(self, ctx: PluginContext) -> None:
        """Register one navigation view through the IPC UI proxy."""
        self.context = ctx
        ctx.ui.register_view(
            id="main", label="IPC Hello", icon="bot", route="/plugins/ipc-hello/main"
        )

    async def on_start(self, ctx: PluginContext) -> None:
        """Write a document, publish an event and log through the Core proxies."""
        self.config_value = ctx.config.get("greeting")
        ctx.storage.set("state", "last", {"greeting": self.config_value})
        ctx.events.publish("plugin.ipc_hello.started", {"ok": True})
        ctx.logger.info("ipc plugin started", fixture="ipc_hello")

    async def on_stop(self, ctx: PluginContext) -> None:
        """Honour cooperative cancellation during a slow capability."""
        _ = ctx

    async def invoke(self, capability: str, arguments: dict[str, object]) -> object:
        """Handle the fixture capabilities."""
        if capability == "ipc_hello.ping":
            return {"echo": arguments.get("value"), "plugin": "ipc-hello"}
        if capability == "ipc_hello.config":
            return {"greeting": self.config_value}
        if capability == "ipc_hello.config_save":
            assert self.context is not None
            revision = self.context.config.revision()
            saved = self.context.config.save({"greeting": "IPC saved"}, if_revision=revision)
            return {"saved": saved, "revision_before": revision}
        if capability == "ipc_hello.slow":
            await asyncio.sleep(10)
        return {"capability": capability}


def create_plugin() -> OrbitPlugin:
    """Return a fresh fixture plugin instance."""
    return IpcHelloPlugin()
