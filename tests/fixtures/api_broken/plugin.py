"""Test fixture plugin of the 07-03 E2E suite (CUI-902).

Declares an API surface in its manifest but never registers it during
Initialize: the Core reconciliation refuses the activation (MANIFEST-001)
and the plugin ends in a failure state. The UI must surface it as a banner,
never as a route line.
"""

from __future__ import annotations

from orbit.sdk import OrbitPlugin, PluginContext


class BrokenApiPlugin(OrbitPlugin):
    async def on_initialize(self, ctx: PluginContext) -> None:
        # Deliberately registers nothing: the declared `api:report` surface is
        # missing and the activation is compensated by the Core.
        ctx.logger.info("broken-api fixture: no API registration on purpose")


def create_plugin() -> OrbitPlugin:
    return BrokenApiPlugin()
