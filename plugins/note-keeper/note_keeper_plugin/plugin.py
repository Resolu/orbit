"""Implementation of the ``note-keeper`` plugin (ARCH-002).

The plugin keeps a bounded list of short notes in its own data space
(STOR-001) and exposes them through two tools, one generic capability and a
navigation view. It never imports ``orbit.core``: every Core mechanism is
reached through ``orbit.sdk``.

Lifecycle discipline (06, PLUGIN-CLS-002/004): Initialize only registers;
Start reads the configuration, restores the notes from storage and starts one
inventoried housekeeping task; Stop cancels that task and is idempotent.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from orbit.sdk import CapabilityDefinition, HealthReport, PluginContext

from . import tools

logger = logging.getLogger("orbit.plugins.note-keeper")

#: Storage collection/key holding the note list (STOR-001).
STORAGE_COLLECTION = "notes"
STORAGE_KEY = "index"

#: Canonical reference of the native clock tool (optional dependency).
NOW_TOOL = "tool:core:time.now@1"


class NoteKeeperPlugin:
    """Stores short notes and exposes them as tools, a capability and a view."""

    def __init__(self) -> None:
        self._notes: list[dict[str, Any]] = []
        self._max_notes: int = 50
        self._task: asyncio.Future[Any] | None = None
        self._paused: bool = False
        self._stopped: bool = True
        self._last_error: str | None = None
        self._clock_source: str = "unset"

    # ------------------------------------------------------------ lifecycle ---

    async def on_initialize(self, ctx: PluginContext) -> None:
        """Register every exposed surface; no useful work (06 §3.1)."""
        tools.register(ctx, self)
        ctx.capabilities.expose(
            CapabilityDefinition(
                kind="generic",
                name="note-feed",
                version="1.0.0",
                description="Read-only feed of the stored notes consumed by other plugins.",
                input_schema={
                    "type": "object",
                    "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 200}},
                    "additionalProperties": False,
                },
                output_schema={"type": "object"},
                idempotent=True,
            ),
            self.handle_note_feed,
        )
        ctx.ui.register_view(
            id="notes",
            label=ctx.resources.i18n.t("view.notes.title"),
            icon="book-open",
            route=f"/plugins/{ctx.plugin_id}/notes",
            section="default",
            title=ctx.resources.i18n.t("view.notes.title"),
            description=ctx.resources.i18n.t("view.notes.description"),
        )

    async def on_start(self, ctx: PluginContext) -> None:
        """Read config, restore the notes and start the traced task."""
        self._stopped = False
        self._paused = False
        self._max_notes = int(await ctx.config.get_async("max_notes", 50))

        stored = await ctx.storage.get_async(STORAGE_COLLECTION, STORAGE_KEY)
        if stored:
            items = stored.get("items")
            if isinstance(items, list):
                self._notes = [dict(item) for item in items if isinstance(item, dict)]

        ctx.lifecycle.set_health(
            "healthy",
            message="Note Keeper ready.",
            details={"notes": len(self._notes), "max_notes": self._max_notes},
        )
        ctx.events.publish(
            f"event.{ctx.plugin_id}.started",
            {"notes": len(self._notes), "max_notes": self._max_notes},
        )
        if self._task is None or self._task.done():
            self._task = ctx.lifecycle.create_task(
                self._housekeeping_loop(ctx), name="housekeeping", cancel_on_stop=True
            )

    async def on_pause(self, ctx: PluginContext) -> None:
        """Suspend the housekeeping task (idempotent)."""
        if self._paused:
            return
        self._paused = True
        ctx.logger.info("Note Keeper paused")

    async def on_resume(self, ctx: PluginContext) -> None:
        """Resume the housekeeping task (idempotent)."""
        if not self._paused:
            return
        self._paused = False
        ctx.logger.info("Note Keeper resumed")

    async def on_stop(self, ctx: PluginContext) -> None:
        """Cancel the inventoried task (bounded, idempotent, PLUGIN-CLS-002)."""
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
        ctx.logger.info("Note Keeper stopped")

    def health_check(self) -> HealthReport | None:
        """Report the storage state (16 §3)."""
        if self._last_error is not None:
            return HealthReport(
                status="degraded",
                message=self._last_error,
                details={"notes": len(self._notes)},
            )
        return HealthReport(
            status="healthy",
            message="Notes stored.",
            details={"notes": len(self._notes), "paused": self._paused},
        )

    # ------------------------------------------------------------ business ---

    async def _housekeeping_loop(self, ctx: PluginContext) -> None:
        """Inventoried loop trimming the note list to ``max_notes``."""
        try:
            while not self._stopped:
                await asyncio.sleep(30.0)
                if self._paused:
                    continue
                if len(self._notes) > self._max_notes:
                    self._notes = self._notes[-self._max_notes :]
                    await self._persist(ctx)
        except asyncio.CancelledError:
            return

    async def add_note(self, ctx: PluginContext, text: str) -> dict[str, Any]:
        """Append one note, trim to the bound and persist."""
        note = {
            "text": str(text),
            "created_at": await self._now(ctx),
            "id": f"note-{uuid.uuid4().hex[:8]}",
        }
        self._notes.append(note)
        if len(self._notes) > self._max_notes:
            self._notes = self._notes[-self._max_notes :]
        await self._persist(ctx)
        ctx.events.publish(f"event.{ctx.plugin_id}.added", {"id": note["id"]})
        return dict(note)

    def list_notes(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Return a copy of the notes, optionally bounded."""
        bound = len(self._notes) if limit is None else max(0, min(limit, len(self._notes)))
        return [dict(note) for note in self._notes[:bound]]

    def feed(self, limit: int | None = None) -> dict[str, Any]:
        """Payload of the ``note-feed@1`` generic capability."""
        items = self.list_notes(limit)
        return {"items": items, "total": len(self._notes)}

    def handle_note_feed(self, payload: Any) -> dict[str, Any]:
        """Handler of the ``note-feed@1`` generic capability (11 §5)."""
        limit = payload.get("limit") if isinstance(payload, dict) else None
        bounded = int(limit) if isinstance(limit, int) and not isinstance(limit, bool) else None
        return self.feed(bounded)

    async def _persist(self, ctx: PluginContext) -> None:
        try:
            await ctx.storage.set_async(STORAGE_COLLECTION, STORAGE_KEY, {"items": self._notes})
            self._last_error = None
        except Exception as error:  # the plugin stays alive, degraded
            self._last_error = f"Storage write failed: {type(error).__name__}"
            logger.warning("Storage write failed: %s", error)

    async def _now(self, ctx: PluginContext) -> str:
        """Read the clock through the native tool, with a local fallback."""
        self._clock_source = "fallback"
        try:
            result = await ctx.tools.invoke_async(NOW_TOOL, {})
            if isinstance(result, dict) and result.get("utc_iso"):
                self._clock_source = "native"
                return str(result["utc_iso"])
        except Exception as error:
            logger.debug("Native clock unavailable: %s", error)
        return datetime.now(UTC).isoformat()
