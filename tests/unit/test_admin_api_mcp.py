"""Unit tests of the admin API MCP endpoints (prompt 08-03, ui 10).

Real FastAPI app on the real permission truth layer + the real McpGateway and
McpConsumptionManager: the exposure/consumption separation (CUI-1001), the
external session projection and states (CONN-001..003), the secret envelope
(CUI-1003: names and dates only, never a value), the two confirmed session
actions and the client revocation (CUI-1004/1006), and the arch. 13 §7 error
mapping of the aggregated errors tab.
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.mcp.consumption import McpConsumptionManager
from orbit.core.mcp.gateway import McpGateway
from orbit.core.permissions.audit import AuditAction
from orbit.core.permissions.authorization import GrantRequest
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.storage.manager import StorageManager
from orbit.sdk.mcp import McpServerSpec, McpToolDefinition

pytestmark = pytest.mark.asyncio

_TOKEN = "test-loopback-token"
_PLUGIN = "github-connector"


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {}


class _FakePluginManager:
    def __init__(self, plugins: list[dict[str, Any]]) -> None:
        self._plugins = plugins

    def list_plugins(self) -> list[Any]:
        return [
            type(
                "Summary",
                (),
                {
                    "plugin_id": plugin["plugin_id"],
                    "name": plugin.get("name"),
                    "state": plugin.get("state", PluginState.ACTIVE),
                },
            )()
            for plugin in self._plugins
        ]

    def get_state(self, plugin_id: str) -> PluginState:
        for plugin in self._plugins:
            if plugin["plugin_id"] == plugin_id:
                return plugin.get("state", PluginState.ACTIVE)
        raise KeyError(plugin_id)

    def manifest_metadata(self, plugin_id: str) -> Any:
        return None


def _set_state(registry: PluginRegistry, plugin_id: str, state: PluginState) -> None:
    now = "2026-12-12T00:00:00+00:00"
    with registry._write() as connection:
        connection.execute(
            "UPDATE plugin_registry SET state = ?, state_changed_at = ?, updated_at = ? "
            "WHERE plugin_id = ?",
            (state.value, now, now, plugin_id),
        )


_FAKE_SERVER = textwrap.dedent(
    """
    import json
    import sys

    for line in sys.stdin:
        message = json.loads(line)
        if "id" not in message:
            continue
        method = message.get("method")
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05", "capabilities": {},
                      "serverInfo": {"name": "fake-mcp", "version": "1"}}
        elif method == "tools/list":
            result = {"tools": [{"name": "echo", "description": "Echo"}]}
        elif method == "tools/call":
            result = {"content": [{"type": "text", "text": "ok"}]}
        else:
            result = {}
        print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}), flush=True)
    """
)


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


@pytest.fixture
async def mcp_stack(storage: StorageManager, tmp_path: Path):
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
    consumption = McpConsumptionManager(
        permission_manager=permissions.manager,
        authorization_registry=permissions.authorization,
        audit_log=permissions.audit,
        event_bus=event_bus,
    )
    gateway = McpGateway(
        capability_registry=permissions.capabilities,
        permission_manager=permissions.manager,
        audit_log=permissions.audit,
        plugin_registry=plugin_registry,
        authorization_registry=permissions.authorization,
        event_bus=event_bus,
        consumption_manager=consumption,
    )
    gateway.set_capabilities_provider(provider)
    await gateway.start()
    try:
        yield gateway, consumption, permissions, plugin_registry
    finally:
        # 12-04 diagnosis: the external sessions opened by ``_connect_external``
        # are owned by the consumption manager; close them before stopping the
        # stack so no fake MCP server process survives the test (a leaked
        # subprocess inheriting the test pipes can hang the whole run).
        consumption.stop_plugin(_PLUGIN)
        await gateway.stop()
        await event_bus.stop()
        await plugin_registry.stop()
        await stop_permission_stack(permissions)


def _api(
    tmp_path: Path,
    *,
    mcp_stack: Any,
    plugins: list[dict[str, Any]] | None = None,
) -> CoreAdminApi:
    gateway, consumption, permissions, _registry = mcp_stack
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=_FakePluginManager(
            plugins if plugins is not None else [{"plugin_id": _PLUGIN, "name": "GitHub Connector"}]
        ),  # type: ignore[arg-type]
        event_bus=EventBus(),
        plugins_data_dir=tmp_path / "data" / "plugins",
        capability_registry=permissions.capabilities,
        authorization_registry=permissions.authorization,
        audit_log=permissions.audit,
        mcp_gateway=gateway,
        mcp_consumption=consumption,
    )
    api._token_store._token = _TOKEN
    return api


def _app(api: CoreAdminApi) -> FastAPI:
    application = create_core_http_app(_Snapshot(), admin_api=api)
    application.state.core_admin_api = api
    return application


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_TOKEN}"}


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _connect_external(mcp_stack: Any, tmp_path: Path) -> str:
    gateway, _consumption, permissions, _registry = mcp_stack
    permissions.authorization.grant(
        GrantRequest(
            consumer=f"plugin:{_PLUGIN}",
            capability=parse_capability_ref("mcp:consume:external@1"),
            granted_by="test-admin",
            reason="test",
        )
    )
    script = tmp_path / "fake_mcp_server.py"
    script.write_text(_FAKE_SERVER, encoding="utf-8")
    return gateway.connect_external(
        plugin_id=_PLUGIN,
        spec=McpServerSpec(
            name="fake-mcp",
            command=(sys.executable, str(script)),
            env={"FAKE_TOKEN": "super-secret-value"},
            connect_timeout=10.0,
        ),
    )


class TestMcpAdminApi:
    async def test_overview_separates_exposure_and_consumption(
        self, tmp_path: Path, mcp_stack: Any
    ) -> None:
        gateway, _consumption, permissions, _registry = mcp_stack
        gateway.register_tool(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            definition=McpToolDefinition(
                name="list-prs",
                version="1.0.0",
                description="List pull requests",
                input_schema={"type": "object"},
            ),
            handler=lambda _payload: {},
        )
        permissions.authorization.grant(
            GrantRequest(
                consumer="mcp-client:claude-desktop",
                capability=parse_capability_ref(f"mcp:{_PLUGIN}:tool.list-prs@1"),
                granted_by="test-admin",
                reason="test",
            )
        )
        session_id = _connect_external(mcp_stack, tmp_path)
        api = _api(tmp_path, mcp_stack=mcp_stack)
        async with _client(_app(api)) as client:
            response = await client.get("/api/core/mcp", headers=_headers())
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["gateway_state"] == "running"
        assert body["exposure"][0]["plugin_id"] == _PLUGIN
        assert body["exposure"][0]["tools"] == 1
        assert body["exposure"][0]["resources"] == 0
        server = body["servers"][0]
        assert server["session_id"] == session_id
        assert server["state"] == "connected"
        assert server["env_keys"] == ["FAKE_TOKEN"]
        # CUI-1003: never a value, even inside the JSON payload.
        assert "super-secret-value" not in response.text
        client_row = body["clients"][0]
        assert client_row["principal"] == "mcp-client:claude-desktop"
        assert client_row["token"]["present"] is False
        assert client_row["token"]["masked"] is None

    async def test_exposure_detail_lists_entries_and_grants(
        self, tmp_path: Path, mcp_stack: Any
    ) -> None:
        gateway, _consumption, permissions, _registry = mcp_stack
        gateway.register_tool(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            definition=McpToolDefinition(
                name="list-prs",
                version="1.0.0",
                description="List pull requests",
                input_schema={"type": "object", "properties": {"limit": {"type": "integer"}}},
            ),
            handler=lambda _payload: {},
        )
        permissions.authorization.grant(
            GrantRequest(
                consumer="mcp-client:claude-desktop",
                capability=parse_capability_ref(f"mcp:{_PLUGIN}:tool.list-prs@1"),
                granted_by="test-admin",
                reason="test",
            )
        )
        api = _api(tmp_path, mcp_stack=mcp_stack)
        async with _client(_app(api)) as client:
            response = await client.get(f"/api/core/mcp/exposure/{_PLUGIN}", headers=_headers())
            missing = await client.get("/api/core/mcp/exposure/unknown", headers=_headers())
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["entries"][0]["kind"] == "tool"
        assert body["entries"][0]["name"] == "list-prs"
        assert body["entries"][0]["input_schema"]["properties"]["limit"]["type"] == "integer"
        assert body["grants"][0]["consumer"] == "mcp-client:claude-desktop"
        assert missing.status_code == 404

    async def test_stop_and_reconnect_are_audited(self, tmp_path: Path, mcp_stack: Any) -> None:
        _gateway, consumption, permissions, _registry = mcp_stack
        session_id = _connect_external(mcp_stack, tmp_path)
        api = _api(tmp_path, mcp_stack=mcp_stack)
        async with _client(_app(api)) as client:
            reconnect = await client.post(
                f"/api/core/mcp/sessions/{_PLUGIN}/{session_id}/reconnect",
                headers=_headers(),
            )
            stopped = await client.post(
                f"/api/core/mcp/sessions/{_PLUGIN}/{session_id}/stop", headers=_headers()
            )
        assert reconnect.status_code == 200, reconnect.text
        assert stopped.status_code == 200, stopped.text
        assert stopped.json()["state"] == "disconnected"
        assert consumption.active_sessions(_PLUGIN) == ()
        actions = {
            entry.action for entry in permissions.audit.query(action="mcp.session.stop", limit=10)
        }
        assert actions == {"mcp.session.stop"}
        reconnect_actions = {
            entry.action
            for entry in permissions.audit.query(action="mcp.session.reconnect", limit=10)
        }
        assert reconnect_actions == {"mcp.session.reconnect"}

    async def test_client_revocation_revokes_its_grants(
        self, tmp_path: Path, mcp_stack: Any
    ) -> None:
        _gateway, _consumption, permissions, _registry = mcp_stack
        grant = permissions.authorization.grant(
            GrantRequest(
                consumer="mcp-client:claude-desktop",
                capability=parse_capability_ref("mcp:some-plugin:tool.x@1"),
                granted_by="test-admin",
                reason="test",
            )
        )
        api = _api(tmp_path, mcp_stack=mcp_stack)
        async with _client(_app(api)) as client:
            refused_unconfirmed = await client.post(
                "/api/core/mcp/clients/Bad Name/revoke", headers=_headers()
            )
            response = await client.post(
                "/api/core/mcp/clients/claude-desktop/revoke", headers=_headers()
            )
        assert refused_unconfirmed.status_code == 422
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["revoked_grants"] == 1
        assert body["client"]["state"] == "revoked"
        assert body["client"]["grants_active"] == 0
        assert permissions.authorization.get(grant.grant_id).state.value == "revoked"

    async def test_errors_show_the_arch_13_mapping(self, tmp_path: Path, mcp_stack: Any) -> None:
        _gateway, _consumption, permissions, _registry = mcp_stack
        permissions.audit.append(
            principal=f"plugin:{_PLUGIN}",
            object="mcp:consume:fake-mcp",
            action=AuditAction.MCP_CONNECTION,
            result="failed",
            details={
                "plugin_id": _PLUGIN,
                "server": "fake-mcp",
                "session_id": "session-1",
                "error": "InvalidParams",
            },
        )
        permissions.audit.append(
            principal="mcp-client:claude-desktop",
            object="mcp:tools",
            action=AuditAction.ACCESS_DENIED,
            result="denied",
            details={"error": "PermissionDenied"},
        )
        api = _api(tmp_path, mcp_stack=mcp_stack)
        async with _client(_app(api)) as client:
            response = await client.get("/api/core/mcp", headers=_headers())
        assert response.status_code == 200
        codes = {row["orbit_code"] for row in response.json()["errors"]}
        assert {"VALIDATION_FAILED", "PERMISSION_DENIED"} <= codes

    async def test_unwired_deployment_answers_capability_unavailable(
        self, tmp_path: Path, storage: StorageManager
    ) -> None:
        api = CoreAdminApi(
            home=tmp_path,
            plugin_manager=_FakePluginManager([]),  # type: ignore[arg-type]
            event_bus=EventBus(),
            plugins_data_dir=tmp_path / "data" / "plugins",
        )
        api._token_store._token = _TOKEN
        async with _client(_app(api)) as client:
            response = await client.get("/api/core/mcp", headers=_headers())
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "CAPABILITY_UNAVAILABLE"
