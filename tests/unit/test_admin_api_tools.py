"""Unit tests of the admin API tool endpoints (prompt 06-01 task 5, arch.
14 §4, CUI-506).

Fast paths on a real FastAPI app (:func:`create_core_http_app`) with a real
:class:`~orbit.core.api.service.CoreAdminApi` wired on the **real** tool
stack (StorageManager + the permission truth layer + ToolRegistry +
ToolManager over a temporary home): the recommendations projection, the
absence of any grant creation, the ``plugin_id`` filter, the
CAPABILITY_UNAVAILABLE answer of an unwired deployment and the tool risk
markers of the capabilities inventory.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import GrantRequest
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.permissions.requests import AccessRequestRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.storage.manager import StorageManager
from orbit.core.tools.manager import ToolManager
from orbit.core.tools.registry import ToolRegistry
from orbit.sdk.tools import ToolDefinition

pytestmark = pytest.mark.asyncio

_TOKEN = "test-loopback-token"
_REF = "tool:provider-a:github.list-prs@1"
_RECOMMENDED = "tool:core:http-request@1"


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {}


class _FakePluginManager:
    """Minimal stand-in for the PluginManager facade (the two methods the
    recommendations projection reads)."""

    def __init__(self, plugins: list[dict[str, Any]]) -> None:
        self._plugins = plugins

    def list_plugins(self) -> list[Any]:
        summaries = []
        for plugin in self._plugins:
            summary = type(
                "Summary",
                (),
                {
                    "plugin_id": plugin["plugin_id"],
                    "name": plugin.get("name"),
                    "state": PluginState.ACTIVE,
                },
            )()
            summaries.append(summary)
        return summaries

    def manifest_metadata(self, plugin_id: str) -> Any:
        for plugin in self._plugins:
            if plugin["plugin_id"] == plugin_id:
                return type(
                    "Metadata",
                    (),
                    {"recommended_tools": tuple(plugin.get("recommended_tools", ()))},
                )()
        return None

    def get_state(self, plugin_id: str) -> PluginState:
        """Registry-state stand-in of the 06-03 catalogue projection."""
        for plugin in self._plugins:
            if plugin["plugin_id"] == plugin_id:
                return PluginState.ACTIVE
        raise KeyError(plugin_id)


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


@pytest.fixture
async def tool_stack(storage: StorageManager):
    permissions = await build_permission_stack(storage)
    tool_registry = ToolRegistry(storage)
    await tool_registry.start()
    capabilities_provider = SdkCapabilitiesProvider(
        permissions.capabilities,
        None,
        permission_manager=permissions.manager,
        audit_log=permissions.audit,
    )
    tool_manager = ToolManager(
        tool_registry=tool_registry,
        capability_registry=permissions.capabilities,
        permission_manager=permissions.manager,
        audit_log=permissions.audit,
        request_registry=None,
        event_bus=None,
    )
    tool_manager.set_capabilities_provider(capabilities_provider)
    await tool_manager.start()
    try:
        yield tool_registry, tool_manager, permissions
    finally:
        await tool_manager.stop()
        await tool_registry.stop()
        await stop_permission_stack(permissions)


@pytest.fixture
async def requests_registry(storage: StorageManager, tool_stack):
    """The access-request truth of the 06-03 detail/guard scenarios."""
    _tool_registry, _tool_manager, permissions = tool_stack
    registry = AccessRequestRegistry(
        storage,
        permissions.audit,
        permissions.capabilities,
        permissions.authorization,
    )
    await registry.start()
    try:
        yield registry
    finally:
        await registry.stop()


def _api(
    storage: StorageManager,
    tool_manager: ToolManager | None,
    plugins: list[dict[str, Any]],
    *,
    tmp_path: Path,
    capability_registry: Any = None,
    authorization_registry: Any = None,
    access_request_registry: Any = None,
    audit_log: AuditLog | None = None,
    tool_registry: ToolRegistry | None = None,
) -> CoreAdminApi:
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=_FakePluginManager(plugins),  # type: ignore[arg-type]
        event_bus=EventBus(),
        plugins_data_dir=tmp_path / "data" / "plugins",
        capability_registry=capability_registry,
        authorization_registry=authorization_registry,
        access_request_registry=access_request_registry,
        audit_log=audit_log,
        tool_manager=tool_manager,
        tool_registry=tool_registry,
    )
    api._token_store._token = _TOKEN
    return api


def _app(api: CoreAdminApi) -> FastAPI:
    application = create_core_http_app(_Snapshot(), admin_api=api)
    application.state.core_admin_api = api
    return application


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_TOKEN}"}


async def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _definition(**overrides: Any) -> ToolDefinition:
    params: dict[str, Any] = {
        "name": "github.list-prs",
        "version": "1.4.2",
        "description": "Lists the pull requests.",
        "input_schema": {"type": "object"},
        "risk": "dangerous",
    }
    params.update(overrides)
    return ToolDefinition(**params)


class TestToolRecommendations:
    async def test_recommendations_project_the_manifest_suggestions(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any
    ) -> None:
        _tool_registry, tool_manager, _permissions = tool_stack
        api = _api(
            storage,
            tool_manager,
            [{"plugin_id": "consumer", "name": "Consumer", "recommended_tools": [_RECOMMENDED]}],
            tmp_path=tmp_path,
        )
        # The recommended native tool is not registered yet (06-02): the
        # suggestion states it, and no right exists (AC6).
        async with await _client(_app(api)) as client:
            response = await client.get("/api/core/tools/recommendations", headers=_headers())
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        group = body["items"][0]
        assert group["plugin_id"] == "consumer"
        assert group["plugin_name"] == "Consumer"
        assert group["state"] == PluginState.ACTIVE.value
        suggestion = group["tools"][0]
        assert suggestion["ref"] == _RECOMMENDED
        assert suggestion["registered"] is False
        assert suggestion["risk"] is None
        assert suggestion["authorization_state"] == "not_authorized"

    async def test_a_registered_recommendation_carries_its_contract_and_state(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any
    ) -> None:
        _tool_registry, tool_manager, permissions = tool_stack
        tool_manager.register_tool(
            plugin_id="provider-a",
            plugin_version="1.0.0",
            definition=_definition(risk="effectful"),
            handler=lambda args: {},
        )
        permissions.authorization.grant(
            GrantRequest(
                consumer="plugin:consumer",
                capability=parse_capability_ref(_REF),
                granted_by="user",
                reason="Unit scenario",
            )
        )
        api = _api(
            storage,
            tool_manager,
            [{"plugin_id": "consumer", "name": "Consumer", "recommended_tools": [_REF]}],
            tmp_path=tmp_path,
        )
        async with await _client(_app(api)) as client:
            response = await client.get("/api/core/tools/recommendations", headers=_headers())
        suggestion = response.json()["items"][0]["tools"][0]
        assert suggestion["ref"] == _REF
        assert suggestion["provider"] == "provider-a"
        assert suggestion["name"] == "github.list-prs"
        assert suggestion["registered"] is True
        assert suggestion["description"] == "Lists the pull requests."
        assert suggestion["risk"] == "effectful"
        assert suggestion["authorization_state"] == "authorized"

    async def test_the_plugin_id_filter_restricts_the_projection(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any
    ) -> None:
        _tool_registry, tool_manager, _permissions = tool_stack
        api = _api(
            storage,
            tool_manager,
            [
                {
                    "plugin_id": "consumer",
                    "name": "Consumer",
                    "recommended_tools": [_RECOMMENDED],
                },
                {"plugin_id": "silent", "name": "Silent"},
            ],
            tmp_path=tmp_path,
        )
        async with await _client(_app(api)) as client:
            everything = await client.get("/api/core/tools/recommendations", headers=_headers())
            filtered = await client.get(
                "/api/core/tools/recommendations",
                params={"plugin_id": "silent"},
                headers=_headers(),
            )
        assert everything.json()["total"] == 1
        assert filtered.json() == {"items": [], "total": 0}

    async def test_an_unwired_tool_surface_answers_capability_unavailable(
        self, tmp_path: Path, storage: StorageManager
    ) -> None:
        api = _api(storage, None, [], tmp_path=tmp_path)
        async with await _client(_app(api)) as client:
            response = await client.get("/api/core/tools/recommendations", headers=_headers())
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "CAPABILITY_UNAVAILABLE"

    async def test_the_endpoint_requires_the_loopback_token(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any
    ) -> None:
        _tool_registry, tool_manager, _permissions = tool_stack
        api = _api(storage, tool_manager, [], tmp_path=tmp_path)
        async with await _client(_app(api)) as client:
            response = await client.get("/api/core/tools/recommendations")
        assert response.status_code == 401


class TestCapabilityInventoryRisk:
    async def test_the_capability_inventory_carries_the_tool_risk(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any
    ) -> None:
        _tool_registry, tool_manager, permissions = tool_stack
        tool_manager.register_tool(
            plugin_id="provider-a",
            plugin_version="1.0.0",
            definition=_definition(risk="dangerous", audited=False),
            handler=lambda args: {},
        )
        api = _api(
            storage,
            tool_manager,
            [],
            tmp_path=tmp_path,
            capability_registry=permissions.capabilities,
        )
        async with await _client(_app(api)) as client:
            response = await client.get("/api/core/permissions/capabilities", headers=_headers())
        assert response.status_code == 200
        items = response.json()["items"]
        assert items[0]["kind"] == "tool"
        assert items[0]["risk"] == "dangerous"


# --- Catalogue and detail (prompt 06-03 tasks 1/2, CUI-601..603) ---------------

_CORE_REF = "tool:core:time.now@1"


def _register(
    tool_manager: ToolManager,
    *,
    name: str = "github.list-prs",
    provider: str = "provider-a",
    risk: str = "safe",
) -> str:
    """Register one tool through the standard door and return its ref."""
    tool_manager.register_tool(
        plugin_id=provider,
        plugin_version="1.0.0",
        definition=_definition(name=name, risk=risk),
        handler=lambda args: {},
    )
    return f"tool:{provider}:{name}@1"


def _full_api(
    storage: StorageManager,
    tool_stack: Any,
    requests_registry: AccessRequestRegistry,
    *,
    tmp_path: Path,
    plugins: list[dict[str, Any]],
) -> CoreAdminApi:
    """The admin API wired on the whole permission/tool truth layer."""
    tool_registry, tool_manager, permissions = tool_stack
    return _api(
        storage,
        tool_manager,
        plugins,
        tmp_path=tmp_path,
        capability_registry=permissions.capabilities,
        authorization_registry=permissions.authorization,
        access_request_registry=requests_registry,
        audit_log=permissions.audit,
        tool_registry=tool_registry,
    )


class TestToolsCatalogue:
    async def test_the_catalogue_projects_the_contract_fields(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any, requests_registry: Any
    ) -> None:
        ref = _register(tool_stack[1], risk="effectful")
        api = _full_api(
            storage,
            tool_stack,
            requests_registry,
            tmp_path=tmp_path,
            plugins=[{"plugin_id": "provider-a", "name": "Provider A"}],
        )
        async with await _client(_app(api)) as client:
            response = await client.get("/api/core/tools", headers=_headers())
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        row = body["items"][0]
        assert row["ref"] == ref
        assert row["name"] == "github.list-prs"
        assert row["major"] == 1
        assert row["version"] == "1.4.2"
        assert row["risk"] == "effectful"
        assert row["audited"] is False
        assert row["timeout_default"] == 10.0
        assert row["provider"]["plugin_id"] == "provider-a"
        assert row["provider"]["plugin_name"] == "Provider A"
        assert row["provider"]["plugin_state"] == "active"
        assert row["provider"]["is_core"] is False
        assert row["availability"]["status"] == "available"
        assert row["access"] == {"grants_active": 0, "requests_pending": 0}

    async def test_the_core_virtual_provider_is_active_never_withdrawn(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any, requests_registry: Any
    ) -> None:
        """DEC-P12 + the 06-03 availability fix: the native provider is not
        a plugin — a native tool renders ``available``, never the
        ``withdrawn`` ghost of the "absent" fallback."""
        _register(tool_stack[1], name="time.now", provider="core", risk="safe")
        api = _full_api(storage, tool_stack, requests_registry, tmp_path=tmp_path, plugins=[])
        async with await _client(_app(api)) as client:
            response = await client.get("/api/core/tools", headers=_headers())
        row = response.json()["items"][0]
        assert row["provider"]["is_core"] is True
        assert row["provider"]["plugin_state"] == "active"
        assert row["availability"]["status"] == "available"

    async def test_a_tool_whose_provider_is_gone_renders_withdrawn(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any, requests_registry: Any
    ) -> None:
        """CUI-602: a record whose provider left the registry is rendered
        ``withdrawn`` — never an active ghost (the honest server window
        before the withdrawal removes the record)."""
        _register(tool_stack[1])
        api = _full_api(storage, tool_stack, requests_registry, tmp_path=tmp_path, plugins=[])
        async with await _client(_app(api)) as client:
            response = await client.get("/api/core/tools", headers=_headers())
        row = response.json()["items"][0]
        assert row["availability"]["status"] == "withdrawn"
        assert row["provider"]["plugin_state"] == "absent"

    async def test_the_risk_status_provider_and_query_filters_narrow_the_catalogue(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any, requests_registry: Any
    ) -> None:
        tool_manager = tool_stack[1]
        _register(tool_manager, name="safe-one", risk="safe")
        _register(tool_manager, name="risky-one", provider="provider-b", risk="dangerous")
        # A third tool whose provider left the registry: the honest
        # server-side ``withdrawn`` row (CUI-602).
        _register(tool_manager, name="gone-one", provider="provider-gone", risk="safe")
        plugins = [
            {"plugin_id": "provider-a", "name": "Provider A"},
            {"plugin_id": "provider-b", "name": "Provider B"},
        ]
        api = _full_api(storage, tool_stack, requests_registry, tmp_path=tmp_path, plugins=plugins)
        async with await _client(_app(api)) as client:
            by_risk = await client.get(
                "/api/core/tools", params={"risk": "dangerous"}, headers=_headers()
            )
            by_status = await client.get(
                "/api/core/tools", params={"status": "withdrawn"}, headers=_headers()
            )
            by_provider = await client.get(
                "/api/core/tools", params={"provider": "provider-b"}, headers=_headers()
            )
            by_query = await client.get(
                "/api/core/tools", params={"q": "pull requests"}, headers=_headers()
            )
            by_query_miss = await client.get(
                "/api/core/tools", params={"q": "needle"}, headers=_headers()
            )
        refs = lambda body: [row["ref"] for row in body["items"]]  # noqa: E731
        assert refs(by_risk.json()) == ["tool:provider-b:risky-one@1"]
        assert refs(by_status.json()) == ["tool:provider-gone:gone-one@1"]
        assert refs(by_provider.json()) == ["tool:provider-b:risky-one@1"]
        assert refs(by_query.json()) == [
            "tool:provider-a:safe-one@1",
            "tool:provider-b:risky-one@1",
            "tool:provider-gone:gone-one@1",
        ]
        assert by_query_miss.json()["total"] == 0

    async def test_unknown_risk_or_status_answers_validation_failed(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any, requests_registry: Any
    ) -> None:
        api = _full_api(storage, tool_stack, requests_registry, tmp_path=tmp_path, plugins=[])
        async with await _client(_app(api)) as client:
            risk = await client.get(
                "/api/core/tools", params={"risk": "extreme"}, headers=_headers()
            )
            status = await client.get(
                "/api/core/tools", params={"status": "ghost"}, headers=_headers()
            )
        assert risk.status_code == 422
        assert risk.json()["error"]["code"] == "VALIDATION_FAILED"
        assert status.status_code == 422

    async def test_the_catalogue_requires_the_loopback_token(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any, requests_registry: Any
    ) -> None:
        api = _full_api(storage, tool_stack, requests_registry, tmp_path=tmp_path, plugins=[])
        async with await _client(_app(api)) as client:
            response = await client.get("/api/core/tools")
        assert response.status_code == 401


class TestToolDetail:
    async def test_the_detail_resolves_the_major_less_route_reference_and_unions_the_consumers(
        self,
        tmp_path: Path,
        storage: StorageManager,
        tool_stack: Any,
        requests_registry: AccessRequestRegistry,
    ) -> None:
        _tool_registry, tool_manager, permissions = tool_stack
        ref = _register(tool_manager)
        permissions.authorization.grant(
            GrantRequest(
                consumer="plugin:consumer-a",
                capability=parse_capability_ref(ref),
                granted_by="user",
                reason="Unit scenario",
            )
        )
        requests_registry.create("plugin:consumer-b", ref, "Need the pull requests")
        api = _full_api(
            storage,
            tool_stack,
            requests_registry,
            tmp_path=tmp_path,
            plugins=[
                {"plugin_id": "provider-a", "name": "Provider A"},
                {"plugin_id": "consumer-a", "name": "Consumer A"},
                {"plugin_id": "consumer-b", "name": "Consumer B"},
            ],
        )
        async with await _client(_app(api)) as client:
            # CUI-312 route form: 'tool:<provider>:<name>' without @major.
            response = await client.get(
                "/api/core/tools/tool:provider-a:github.list-prs", headers=_headers()
            )
        assert response.status_code == 200
        detail = response.json()
        assert detail["ref"] == ref
        assert detail["input_schema"] == {"type": "object"}
        assert detail["consumers"]
        by_consumer = {row["consumer"]: row for row in detail["consumers"]}
        assert by_consumer["plugin:consumer-a"]["state"] == "granted"
        assert by_consumer["plugin:consumer-a"]["grant_id"]
        assert by_consumer["plugin:consumer-b"]["state"] == "request_pending"
        assert by_consumer["plugin:consumer-b"]["request_id"]
        # The provider is a legitimate candidate too (known active consumer).
        assert by_consumer["plugin:provider-a"]["state"] == "not_authorized"

    async def test_the_last_usage_stamp_comes_from_the_read_only_audit(
        self,
        tmp_path: Path,
        storage: StorageManager,
        tool_stack: Any,
        requests_registry: AccessRequestRegistry,
    ) -> None:
        _tool_registry, _tool_manager, permissions = tool_stack
        ref = _register(tool_stack[1])
        permissions.audit.append(
            principal="plugin:consumer-a",
            object=ref,
            action=AuditAction.TOOL_INVOKED,
            result="ok",
            invocation_id="inv_1",
        )
        api = _full_api(
            storage,
            tool_stack,
            requests_registry,
            tmp_path=tmp_path,
            plugins=[{"plugin_id": "provider-a", "name": "Provider A"}],
        )
        async with await _client(_app(api)) as client:
            response = await client.get(f"/api/core/tools/{ref}", headers=_headers())
        row = next(
            consumer
            for consumer in response.json()["consumers"]
            if consumer["consumer"] == "plugin:consumer-a"
        )
        stamp = row["last_invocation"]
        assert stamp is not None
        assert stamp["action"] == "tool.invoked"
        assert stamp["result"] == "ok"
        assert stamp["invocation_id"] == "inv_1"

    async def test_an_unknown_or_malformed_reference_answers_not_found_or_validation(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any, requests_registry: Any
    ) -> None:
        api = _full_api(storage, tool_stack, requests_registry, tmp_path=tmp_path, plugins=[])
        async with await _client(_app(api)) as client:
            unknown = await client.get("/api/core/tools/tool:provider-a:ghost", headers=_headers())
            malformed = await client.get("/api/core/tools/not-a-ref", headers=_headers())
            not_tool = await client.get(
                "/api/core/tools/api:provider-a:ghost@1", headers=_headers()
            )
        assert unknown.status_code == 404
        assert malformed.status_code == 422
        assert not_tool.status_code == 422


class TestDangerousGrantGuard:
    """CUI-604/CONFIRM-002, server-side (prompt 06-03 §12): a grant on a
    ``dangerous`` tool without the traced confirmation flag is refused,
    journalised, and leaves no grant behind — whatever the client did."""

    async def test_a_dangerous_grant_without_confirmation_is_refused_and_audited(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any, requests_registry: Any
    ) -> None:
        ref = _register(tool_stack[1], risk="dangerous")
        permissions = tool_stack[2]
        api = _full_api(
            storage,
            tool_stack,
            requests_registry,
            tmp_path=tmp_path,
            plugins=[{"plugin_id": "provider-a", "name": "Provider A"}],
        )
        async with await _client(_app(api)) as client:
            response = await client.post(
                "/api/core/permissions/grants",
                json={"consumer": "plugin:consumer-a", "capability": ref, "reason": "E2E seed"},
                headers=_headers(),
            )
            grants = await client.get(
                "/api/core/permissions/grants", params={"capability": ref}, headers=_headers()
            )
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "VALIDATION_FAILED"
        assert error["details"]["dangerous_confirmation_required"] is True
        # No grant was created (the UI was never the protection, CUI-1701).
        assert grants.json()["total"] == 0
        # The refusal itself is journalised in the append-only audit.
        refusals = [
            entry
            for entry in permissions.audit.query(object=ref)
            if entry.action == "grant.refused"
        ]
        assert refusals, "expected a 'grant.refused' audit entry for the dangerous grant"
        assert refusals[0].result == "dangerous_confirmation_required"

    async def test_the_confirmed_dangerous_grant_is_applied_and_audited(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any, requests_registry: Any
    ) -> None:
        ref = _register(tool_stack[1], risk="dangerous")
        permissions = tool_stack[2]
        api = _full_api(
            storage,
            tool_stack,
            requests_registry,
            tmp_path=tmp_path,
            plugins=[{"plugin_id": "provider-a", "name": "Provider A"}],
        )
        async with await _client(_app(api)) as client:
            response = await client.post(
                "/api/core/permissions/grants",
                json={
                    "consumer": "plugin:consumer-a",
                    "capability": ref,
                    "reason": "Reviewed",
                    "dangerous_confirmed": True,
                },
                headers=_headers(),
            )
        assert response.status_code == 200
        grant = response.json()["grant"]
        assert grant["state"] == "active"
        assert grant["granted_by"] == "user"
        created = [
            entry
            for entry in permissions.audit.query(object=ref)
            if entry.action == AuditAction.GRANT_CREATED.value
        ]
        assert created

    async def test_a_safe_or_effectful_tool_needs_no_confirmation(
        self, tmp_path: Path, storage: StorageManager, tool_stack: Any, requests_registry: Any
    ) -> None:
        ref = _register(tool_stack[1], risk="effectful")
        api = _full_api(
            storage,
            tool_stack,
            requests_registry,
            tmp_path=tmp_path,
            plugins=[{"plugin_id": "provider-a", "name": "Provider A"}],
        )
        async with await _client(_app(api)) as client:
            response = await client.post(
                "/api/core/permissions/grants",
                json={"consumer": "plugin:consumer-a", "capability": ref},
                headers=_headers(),
            )
        assert response.status_code == 200
        assert response.json()["grant"]["state"] == "active"

    async def test_the_request_decision_branch_enforces_the_same_guard(
        self,
        tmp_path: Path,
        storage: StorageManager,
        tool_stack: Any,
        requests_registry: AccessRequestRegistry,
    ) -> None:
        ref = _register(tool_stack[1], risk="dangerous")
        request = requests_registry.create("plugin:consumer-a", ref, "Needs the dangerous tool")
        api = _full_api(
            storage,
            tool_stack,
            requests_registry,
            tmp_path=tmp_path,
            plugins=[{"plugin_id": "provider-a", "name": "Provider A"}],
        )
        async with await _client(_app(api)) as client:
            refused = await client.post(
                f"/api/core/permissions/requests/{request.request_id}/grant",
                headers=_headers(),
            )
            # The refused decision never consumed the request (no double
            # decision on a 422): it stays pending, no grant exists.
            still_pending = await client.get(
                "/api/core/permissions/requests",
                params={"state": "pending"},
                headers=_headers(),
            )
            grants = await client.get(
                "/api/core/permissions/grants", params={"capability": ref}, headers=_headers()
            )
            confirmed = await client.post(
                f"/api/core/permissions/requests/{request.request_id}/grant",
                json={"dangerous_confirmed": True},
                headers=_headers(),
            )
        assert refused.status_code == 422
        assert refused.json()["error"]["details"]["dangerous_confirmation_required"] is True
        assert any(
            item["request_id"] == request.request_id for item in still_pending.json()["items"]
        )
        assert grants.json()["total"] == 0
        assert confirmed.status_code == 200
        assert confirmed.json()["request"]["state"] == "granted"
        assert confirmed.json()["grant_id"]
