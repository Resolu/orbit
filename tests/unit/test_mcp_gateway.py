"""Unit tests of the MCP exposition gateway (prompt 08-01 §8, arch. 13).

The scenarios exercise the real permission truth layer behind the real SDK
proxies (``PluginContext`` → ``ctx.mcp``): registration as a ``kind: mcp``
capability, filtered discovery for two principals, routed invocation with
audit, duplicate names, pause/stop liveness, revocation and manifest
reconciliation.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.events.bus import EventBus
from orbit.core.mcp.errors import McpPrincipalError
from orbit.core.mcp.gateway import McpGateway
from orbit.core.permissions.audit import AuditAction
from orbit.core.permissions.authorization import GrantRequest
from orbit.core.permissions.capabilities import CapabilityStatus
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.plugins.lifecycle.manager import LifecycleReconciliationGap
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.sdkhost.invocation import InvocationOptions
from orbit.core.storage.manager import StorageManager
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.errors import (
    CapabilityExposeError,
    CapabilityNotFound,
    CapabilityUnavailable,
    OperationTimeout,
    PermissionDenied,
    ValidationFailed,
)
from orbit.sdk.mcp import McpAccess, McpToolDefinition

pytestmark = pytest.mark.unit

_PLUGIN = "demo-plugin"
_OTHER = "other-plugin"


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


def _mcp_access(gateway: McpGateway, plugin_id: str) -> McpAccess:
    state = ContextState(
        Identity(
            plugin_id=plugin_id,
            plugin_version="1.0.0",
            instance_id=f"{plugin_id}-instance",
            sdk_version="1.6.0",
        )
    )
    return McpAccess(state, gateway)


def _grant(stack: dict[str, Any], consumer: str, capability: str) -> Any:
    permissions = stack["permissions"]
    return permissions.authorization.grant(
        GrantRequest(
            consumer=consumer,
            capability=parse_capability_ref(capability),
            granted_by="test-admin",
            reason="test",
        )
    )


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


@pytest.fixture
async def stack(storage: StorageManager):
    permissions = await build_permission_stack(storage)
    plugin_registry = PluginRegistry(storage)
    await plugin_registry.start()
    for plugin_id in (_PLUGIN, _OTHER):
        plugin_registry.register_installed(
            plugin_id=plugin_id,
            name=plugin_id,
            version="1.0.0",
            execution_mode="in-process",
            folder_path=f"/plugins/{plugin_id}",
            folder_fingerprint=None,
        )
        _set_state(plugin_registry, plugin_id, PluginState.ACTIVE)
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
            "provider": provider,
        }
    finally:
        await gateway.stop()
        await event_bus.stop()
        await plugin_registry.stop()
        await stop_permission_stack(permissions)


def _register_echo(stack: dict[str, Any], *, plugin_id: str = _PLUGIN, name: str = "echo") -> str:
    gateway: McpGateway = stack["gateway"]
    return _mcp_access(gateway, plugin_id).register_tool(
        McpToolDefinition(
            name=name,
            description="Echo the arguments",
            input_schema={"type": "object", "properties": {}, "additionalProperties": True},
        ),
        lambda args: {"echo": dict(args)},
    )


async def test_registration_exposes_a_kind_mcp_capability(stack: dict[str, Any]) -> None:
    ref = _register_echo(stack)
    assert ref == f"mcp:{_PLUGIN}:tool.echo@1"
    records = stack["permissions"].capabilities.list(kind="mcp", provider=_PLUGIN)
    assert [record.ref.name for record in records] == ["tool.echo"]
    # Discovery ≠ authorization: no grant, nothing listed (PERM-001).
    assert stack["gateway"].list_tools("mcp-client:alpha") == []


async def test_two_principals_see_different_lists(stack: dict[str, Any]) -> None:
    echo_ref = _register_echo(stack, name="echo")
    _register_echo(stack, name="secret")
    _grant(stack, "mcp-client:alpha", echo_ref)
    gateway: McpGateway = stack["gateway"]
    assert [entry.name for entry in gateway.list_tools("mcp-client:alpha")] == ["echo"]
    assert [entry.name for entry in gateway.list_tools("mcp-client:beta")] == []


async def test_duplicate_tool_name_across_plugins_is_rejected(stack: dict[str, Any]) -> None:
    _register_echo(stack, plugin_id=_PLUGIN, name="echo")
    with pytest.raises(CapabilityExposeError, match="already registered"):
        _register_echo(stack, plugin_id=_OTHER, name="echo")


async def test_invocation_without_grant_is_denied_and_audited(stack: dict[str, Any]) -> None:
    _register_echo(stack)
    gateway: McpGateway = stack["gateway"]
    with pytest.raises(PermissionDenied):
        gateway.call_tool("mcp-client:beta", "echo", {})
    entries = stack["permissions"].audit.query(
        principal="mcp-client:beta", action=AuditAction.ACCESS_DENIED
    )
    assert entries, "a refusal must never be silent (PERM-007, arch. 13 §7)"


async def test_invocation_with_grant_returns_handler_result(stack: dict[str, Any]) -> None:
    ref = _register_echo(stack)
    _grant(stack, "mcp-client:alpha", ref)
    result = stack["gateway"].call_tool("mcp-client:alpha", "echo", {"value": 3})
    assert result == {"echo": {"value": 3}}


async def test_revocation_is_effective_at_the_next_invocation(stack: dict[str, Any]) -> None:
    ref = _register_echo(stack)
    grant = _grant(stack, "mcp-client:alpha", ref)
    gateway: McpGateway = stack["gateway"]
    assert gateway.call_tool("mcp-client:alpha", "echo", {}) == {"echo": {}}
    stack["permissions"].authorization.revoke(grant.grant_id)
    with pytest.raises(PermissionDenied):
        gateway.call_tool("mcp-client:alpha", "echo", {})


async def test_invalid_params_never_reach_the_handler(stack: dict[str, Any]) -> None:
    calls: list[Any] = []
    gateway: McpGateway = stack["gateway"]
    ref = _mcp_access(gateway, _PLUGIN).register_tool(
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
    with pytest.raises(ValidationFailed):
        gateway.call_tool("mcp-client:alpha", "strict", {"x": "not-an-int"})
    assert calls == []


async def test_paused_plugin_is_hidden_and_unavailable(stack: dict[str, Any]) -> None:
    ref = _register_echo(stack)
    _grant(stack, "mcp-client:alpha", ref)
    _set_state(stack["plugin_registry"], _PLUGIN, PluginState.PAUSED)
    stack["permissions"].capabilities.set_status(parse_capability_ref(ref), CapabilityStatus.PAUSED)
    gateway: McpGateway = stack["gateway"]
    assert gateway.list_tools("mcp-client:alpha") == []
    with pytest.raises(CapabilityUnavailable):
        gateway.call_tool("mcp-client:alpha", "echo", {})


async def test_stopped_plugin_is_hidden_and_unavailable(stack: dict[str, Any]) -> None:
    ref = _register_echo(stack)
    _grant(stack, "mcp-client:alpha", ref)
    _set_state(stack["plugin_registry"], _PLUGIN, PluginState.DISABLED)
    gateway: McpGateway = stack["gateway"]
    gateway.withdraw_mcp(_PLUGIN, ref)  # LC-006: withdrawal before on_stop
    assert gateway.list_tools("mcp-client:alpha") == []
    with pytest.raises(CapabilityUnavailable):
        gateway.call_tool("mcp-client:alpha", "echo", {})


async def test_unknown_tool_is_not_found(stack: dict[str, Any]) -> None:
    gateway: McpGateway = stack["gateway"]
    with pytest.raises(CapabilityNotFound):
        gateway.call_tool("mcp-client:alpha", "nope", {})


async def test_handler_timeout_is_bounded(stack: dict[str, Any]) -> None:
    gateway: McpGateway = stack["gateway"]

    def slow(_args: Any) -> str:
        time.sleep(1.0)
        return "late"

    ref = _mcp_access(gateway, _PLUGIN).register_tool(McpToolDefinition(name="slow"), slow)
    _grant(stack, "mcp-client:alpha", ref)
    with pytest.raises(OperationTimeout):
        gateway.call_tool("mcp-client:alpha", "slow", {})


async def test_manifest_reconciliation_is_exact(stack: dict[str, Any]) -> None:
    _register_echo(stack)
    gateway: McpGateway = stack["gateway"]
    result = gateway.reconcile_configured_mcp(_PLUGIN, ("tool.echo",))
    assert result["undeclared"] == ()
    with pytest.raises(LifecycleReconciliationGap):
        gateway.reconcile_configured_mcp(_PLUGIN, ("tool.missing",))
    downgraded = gateway.reconcile_configured_mcp(_PLUGIN, ())
    assert downgraded["undeclared"] == ("tool.echo",)


async def test_http_transport_is_an_explicit_frontier(stack: dict[str, Any]) -> None:
    from orbit.core.mcp.server import mount_streamable_http

    gateway: McpGateway = stack["gateway"]
    with pytest.raises(McpPrincipalError):
        gateway.resolve_http_principal("some-token")
    with pytest.raises(McpPrincipalError):
        mount_streamable_http(object(), gateway)


async def test_registration_outside_initialize_is_rejected(stack: dict[str, Any]) -> None:
    gateway: McpGateway = stack["gateway"]
    state = ContextState(
        Identity(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            instance_id="instance",
            sdk_version="1.6.0",
        )
    )
    state.end_initialize()
    access = McpAccess(state, gateway)
    with pytest.raises(CapabilityExposeError):
        access.register_tool(McpToolDefinition(name="late"), lambda args: args)


async def test_blank_client_name_has_no_principal(stack: dict[str, Any]) -> None:
    gateway: McpGateway = stack["gateway"]
    assert gateway.resolve_stdio_principal("Claude-Desktop") == "mcp-client:claude-desktop"
    with pytest.raises(McpPrincipalError):
        gateway.resolve_stdio_principal("   ")
    with pytest.raises(McpPrincipalError):
        gateway.resolve_stdio_principal("Claude Desktop")
