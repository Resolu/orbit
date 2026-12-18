"""In-process view-publication fixture (prompt 15-07).

Registers its navigation view during Initialize and publishes the descriptor
during Start: after a Core restart the running plugin republishes it by itself,
with no operator action.
"""

from __future__ import annotations

from orbit.sdk import OrbitPlugin, PluginContext

DESCRIPTOR: dict[str, object] = {
    "format": "orbit.view/1",
    "locale": "en",
    "state": {"message": "served by the active plugin"},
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


class PublicationPlugin(OrbitPlugin):
    """Publishes its view descriptor at every Start."""

    def __init__(self) -> None:
        self.view_id: str | None = None
        self.published: dict[str, object] | None = None

    async def on_initialize(self, ctx: PluginContext) -> None:
        self.view_id = ctx.ui.register_view(
            id="main",
            label="Publication Demo",
            icon="bot",
            route="/plugins/publication-demo/main",
        )

    async def on_start(self, ctx: PluginContext) -> None:
        self.published = ctx.ui.publish_view("main", DESCRIPTOR)


def create_plugin() -> OrbitPlugin:
    """Return a fresh fixture plugin instance."""
    return PublicationPlugin()
