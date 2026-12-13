"""Implementation of the ``ci-monitor`` consumer plugin (ARCH-002/003/004).

The plugin demonstrates the documented capability cycle of arch. 11 §8 from
the consumer side:

1. discovery of the active ``generic`` capabilities (a wide read: the
   capability is visible even when it is not authorized);
2. a **non-blocking** access request when the state is ``not_authorized``;
3. a degraded mode while the human decision is pending (the plugin keeps
   running, it never waits for the grant);
4. the authorized invocation once a grant exists;
5. a clean degraded mode after a revocation: ``PermissionDenied`` is a
   normal state (arch. 07 §6), never a crash and never a retry loop.

The plugin never imports nor names the provider plugin: it resolves the
``pr-feed`` contract through the CapabilityRegistry only (ARCH-003).
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from orbit.sdk import (
    AuthorizationState,
    CapabilityNotFound,
    CapabilityUnavailable,
    HealthReport,
    PermissionDenied,
    PluginContext,
    SdkError,
)

from . import api

logger = logging.getLogger("orbit.plugins.ci-monitor")

#: Canonical reference of the native clock tool consumed by the plugin.
NOW_TOOL: str = "tool:core:time.now@1"

#: Storage collection/key of the consumer state (STOR-001).
STORAGE_COLLECTION: str = "feed"
STORAGE_KEY: str = "state"

_ACCESS_REASON: str = (
    "CI Monitor needs the pull-request feed to display open pull requests in its status page."
)


class CiMonitorPlugin:
    """Consumer of the ``pr-feed`` contract with a clean degraded mode."""

    def __init__(self) -> None:
        self._ctx: PluginContext | None = None
        self._task: asyncio.Future[Any] | None = None
        self._paused: bool = False
        self._stopped: bool = True
        self._poll_interval: float = 30.0
        self._contract: str = "pr-feed"
        self._limit: int = 10
        self._mode: str = "degraded"
        self._reason: str = "not_started"
        self._detail: str = ""
        self._capability: str | None = None
        self._requested: bool = False
        self._request_id: str | None = None
        self._items: list[dict[str, Any]] = []
        self._last_sync: str | None = None
        self._last_trigger: str = ""
        self._clock_source: str = "unset"

    # ------------------------------------------------------------ lifecycle ---

    async def on_initialize(self, ctx: PluginContext) -> None:
        """Register the API surface only (Initialize is fast, arch. 06 §3.1)."""
        self._ctx = ctx
        api.register(ctx, self)

    async def on_start(self, ctx: PluginContext) -> None:
        """Read the configuration, restore the state and start the traced task."""
        self._ctx = ctx
        self._stopped = False
        self._paused = False
        self._poll_interval = float(await ctx.config.get_async("poll_interval_seconds", 30.0))
        self._contract = str(await ctx.config.get_async("feed_contract", "pr-feed"))
        self._limit = int(await ctx.config.get_async("limit", 10))

        stored = await ctx.storage.get_async(STORAGE_COLLECTION, STORAGE_KEY)
        if stored:
            self._mode = str(stored.get("mode", self._mode))
            self._reason = str(stored.get("reason", self._reason))
            self._request_id = stored.get("request_id")
            self._requested = self._request_id is not None
            self._capability = stored.get("capability")
            items = stored.get("items")
            if isinstance(items, list):
                self._items = [dict(item) for item in items]
            self._last_sync = stored.get("last_sync")

        await self.refresh("activation")

        if self._task is None or self._task.done():
            self._task = ctx.lifecycle.create_task(
                self._watch_loop(ctx), name="feed-watch", cancel_on_stop=True
            )

    async def on_pause(self, ctx: PluginContext) -> None:
        """Suspend the scheduled refresh (idempotent)."""
        if self._paused:
            return
        self._paused = True
        ctx.logger.info("CI Monitor paused")

    async def on_resume(self, ctx: PluginContext) -> None:
        """Resume the scheduled refresh (idempotent)."""
        if not self._paused:
            return
        self._paused = False
        ctx.logger.info("CI Monitor resumed")

    async def on_stop(self, ctx: PluginContext) -> None:
        """Cancel the inventoried task and clear the context (bounded,
        idempotent, PLUGIN-CLS-002/004)."""
        if self._stopped:
            return
        self._stopped = True
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        self._ctx = None
        self._paused = False
        ctx.logger.info("CI Monitor stopped")

    def health_check(self) -> HealthReport | None:
        """Report the feed consumption state (arch. 16 §3)."""
        if self._mode == "active":
            return HealthReport(
                status="healthy",
                message="Pull-request feed consumed.",
                details={"items": len(self._items), "capability": self._capability},
            )
        return HealthReport(
            status="degraded",
            message=f"Feed unavailable ({self._reason}).",
            details={
                "reason": self._reason,
                "detail": self._detail,
                "capability": self._capability,
                "request_id": self._request_id,
            },
        )

    # ------------------------------------------------------------ business ---

    async def _watch_loop(self, ctx: PluginContext) -> None:
        """Inventoried loop: one refresh per interval, never a tight retry."""
        try:
            while not self._stopped:
                await asyncio.sleep(self._poll_interval)
                if self._paused:
                    continue
                try:
                    await self.refresh("scheduled")
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    logger.warning("Scheduled refresh failed: %s", error)
        except asyncio.CancelledError:
            return

    async def refresh(
        self, trigger: str, *, attempt_when_unauthorized: bool = False
    ) -> dict[str, Any]:
        """Run one discovery → request → invoke cycle, then return the status.

        One attempt per call: every failure lands in the degraded mode, so the
        caller (route or loop) can never spin on a refusal.
        """
        ctx = self._ctx
        self._last_trigger = trigger
        if ctx is None:
            return self.status()
        await self._now(ctx)  # consume a native core tool on every refresh

        try:
            descriptions = await ctx.capabilities.discover_async(kind="generic")
        except SdkError as error:
            await self._degrade(ctx, "discovery_failed", type(error).__name__)
            return self.status()

        target = next((entry for entry in descriptions if entry.name == self._contract), None)
        if target is None:
            if self._mode == "active" and self._capability is not None:
                await self._invoke_once(ctx, self._capability)
                return self.status()
            await self._degrade(
                ctx, "capability_not_found", f"No active provider for {self._contract!r}"
            )
            return self.status()

        self._capability = target.ref
        state = target.authorization_state
        if state is AuthorizationState.NOT_AUTHORIZED and not self._requested:
            try:
                request = await ctx.capabilities.request_access_async(target.ref, _ACCESS_REASON)
            except SdkError as error:
                await self._degrade(ctx, "request_failed", type(error).__name__)
                return self.status()
            self._request_id = request.request_id
            self._requested = True

        if state is not AuthorizationState.AUTHORIZED:
            if self._mode == "active" or attempt_when_unauthorized:
                # A revocation can land between two loops (or an operator asks
                # for an explicit refresh): attempt the invocation once so the
                # Core refusal is observed and handled normally (arch. 11 §8
                # step 5), never retried.
                await self._invoke_once(ctx, target.ref)
                return self.status()
            reason = (
                "request_rejected" if state is AuthorizationState.REJECTED else "awaiting_grant"
            )
            await self._degrade(ctx, reason, f"Authorization state: {state.value}")
            return self.status()

        await self._invoke_once(ctx, target.ref)
        return self.status()

    async def _invoke_once(self, ctx: PluginContext, capability: str) -> None:
        """Invoke the capability exactly once and map every failure to the
        documented degraded state."""
        try:
            result = await ctx.capabilities.invoke_async(capability, {"limit": self._limit})
        except PermissionDenied as error:
            await self._degrade(ctx, "permission_denied", str(error))
            return
        except CapabilityUnavailable as error:
            await self._degrade(ctx, "capability_unavailable", str(error))
            return
        except CapabilityNotFound as error:
            await self._degrade(ctx, "capability_missing", str(error))
            return
        except SdkError as error:
            await self._degrade(ctx, "sdk_error", f"{type(error).__name__}: {error}")
            return
        except Exception as error:
            await self._degrade(ctx, "unexpected_error", type(error).__name__)
            return
        items = result.get("items") if isinstance(result, dict) else None
        await self._activate(ctx, [dict(item) for item in items or [] if isinstance(item, dict)])

    async def _activate(self, ctx: PluginContext, items: list[dict[str, Any]]) -> None:
        """Record a successful consumption."""
        self._mode = "active"
        self._reason = "authorized"
        self._detail = ""
        self._items = items
        self._last_sync = await self._now(ctx)
        await self._persist(ctx)
        ctx.lifecycle.set_health("healthy", message="Feed consumed.", details={"items": len(items)})
        self._publish(ctx, "updated", {"items": len(items)})

    async def _degrade(self, ctx: PluginContext, reason: str, detail: str) -> None:
        """Record a degraded state (no exception escapes, no retry)."""
        changed = reason != self._reason or self._mode != "degraded"
        self._mode = "degraded"
        self._reason = reason
        self._detail = detail
        await self._persist(ctx)
        ctx.lifecycle.set_health(
            "degraded", message=f"Feed unavailable ({reason}).", details={"detail": detail}
        )
        if changed:
            self._publish(ctx, "degraded", {"reason": reason})

    async def _persist(self, ctx: PluginContext) -> None:
        await ctx.storage.set_async(
            STORAGE_COLLECTION,
            STORAGE_KEY,
            {
                "mode": self._mode,
                "reason": self._reason,
                "detail": self._detail,
                "capability": self._capability,
                "request_id": self._request_id,
                "items": self._items,
                "last_sync": self._last_sync,
            },
        )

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

    def _publish(self, ctx: PluginContext, suffix: str, payload: dict[str, Any]) -> None:
        """Publish an event in the plugin's own space (PERM-001); never fatal."""
        with suppress(Exception):
            ctx.events.publish(f"event.{ctx.plugin_id}.{suffix}", payload)

    # --------------------------------------------------------------- status ---

    def status(self) -> dict[str, Any]:
        """JSON-ready projection served by the API routes."""
        return {
            "mode": self._mode,
            "reason": self._reason,
            "detail": self._detail,
            "contract": self._contract,
            "capability": self._capability,
            "request_id": self._request_id,
            "items": self._items,
            "item_count": len(self._items),
            "last_sync": self._last_sync,
            "last_trigger": self._last_trigger,
            "clock_source": self._clock_source,
            "config": {
                "poll_interval_seconds": self._poll_interval,
                "feed_contract": self._contract,
                "limit": self._limit,
            },
        }
