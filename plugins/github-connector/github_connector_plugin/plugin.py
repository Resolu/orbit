"""Implementation of the ``github-connector`` reference plugin (ARCH-002).

The connector simulates a small pull-request service: no network access is
required, the data lives in the plugin storage and is served through every
standard Orbit surface (API routes, tools, MCP, a navigation view, events
and the ``pr-feed`` generic capability).

Lifecycle discipline (arch. 06, PLUGIN-CLS-002/004):

- ``on_initialize`` only performs fast registrations;
- ``on_start`` reads the configuration, restores the stored snapshot,
  performs one synchronisation and starts the inventoried background task
  through ``ctx.lifecycle.create_task``;
- ``on_stop`` is idempotent and bounded: it cancels the task and joins it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from orbit.sdk import CapabilityDefinition, HealthReport, PluginContext

from . import api, events, mcp, tools

logger = logging.getLogger("orbit.plugins.github-connector")

#: Canonical reference of the native clock tool consumed by the connector.
NOW_TOOL: str = "tool:core:time.now@1"

#: Storage collection/key holding the connector state (STOR-001).
STORAGE_COLLECTION: str = "pulls"
STORAGE_KEY: str = "snapshot"

#: Deterministic, self-contained simulated data (no network dependency).
SEED_PULLS: tuple[dict[str, Any], ...] = (
    {
        "number": 101,
        "title": "Add the plugin lifecycle hooks",
        "author": "ada",
        "state": "open",
        "labels": ["sdk", "lifecycle"],
    },
    {
        "number": 102,
        "title": "Document the capability model",
        "author": "grace",
        "state": "open",
        "labels": ["docs", "capabilities"],
    },
    {
        "number": 103,
        "title": "Fix the manifest reconciliation",
        "author": "linus",
        "state": "merged",
        "labels": ["core", "manifest"],
    },
)


class GithubConnectorPlugin:
    """Reference connector: exposes the five capability families and consumes
    the configuration, the storage and one native tool."""

    def __init__(self) -> None:
        self._task: asyncio.Future[Any] | None = None
        self._paused: bool = False
        self._stopped: bool = True
        self._poll_interval: float = 30.0
        self._max_items: int = 20
        self._repositories: list[str] = []
        self._revision: int = 0
        self._synced_at: str | None = None
        self._items: list[dict[str, Any]] = [dict(item) for item in SEED_PULLS]
        self._last_event_id: str = ""
        self._last_error: str | None = None
        self._clock_source: str = "unset"

    # ------------------------------------------------------------ lifecycle ---

    async def on_initialize(self, ctx: PluginContext) -> None:
        """Register every exposed surface; no useful work (arch. 04 §3)."""
        api.register(ctx, self)
        tools.register(ctx, self)
        mcp.register(ctx, self)
        ctx.ui.register_view(
            id="pulls",
            label=ctx.resources.i18n.t("view.main.title"),
            icon="git-pull-request",
            route=f"/plugins/{ctx.plugin_id}/pulls",
            section="default",
            title=ctx.resources.i18n.t("view.main.title"),
            description=ctx.resources.i18n.t("view.main.description"),
        )
        ctx.capabilities.expose(
            CapabilityDefinition(
                kind="generic",
                name="pr-feed",
                version="2.0.0",
                description="Pull-request feed contract consumed by other plugins.",
                input_schema={
                    "type": "object",
                    "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}},
                    "additionalProperties": False,
                },
                output_schema={"type": "object"},
            ),
            self.handle_pr_feed,
        )

    async def on_start(self, ctx: PluginContext) -> None:
        """Restore the state, synchronise once and start the traced task."""
        self._stopped = False
        self._paused = False
        self._poll_interval = float(await ctx.config.get_async("poll_interval_seconds", 30.0))
        self._max_items = int(await ctx.config.get_async("max_items", 20))
        repositories = await ctx.config.get_async("repositories", [])
        self._repositories = [str(repository) for repository in repositories or []]

        stored = await ctx.storage.get_async(STORAGE_COLLECTION, STORAGE_KEY)
        if stored:
            self._revision = int(stored.get("revision", 0))
            self._synced_at = stored.get("synced_at")
            items = stored.get("items")
            if isinstance(items, list) and items:
                self._items = [dict(item) for item in items]

        await self.sync_once(ctx, reason="activation")

        if self._task is None or self._task.done():
            self._task = ctx.lifecycle.create_task(
                self._sync_loop(ctx), name="sync-loop", cancel_on_stop=True
            )
        ctx.lifecycle.set_health(
            "healthy",
            message="GitHub connector synchronised.",
            details={"revision": self._revision, "items": len(self._items)},
        )

    async def on_pause(self, ctx: PluginContext) -> None:
        """Suspend the scheduled synchronisation (idempotent)."""
        if self._paused:
            return
        self._paused = True
        ctx.logger.info("GitHub connector paused")

    async def on_resume(self, ctx: PluginContext) -> None:
        """Resume the scheduled synchronisation (idempotent)."""
        if not self._paused:
            return
        self._paused = False
        ctx.logger.info("GitHub connector resumed")

    async def on_stop(self, ctx: PluginContext) -> None:
        """Cancel the inventoried task and release the references (bounded,
        idempotent: a second Stop is a no-op, PLUGIN-CLS-002)."""
        if self._stopped:
            return
        self._stopped = True
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        self._paused = False
        ctx.logger.info("GitHub connector stopped")

    def health_check(self) -> HealthReport | None:
        """Report the synchronisation state (arch. 16 §3)."""
        if self._last_error is not None:
            return HealthReport(
                status="degraded",
                message=self._last_error,
                details={"revision": self._revision},
            )
        if self._synced_at is None:
            return HealthReport(status="degraded", message="No synchronisation yet.")
        return HealthReport(
            status="healthy",
            message="Last synchronisation succeeded.",
            details={
                "revision": self._revision,
                "synced_at": self._synced_at,
                "items": len(self._items),
                "paused": self._paused,
            },
        )

    # ------------------------------------------------------------ business ---

    async def _sync_loop(self, ctx: PluginContext) -> None:
        """Inventoried background loop: one synchronisation per interval."""
        try:
            while not self._stopped:
                await asyncio.sleep(self._poll_interval)
                if self._paused:
                    continue
                try:
                    await self.sync_once(ctx, reason="scheduled")
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    self._last_error = f"Scheduled synchronisation failed: {type(error).__name__}"
                    logger.warning("Scheduled synchronisation failed: %s", error)
        except asyncio.CancelledError:
            return

    async def sync_once(self, ctx: PluginContext, *, reason: str) -> dict[str, Any]:
        """Simulate one pull-request synchronisation and publish its event."""
        timestamp = await self._now(ctx)
        self._revision += 1
        self._synced_at = timestamp
        self._last_error = None
        await ctx.storage.set_async(
            STORAGE_COLLECTION,
            STORAGE_KEY,
            {
                "revision": self._revision,
                "synced_at": self._synced_at,
                "items": self._items,
            },
        )
        event = events.publish_synced(
            ctx,
            revision=self._revision,
            items=len(self._items),
            reason=reason,
        )
        self._last_event_id = event.event_id
        ctx.logger.info("Pull requests synchronised", revision=self._revision, reason=reason)
        return {
            "revision": self._revision,
            "synced_at": self._synced_at,
            "event_id": self._last_event_id,
            "event_type": events.synced_event_type(ctx),
            "items": len(self._items),
            "clock_source": self._clock_source,
        }

    async def _now(self, ctx: PluginContext) -> str:
        """Read the clock through the native tool, with a local fallback."""
        self._clock_source = "fallback"
        try:
            result = await ctx.tools.invoke_async(NOW_TOOL, {})
            if isinstance(result, dict) and result.get("utc_iso"):
                self._clock_source = "native"
                return str(result["utc_iso"])
        except Exception as error:
            logger.warning("Native clock unavailable: %s", error)
        return datetime.now(UTC).isoformat()

    def items(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Return a copy of the tracked pull requests (bounded by ``limit``)."""
        bound = len(self._items) if limit is None else max(0, min(limit, self._max_items))
        return [dict(item) for item in self._items[:bound]]

    def handle_pr_feed(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Handler of the ``pr-feed@2`` generic capability (arch. 11 §5)."""
        limit = payload.get("limit")
        bounded = int(limit) if isinstance(limit, int) and not isinstance(limit, bool) else None
        return self.feed(bounded)

    def feed(self, limit: int | None = None) -> dict[str, Any]:
        """The ``pr-feed@2`` payload (shared by the generic capability and the
        MCP tool)."""
        items = self.items(limit)
        return {
            "items": items,
            "total": len(self._items),
            "generated_at": self._synced_at or datetime.now(UTC).isoformat(),
        }

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def synced_at(self) -> str | None:
        return self._synced_at
