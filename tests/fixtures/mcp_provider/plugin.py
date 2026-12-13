"""Test fixture plugin of the 08-03 E2E suite (prompt §8).

It exposes one MCP tool through ``ctx.mcp`` (the exposure role) and tries to
consume two external stdio servers (the consumption role). The connection is
authorized by a grant created by the E2E test *after* the Core starts, so the
first activation legitimately refuses it: the plugin logs and keeps running,
then the test grants ``mcp:consume:external`` and reactivates it.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from orbit.sdk import OrbitPlugin, PluginContext
from orbit.sdk.mcp import McpServerSpec, McpToolDefinition

logger = logging.getLogger("orbit.plugins.mcp-provider")

_SERVER = Path(__file__).resolve().parent / "fake_server.py"


class McpProviderPlugin(OrbitPlugin):
    async def on_initialize(self, ctx: PluginContext) -> None:
        ctx.mcp.register_tool(
            McpToolDefinition(
                name="echo",
                version="1.0.0",
                description="Echoes a message through the MCP surface.",
                input_schema={
                    "type": "object",
                    "properties": {"message": {"type": "string"}},
                },
            ),
            lambda arguments: {"echo": arguments.get("message", "")},
        )
        for name, env in (
            ("fake-alpha", {"FAKE_TOKEN": "super-secret-e2e-value"}),
            ("fake-beta", {}),
        ):
            try:
                session = ctx.mcp.connect_external(
                    McpServerSpec(
                        name=name,
                        command=(sys.executable, str(_SERVER)),
                        env=env,
                    )
                )
                session.list_tools()
            except Exception as error:
                logger.warning("External MCP %s not connected: %s", name, error)

    async def on_stop(self) -> None:
        return None


def create_plugin() -> OrbitPlugin:
    return McpProviderPlugin()
