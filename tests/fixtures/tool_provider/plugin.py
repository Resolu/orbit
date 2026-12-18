"""Test fixture plugin of the 06-03 E2E suite (prompt §12).

Registers one ``safe`` tool and one ``dangerous`` tool through the
standard SDK door (``ctx.tools.register``): the SDK accepts the
``dangerous`` risk and forces ``audited`` (TOOL-002) — no native v1 tool
is dangerous (DEC-V27), so the reinforced-confirmation scenarios rely on
this fixture provider.
"""

from __future__ import annotations

from orbit.sdk import OrbitPlugin, PluginContext
from orbit.sdk.tools import ToolDefinition


class ToolProviderPlugin(OrbitPlugin):
    async def on_initialize(self, ctx: PluginContext) -> None:
        ctx.tools.register(
            ToolDefinition(
                name="report.gen",
                version="1.0.0",
                description="Generates a plain-text report.",
                input_schema={
                    "type": "object",
                    "properties": {"topic": {"type": "string"}},
                },
                output_schema={"type": "object"},
                risk="safe",
            ),
            lambda args: {"report": f"Report about {args.get('topic', 'nothing')}"},
        )
        ctx.tools.register(
            ToolDefinition(
                name="sys.exec",
                version="1.0.0",
                description="Executes a system command.",
                input_schema={
                    "type": "object",
                    "properties": {"command": {"type": "string"}},
                },
                risk="dangerous",
            ),
            lambda args: {"exit_code": 0},
        )


def create_plugin() -> OrbitPlugin:
    return ToolProviderPlugin()
