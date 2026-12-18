"""Event publication of the ``github-connector`` plugin (arch. 03 §5).

Every event stays inside the plugin's own space ``event.<plugin-id>.*``
(PERM-001): no grant is required for it and no other plugin's event is
touched (ARCH-003).
"""

from __future__ import annotations

from typing import Any

from orbit.sdk import Event, PluginContext


def synced_event_type(ctx: PluginContext) -> str:
    """Canonical type of the synchronisation event of this plugin."""
    return f"event.{ctx.plugin_id}.synced"


def publish_synced(
    ctx: PluginContext,
    *,
    revision: int,
    items: int,
    reason: str,
) -> Event:
    """Publish one ``synced`` event (payload JSON-ready)."""
    payload: dict[str, Any] = {
        "revision": revision,
        "items": items,
        "reason": reason,
    }
    return ctx.events.publish(synced_event_type(ctx), payload)
