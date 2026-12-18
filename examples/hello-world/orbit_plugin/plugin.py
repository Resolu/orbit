"""Implementation of the ``hello-world`` demonstration plugin (ARCH-002)."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Any

from orbit.sdk import PluginContext


class HelloWorldPlugin:
    """Minimal reference plugin exercising the Orbit SDK contract."""

    def __init__(self) -> None:
        self.view_id: str | None = None
        self.last_greeting: str | None = None
        self.last_stored: dict[str, Any] | None = None
        self.paused: bool = False
        self._heartbeat_task: asyncio.Future[Any] | None = None

    async def _heartbeat(self, interval: float) -> None:
        try:
            while True:
                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            return

    async def on_initialize(self, ctx: PluginContext) -> None:
        """Register the declared navigation view; no background work (arch. 04 §3)."""
        label = ctx.resources.i18n.t("view.main.label")
        self.view_id = ctx.ui.register_view(
            id="main",
            label=label,
            icon="bot",
            route="/plugins/hello-world/main",
        )

    async def on_start(self, ctx: PluginContext) -> None:
        """Read config, round-trip storage, publish event, log, and start task."""
        greeting = str(await ctx.config.get_async("greeting", "Hello from Orbit!"))
        tick_interval = float(await ctx.config.get_async("tick_interval_seconds", 60.0))
        self.last_greeting = greeting
        self.paused = False

        previous = await ctx.storage.get_async("hello", "state")
        activations = int(previous.get("activations", 0)) + 1 if previous else 1
        await ctx.storage.set_async(
            "hello",
            "state",
            {"greeting": greeting, "activations": activations},
        )
        self.last_stored = await ctx.storage.get_async("hello", "state")

        ctx.events.publish(
            "event.hello-world.started",
            {
                "greeting": greeting,
                "activations": activations,
                "view_id": self.view_id,
            },
        )
        ctx.logger.info(
            ctx.resources.i18n.t("lifecycle.started"),
            greeting=greeting,
            activations=activations,
        )

        if self._heartbeat_task is None or self._heartbeat_task.done():
            self._heartbeat_task = ctx.lifecycle.create_task(
                self._heartbeat(tick_interval),
                name="heartbeat",
                cancel_on_stop=True,
            )

    async def on_pause(self, ctx: PluginContext) -> None:
        """Suspend useful work idempotently without closing resources."""
        if self.paused:
            return
        self.paused = True
        ctx.logger.info(ctx.resources.i18n.t("lifecycle.paused"))

    async def on_resume(self, ctx: PluginContext) -> None:
        """Resume useful work idempotently."""
        if not self.paused:
            return
        self.paused = False
        ctx.logger.info(ctx.resources.i18n.t("lifecycle.resumed"))

    async def on_stop(self, ctx: PluginContext) -> None:
        """Cancel background task and clean up idempotently (PLUGIN-CLS-002/004)."""
        task = self._heartbeat_task
        self._heartbeat_task = None
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        self.paused = False
        ctx.logger.info(ctx.resources.i18n.t("lifecycle.stopped"))
