"""Stdio transport of ``orbit-mcp`` with the official MCP client (08-01 §8).

The test launches a real subprocess speaking the stdio transport
(``mcp.client.stdio.stdio_client``) and drives it with the official
``ClientSession``: the v1 transport of arch. 13 §3.1 is exercised end to
end, and the subprocess opens **no HTTP port** (GLOB-001).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

pytestmark = pytest.mark.integration

_SERVER_SCRIPT = '''
"""Minimal orbit-mcp stdio server used by the 08-01 integration test."""

import asyncio
import os
from pathlib import Path

from orbit.core.events.bus import EventBus
from orbit.core.mcp.gateway import McpGateway
from orbit.core.mcp.server import run_stdio
from orbit.core.permissions.audit import AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry, GrantRequest
from orbit.core.permissions.capabilities import CapabilityRegistry
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.storage.manager import StorageManager
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.mcp import McpAccess, McpToolDefinition

PLUGIN = "stdio-plugin"


def _activate(registry: PluginRegistry) -> None:
    registry.register_installed(
        plugin_id=PLUGIN,
        name=PLUGIN,
        version="1.0.0",
        execution_mode="in-process",
        folder_path="/plugins/" + PLUGIN,
        folder_fingerprint=None,
    )
    now = "2026-12-12T00:00:00+00:00"
    with registry._write() as connection:
        connection.execute(
            "UPDATE plugin_registry SET state = 'active', state_changed_at = ?, "
            "updated_at = ? WHERE plugin_id = ?",
            (now, now, PLUGIN),
        )


async def main() -> None:
    home = Path(os.environ["ORBIT_TEST_HOME"])
    storage = StorageManager(home)
    await storage.start()
    audit = AuditLog(storage)
    await audit.start()
    capabilities = CapabilityRegistry(storage)
    await capabilities.start()
    authorization = AuthorizationRegistry(storage, audit)
    await authorization.start()
    manager = PermissionManager(
        capability_registry=capabilities,
        authorization_registry=authorization,
        audit_log=audit,
    )
    await manager.start()
    plugins = PluginRegistry(storage)
    await plugins.start()
    _activate(plugins)
    bus = EventBus()
    await bus.start()
    provider = SdkCapabilitiesProvider(
        capabilities,
        bus,
        permission_manager=manager,
        audit_log=audit,
        authorization_registry=authorization,
    )
    gateway = McpGateway(
        capability_registry=capabilities,
        permission_manager=manager,
        audit_log=audit,
        plugin_registry=plugins,
        authorization_registry=authorization,
        event_bus=bus,
    )
    gateway.set_capabilities_provider(provider)
    gateway.set_host_loop(asyncio.get_running_loop())
    provider.set_host_loop(asyncio.get_running_loop())
    await gateway.start()
    access = McpAccess(
        ContextState(
            Identity(
                plugin_id=PLUGIN,
                plugin_version="1.0.0",
                instance_id="stdio-instance",
                sdk_version="1.6.0",
            )
        ),
        gateway,
    )
    ref = access.register_tool(
        McpToolDefinition(
            name="echo",
            description="Echo",
            input_schema={"type": "object", "properties": {}},
        ),
        lambda args: {"echo": dict(args)},
    )
    authorization.grant(
        GrantRequest(
            consumer="mcp-client:stdio-test",
            capability=parse_capability_ref(ref),
            granted_by="test-admin",
            reason="stdio integration test",
        )
    )
    await run_stdio(gateway, principal="mcp-client:stdio-test")


asyncio.run(main())
'''


async def test_stdio_transport_with_the_official_client(tmp_path: Path) -> None:
    script = tmp_path / "mcp_stdio_server.py"
    script.write_text(_SERVER_SCRIPT, encoding="utf-8")
    parameters = StdioServerParameters(
        command=sys.executable,
        args=[str(script)],
        env={
            **os.environ,
            "ORBIT_TEST_HOME": str(tmp_path / "home"),
        },
    )
    async with (
        stdio_client(parameters) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        assert [tool.name for tool in tools.tools] == ["echo"]
        result = await session.call_tool("echo", {"value": 5})
        assert result.isError is False
        assert '"value": 5' in result.content[0].text  # type: ignore[union-attr]
