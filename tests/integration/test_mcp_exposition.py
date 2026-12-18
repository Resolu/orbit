"""Integration tests of ``orbit-mcp`` with a real MCP client (prompt 08-01 §8).

The server is built by :func:`orbit.core.mcp.server.create_mcp_server` and
driven by the official SDK client over the in-memory transport
(``create_connected_server_and_client_session``) — the same JSON-RPC session
as stdio, without a subprocess. The permission truth layer is real.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from pydantic import AnyUrl

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.events.bus import EventBus
from orbit.core.mcp.gateway import McpGateway
from orbit.core.mcp.server import create_mcp_server
from orbit.core.permissions.audit import AuditAction
from orbit.core.permissions.authorization import GrantRequest
from orbit.core.permissions.capabilities import CapabilityStatus
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.sdkhost.invocation import InvocationOptions
from orbit.core.storage.manager import StorageManager
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.mcp import (
    McpAccess,
    McpPromptArgument,
    McpPromptDefinition,
    McpResourceDefinition,
    McpToolDefinition,
)

pytestmark = pytest.mark.integration

_PLUGIN = "demo-plugin"


def _set_state(registry: PluginRegistry, plugin_id: str, state: PluginState) -> None:
    record = registry.get(plugin_id)
    assert record is not None
    now = "2026-12-12T00:00:00+00:00"
    with registry._write() as connection:
        connection.execute(
            "UPDATE plugin_registry SET state = ?, state_changed_at = ?, updated_at = ? "
            "WHERE plugin_id = ?",
            (state.value, now, now, plugin_id),
        )


def _mcp_access(gateway: McpGateway) -> McpAccess:
    state = ContextState(
        Identity(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            instance_id="demo-instance",
            sdk_version="1.6.0",
        )
    )
    return McpAccess(state, gateway)


def _grant(stack: dict[str, Any], consumer: str, capability: str) -> Any:
    return stack["permissions"].authorization.grant(
        GrantRequest(
            consumer=consumer,
            capability=parse_capability_ref(capability),
            granted_by="test-admin",
            reason="test",
        )
    )


@pytest.fixture
async def stack(tmp_path: Path) -> AsyncIterator[dict[str, Any]]:
    storage = StorageManager(tmp_path / "home")
    await storage.start()
    permissions = await build_permission_stack(storage)
    plugin_registry = PluginRegistry(storage)
    await plugin_registry.start()
    plugin_registry.register_installed(
        plugin_id=_PLUGIN,
        name=_PLUGIN,
        version="1.0.0",
        execution_mode="in-process",
        folder_path=f"/plugins/{_PLUGIN}",
        folder_fingerprint=None,
    )
    _set_state(plugin_registry, _PLUGIN, PluginState.ACTIVE)
    event_bus = EventBus()
    await event_bus.start()
    provider = SdkCapabilitiesProvider(
        permissions.capabilities,
        event_bus,
        permission_manager=permissions.manager,
        audit_log=permissions.audit,
        authorization_registry=permissions.authorization,
    )
    gateway = McpGateway(
        capability_registry=permissions.capabilities,
        permission_manager=permissions.manager,
        audit_log=permissions.audit,
        plugin_registry=plugin_registry,
        authorization_registry=permissions.authorization,
        event_bus=event_bus,
        invocation_options=InvocationOptions(handler_timeout_seconds=0.2),
    )
    gateway.set_capabilities_provider(provider)
    gateway.set_host_loop(asyncio.get_running_loop())
    provider.set_host_loop(asyncio.get_running_loop())
    await gateway.start()
    try:
        yield {
            "permissions": permissions,
            "plugin_registry": plugin_registry,
            "event_bus": event_bus,
            "gateway": gateway,
        }
    finally:
        await gateway.stop()
        await event_bus.stop()
        await plugin_registry.stop()
        await stop_permission_stack(permissions)
        await storage.stop()


@asynccontextmanager
async def _client(gateway: McpGateway, principal: str) -> AsyncIterator[Any]:
    server = create_mcp_server(gateway, principal=principal)
    async with create_connected_server_and_client_session(server) as session:
        yield session


def _register_surface(stack: dict[str, Any]) -> dict[str, str]:
    access = _mcp_access(stack["gateway"])
    tool_ref = access.register_tool(
        McpToolDefinition(
            name="echo",
            description="Echo",
            input_schema={
                "type": "object",
                "properties": {"value": {"type": "integer"}},
                "required": ["value"],
            },
        ),
        lambda args: {"echo": dict(args)},
    )
    resource_ref = access.register_resource(
        McpResourceDefinition(name="readme", description="Demo resource"),
        lambda: "hello resource",
    )
    prompt_ref = access.register_prompt(
        McpPromptDefinition(
            name="review",
            description="Review a topic",
            arguments=(McpPromptArgument(name="topic", required=True),),
        ),
        lambda args: f"Review {args['topic']}",
    )
    return {"tool": tool_ref, "resource": resource_ref, "prompt": prompt_ref}


async def test_discovery_is_filtered_per_client(stack: dict[str, Any]) -> None:
    refs = _register_surface(stack)
    _grant(stack, "mcp-client:alpha", refs["tool"])
    gateway: McpGateway = stack["gateway"]
    async with _client(gateway, "mcp-client:alpha") as session:
        tools = await session.list_tools()
        assert [tool.name for tool in tools.tools] == ["echo"]
        resources = await session.list_resources()
        # No grant on the resource: hidden even though the plugin is active.
        assert [str(resource.uri) for resource in resources.resources] == []
        prompts = await session.list_prompts()
        assert prompts.prompts == []
    async with _client(gateway, "mcp-client:beta") as session:
        assert (await session.list_tools()).tools == []


async def test_resource_and_prompt_appear_with_grants(stack: dict[str, Any]) -> None:
    refs = _register_surface(stack)
    _grant(stack, "mcp-client:alpha", refs["resource"])
    _grant(stack, "mcp-client:alpha", refs["prompt"])
    gateway: McpGateway = stack["gateway"]
    async with _client(gateway, "mcp-client:alpha") as session:
        resources = await session.list_resources()
        assert [str(resource.uri) for resource in resources.resources] == [
            f"orbit://plugins/{_PLUGIN}/readme"
        ]
        read = await session.read_resource(AnyUrl(f"orbit://plugins/{_PLUGIN}/readme"))
        assert read.contents[0].text == "hello resource"  # type: ignore[union-attr]
        prompts = await session.list_prompts()
        assert [prompt.name for prompt in prompts.prompts] == ["review"]
        rendered = await session.get_prompt("review", {"topic": "MCP"})
        assert rendered.messages[0].content.text == "Review MCP"  # type: ignore[union-attr]


async def test_authorized_invocation_returns_handler_result(stack: dict[str, Any]) -> None:
    refs = _register_surface(stack)
    _grant(stack, "mcp-client:alpha", refs["tool"])
    async with _client(stack["gateway"], "mcp-client:alpha") as session:
        result = await session.call_tool("echo", {"value": 7})
        assert result.isError is False
        assert json.loads(result.content[0].text) == {"echo": {"value": 7}}  # type: ignore[union-attr]


async def test_denied_invocation_is_visible_and_audited(stack: dict[str, Any]) -> None:
    _register_surface(stack)
    async with _client(stack["gateway"], "mcp-client:beta") as session:
        result = await session.call_tool("echo", {"value": 1})
    # The MCP SDK turns a handler error into an explicit isError result:
    # the refusal is visible, never a silent absence (arch. 13 §7).
    assert result.isError is True
    assert "PERMISSION_DENIED" in result.content[0].text  # type: ignore[union-attr]
    entries = stack["permissions"].audit.query(
        principal="mcp-client:beta", action=AuditAction.ACCESS_DENIED
    )
    assert entries, "the refusal is journalised, never silent (PERM-007)"


async def test_stopped_plugin_disappears_and_is_unavailable(stack: dict[str, Any]) -> None:
    refs = _register_surface(stack)
    _grant(stack, "mcp-client:alpha", refs["tool"])
    gateway: McpGateway = stack["gateway"]
    async with _client(gateway, "mcp-client:alpha") as session:
        assert len((await session.list_tools()).tools) == 1
        _set_state(stack["plugin_registry"], _PLUGIN, PluginState.DISABLED)
        gateway.withdraw_mcp(_PLUGIN, refs["tool"])
        assert (await session.list_tools()).tools == []
        result = await session.call_tool("echo", {"value": 1})
    assert result.isError is True
    assert "CAPABILITY_UNAVAILABLE" in result.content[0].text  # type: ignore[union-attr]


async def test_revocation_fails_the_next_invocation(stack: dict[str, Any]) -> None:
    refs = _register_surface(stack)
    grant = _grant(stack, "mcp-client:alpha", refs["tool"])
    async with _client(stack["gateway"], "mcp-client:alpha") as session:
        first = await session.call_tool("echo", {"value": 1})
        assert first.isError is False
        stack["permissions"].authorization.revoke(grant.grant_id)
        second = await session.call_tool("echo", {"value": 1})
    assert second.isError is True
    assert "PERMISSION_DENIED" in second.content[0].text  # type: ignore[union-attr]


async def test_invalid_params_never_reach_the_handler(stack: dict[str, Any]) -> None:
    calls: list[Any] = []
    gateway: McpGateway = stack["gateway"]
    ref = _mcp_access(gateway).register_tool(
        McpToolDefinition(
            name="strict",
            input_schema={
                "type": "object",
                "properties": {"x": {"type": "integer"}},
                "required": ["x"],
            },
        ),
        lambda args: calls.append(args),
    )
    _grant(stack, "mcp-client:alpha", ref)
    async with _client(gateway, "mcp-client:alpha") as session:
        result = await session.call_tool("strict", {"x": "nope"})
    assert result.isError is True
    assert "VALIDATION_FAILED" in result.content[0].text  # type: ignore[union-attr]
    assert calls == []


async def test_handler_timeout_is_masked_as_internal(stack: dict[str, Any]) -> None:
    gateway: McpGateway = stack["gateway"]

    def slow(_args: Any) -> str:
        time.sleep(1.0)
        return "late"

    ref = _mcp_access(gateway).register_tool(McpToolDefinition(name="slow"), slow)
    _grant(stack, "mcp-client:alpha", ref)
    async with _client(gateway, "mcp-client:alpha") as session:
        result = await session.call_tool("slow", {})
    assert result.isError is True
    assert "INTERNAL: TIMEOUT" in result.content[0].text  # type: ignore[union-attr]


async def test_paused_plugin_is_hidden_and_unavailable(stack: dict[str, Any]) -> None:
    refs = _register_surface(stack)
    _grant(stack, "mcp-client:alpha", refs["tool"])
    _set_state(stack["plugin_registry"], _PLUGIN, PluginState.PAUSED)
    stack["permissions"].capabilities.set_status(
        parse_capability_ref(refs["tool"]), CapabilityStatus.PAUSED
    )
    async with _client(stack["gateway"], "mcp-client:alpha") as session:
        assert (await session.list_tools()).tools == []
        result = await session.call_tool("echo", {"value": 1})
    assert result.isError is True
    assert "CAPABILITY_UNAVAILABLE" in result.content[0].text  # type: ignore[union-attr]
