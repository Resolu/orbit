from __future__ import annotations

from orbit.sdk import CapabilityDefinition, OrbitPlugin, PluginContext


class CapProviderPlugin(OrbitPlugin):
    async def on_initialize(self, ctx: PluginContext) -> None:
        ctx.capabilities.expose(
            CapabilityDefinition(
                kind="tool",
                name="echo",
                version="1.0.0",
                description="Echoes input",
                input_schema={
                    "type": "object",
                    "properties": {"message": {"type": "string"}},
                },
                output_schema={"type": "object"},
            ),
            lambda payload: {"echo": payload.get("message", "")},
        )

    async def on_stop(self) -> None:
        return None


def create_plugin() -> OrbitPlugin:
    return CapProviderPlugin()
