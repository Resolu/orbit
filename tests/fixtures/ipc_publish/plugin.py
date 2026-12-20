"""IPC view-publication fixture (prompt 15-07).

The plugin registers its navigation view during Initialize, then publishes the
descriptor during Start through ``ctx.ui.publish_view``: the revision is
allocated by the Core on the other side of ``orbit.ipc/1``.
"""

from __future__ import annotations

from orbit.sdk import OrbitPlugin, PluginContext

DESCRIPTOR: dict[str, object] = {
    "format": "orbit.view/1",
    "locale": "en",
    "state": {"message": "published over ipc"},
    "root": {
        "id": "main-panel",
        "type": "Panel",
        "variant": "standard",
        "children": [
            {
                "id": "message",
                "type": "Text",
                "variant": "title-md",
                "text": {"source": "state", "path": "message"},
            }
        ],
    },
}


class IpcPublishPlugin(OrbitPlugin):
    """Publishes one declarative view descriptor from the satellite."""

    def __init__(self) -> None:
        self.published: dict[str, object] | None = None
        self.huge_refused = False

    async def on_initialize(self, ctx: PluginContext) -> None:
        ctx.ui.register_view(
            id="main",
            label="IPC Publish",
            icon="bot",
            route="/plugins/ipc-publish/main",
        )

    async def on_start(self, ctx: PluginContext) -> None:
        self.published = ctx.ui.publish_view("main", DESCRIPTOR)
        # The oversize descriptor never crosses the channel: the SDK refuses
        # it locally with a canonical ValidationFailed.
        huge = dict(DESCRIPTOR)
        huge["state"] = {"huge": "x" * (2 * 1024 * 1024)}
        try:
            ctx.ui.publish_view("main", huge)
        except Exception as error:  # the fixture records the refusal
            from orbit.sdk.errors import ValidationFailed

            self.huge_refused = isinstance(error, ValidationFailed)
        ctx.events.publish(
            "plugin.ipc_publish.result",
            {"published": self.published, "huge_refused": self.huge_refused},
        )


def create_plugin() -> OrbitPlugin:
    """Return a fresh fixture plugin instance."""
    return IpcPublishPlugin()
