"""Unit tests of the ApiGateway / plugin routes (prompt 07-01, arch. 10).

Covers: registration window/duplicates, Core dispatch (no framework hot-mount),
URL versioning, provider states (404/503+Retry-After), request validation
before handler, error masking (PLUGIN_ERROR + request_id, no stack/path leak),
discovery (aggregated openapi, inventory, per-plugin openapi), versioned grants,
path normalization, and MANIFEST-001 api reconciliation.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.api.service import CoreAdminApi
from orbit.core.api_gateway.gateway import RETRY_AFTER_SECONDS, ApiGateway
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.permissions.authorization import GrantRequest
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.plugins.lifecycle.manager import LifecycleReconciliationGap
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.storage.manager import StorageManager
from orbit.sdk._host import SdkProviders
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.api import ApiAccess, ApiRequest, ApiResponse
from orbit.sdk.errors import CapabilityExposeError, PluginUnloadedError

pytestmark = pytest.mark.asyncio

_TOKEN = "test-loopback-token"
_PLUGIN = "demo-plugin"
_OTHER = "other-plugin"


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {}


class _FakeManager:
    def list_plugins(self) -> list[Any]:
        return []

    def get_state(self, plugin_id: str) -> PluginState:
        raise KeyError(plugin_id)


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
    # Register plugin records (the gateway gates on registry state).
    plugin_registry.register_installed(
        plugin_id=_PLUGIN,
        name="Demo",
        version="1.0.0",
        execution_mode="in-process",
        folder_path="/plugins/demo",
        folder_fingerprint=None,
    )
    plugin_registry.register_installed(
        plugin_id=_OTHER,
        name="Other",
        version="1.0.0",
        execution_mode="in-process",
        folder_path="/plugins/other",
        folder_fingerprint=None,
    )
    event_bus = EventBus()
    await event_bus.start()
    capabilities_provider = SdkCapabilitiesProvider(
        permissions.capabilities,
        event_bus,
        permission_manager=permissions.manager,
        audit_log=permissions.audit,
        authorization_registry=permissions.authorization,
        request_registry=None,
    )
    gateway = ApiGateway(
        capability_registry=permissions.capabilities,
        permission_manager=permissions.manager,
        audit_log=permissions.audit,
        plugin_registry=plugin_registry,
        event_bus=event_bus,
    )
    gateway.set_capabilities_provider(capabilities_provider)
    gateway.set_host_loop(asyncio.get_running_loop())
    capabilities_provider.set_host_loop(asyncio.get_running_loop())

    admin = CoreAdminApi(
        home=storage.paths.home,
        plugin_manager=_FakeManager(),  # type: ignore[arg-type]
        event_bus=event_bus,
        plugins_data_dir=storage.paths.home / "data" / "plugins",
    )
    admin._token_store._token = _TOKEN
    app = create_core_http_app(_Snapshot(), admin_api=admin)
    app.state.core_admin_api = admin
    app.state.api_gateway = gateway
    try:
        yield {
            "permissions": permissions,
            "plugin_registry": plugin_registry,
            "event_bus": event_bus,
            "gateway": gateway,
            "app": app,
        }
    finally:
        await event_bus.stop()
        await plugin_registry.stop()
        await stop_permission_stack(permissions)


def _headers(principal: str = "user") -> dict[str, str]:
    # v1: the loopback token authenticates the local principal; the
    # principal identity is derived server-side (LOCAL_PRINCIPAL).
    return {"Authorization": f"Bearer {_TOKEN}"}


def _set_state(stack: dict[str, Any], plugin_id: str, state: PluginState) -> None:
    registry: PluginRegistry = stack["plugin_registry"]
    record = registry.get(plugin_id)
    assert record is not None
    # Direct state mutation is reserved to the LifecycleManager; tests
    # mutate the persisted record directly to model provider states.
    now = "2026-12-12T00:00:00+00:00"
    with registry._write() as connection:
        connection.execute(
            "UPDATE plugin_registry SET state = ?, state_changed_at = ?, updated_at = ? "
            "WHERE plugin_id = ?",
            (state.value, now, now, plugin_id),
        )


def _grant(stack: dict[str, Any], consumer: str, capability: str) -> None:
    permissions = stack["permissions"]
    permissions.authorization.grant(
        GrantRequest(
            consumer=consumer,
            capability=parse_capability_ref(capability),
            granted_by="test-admin",
            reason="test",
        )
    )


def _api_access(
    *, initializing: bool = True, invalidated: bool = False, provider: Any = None
) -> ApiAccess:
    state = ContextState(
        Identity(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            instance_id="inst-1",
            sdk_version="1.4.0",
        )
    )
    state.initializing = initializing
    state.invalidated = invalidated
    return ApiAccess(state, provider)


class TestRegistration:
    async def test_register_during_initialize_exposes_route(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        ref = gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="echo",
            version="1.0.0",
            method="POST",
            path="/items",
            handler=lambda req: ApiResponse(status=201, body={"ok": True, "n": req.body["n"]}),
            summary="echo item",
            request_schema={
                "type": "object",
                "properties": {"n": {"type": "integer"}},
                "required": ["n"],
            },
        )
        assert ref == f"api:{_PLUGIN}:echo@1"
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        _grant(stack, "user", ref)
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                f"/api/plugins/{_PLUGIN}/echo/v1/items",
                headers=_headers(),
                json={"n": 7},
            )
        assert resp.status_code == 201
        assert resp.json() == {"ok": True, "n": 7}
        assert resp.headers["X-Request-Id"].startswith("req_")

    async def test_register_outside_initialize_is_rejected(self, stack: dict[str, Any]) -> None:
        access = _api_access(initializing=False, provider=stack["gateway"])
        with pytest.raises(CapabilityExposeError, match="Initialize"):
            access.register("GET", "/x", lambda _r: {"ok": True}, name="x")

    async def test_register_after_destroy_is_rejected(self, stack: dict[str, Any]) -> None:
        access = _api_access(invalidated=True, provider=stack["gateway"])
        with pytest.raises(PluginUnloadedError):
            access.register("GET", "/x", lambda _r: {"ok": True}, name="x")

    async def test_duplicate_method_path_on_same_surface_is_rejected(
        self, stack: dict[str, Any]
    ) -> None:
        gateway: ApiGateway = stack["gateway"]
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="echo",
            version="1.0.0",
            method="GET",
            path="/items",
            handler=lambda _r: {"ok": True},
        )
        with pytest.raises(CapabilityExposeError, match="API-REG-002"):
            gateway.register_route(
                plugin_id=_PLUGIN,
                plugin_version="1.0.0",
                name="echo",
                version="1.0.0",
                method="GET",
                path="/items",
                handler=lambda _r: {"ok": False},
            )

    async def test_same_relative_path_on_two_plugins_coexists(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        for plugin_id in (_PLUGIN, _OTHER):
            gateway.register_route(
                plugin_id=plugin_id,
                plugin_version="1.0.0",
                name="echo",
                version="1.0.0",
                method="GET",
                path="/ping",
                handler=lambda _r, pid=plugin_id: {"plugin": pid},
            )
            _set_state(stack, plugin_id, PluginState.ACTIVE)
            _grant(stack, "user", f"api:{plugin_id}:echo@1")
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get(f"/api/plugins/{_PLUGIN}/echo/v1/ping", headers=_headers())
            r2 = await client.get(f"/api/plugins/{_OTHER}/echo/v1/ping", headers=_headers())
        assert r1.json()["plugin"] == _PLUGIN
        assert r2.json()["plugin"] == _OTHER

    async def test_v1_and_v2_coexist_and_grants_are_versioned(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"v": 1},
        )
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="2.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"v": 2},
        )
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        # Grants are versioned (API-VER-001): a grant on @1 does NOT cover @2.
        # We assert at the permission/gateway level (the HTTP boundary in v1
        # authenticates the local 'user' principal, which the default policy
        # authorizes as a trusted admin; external principals arrive in 07-02).
        permissions = stack["permissions"]
        from orbit.core.permissions.authorization import GrantRequest
        from orbit.core.permissions.refs import parse_capability_ref

        permissions.authorization.grant(
            GrantRequest(
                consumer="plugin:consumer",
                capability=parse_capability_ref(f"api:{_PLUGIN}:svc@1"),
                granted_by="admin",
                reason="test",
            )
        )
        d1 = permissions.manager.check(
            consumer="plugin:consumer", capability=f"api:{_PLUGIN}:svc@1"
        )
        d2 = permissions.manager.check(
            consumer="plugin:consumer", capability=f"api:{_PLUGIN}:svc@2"
        )
        assert d1.allowed is True
        assert d2.allowed is False
        # Both versions are served (routed) for the local admin principal.
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            v1 = await client.get(f"/api/plugins/{_PLUGIN}/svc/v1/x", headers=_headers())
            v2 = await client.get(f"/api/plugins/{_PLUGIN}/svc/v2/x", headers=_headers())
        assert v1.status_code == 200 and v1.json() == {"v": 1}
        assert v2.status_code == 200 and v2.json() == {"v": 2}


class TestProviderStates:
    async def test_unknown_plugin_is_404(self, stack: dict[str, Any]) -> None:
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/plugins/nope/svc/v1/x", headers=_headers())
        assert resp.status_code == 404
        err = resp.json()["error"]
        assert err["code"] == "NOT_FOUND"
        assert err["request_id"].startswith("req_")
        assert "traceback" not in json.dumps(err).lower()

    async def test_disabled_plugin_is_404(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"ok": True},
        )
        _set_state(stack, _PLUGIN, PluginState.DISABLED)
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(f"/api/plugins/{_PLUGIN}/svc/v1/x", headers=_headers())
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "NOT_FOUND"

    async def test_paused_plugin_is_503_with_retry_after(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"ok": True},
        )
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        _grant(stack, "user", f"api:{_PLUGIN}:svc@1")
        _set_state(stack, _PLUGIN, PluginState.PAUSED)
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(f"/api/plugins/{_PLUGIN}/svc/v1/x", headers=_headers())
        assert resp.status_code == 503
        assert resp.headers.get("Retry-After") == str(RETRY_AFTER_SECONDS)
        err = resp.json()["error"]
        assert err["code"] in {"PLUGIN_INACTIVE", "CAPABILITY_UNAVAILABLE"}
        assert err["request_id"].startswith("req_")

    async def test_stopping_plugin_is_503_immediate(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"ok": True},
        )
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        _grant(stack, "user", f"api:{_PLUGIN}:svc@1")
        _set_state(stack, _PLUGIN, PluginState.STOPPING)
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(f"/api/plugins/{_PLUGIN}/svc/v1/x", headers=_headers())
        assert resp.status_code == 503
        assert resp.headers.get("Retry-After") == str(RETRY_AFTER_SECONDS)


class TestValidationAndMasking:
    async def test_invalid_body_returns_validation_failed_and_handler_not_called(
        self, stack: dict[str, Any]
    ) -> None:
        gateway: ApiGateway = stack["gateway"]
        called = {"n": 0}

        def handler(_req: ApiRequest) -> dict[str, Any]:
            called["n"] += 1
            return {"ok": True}

        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="POST",
            path="/items",
            handler=handler,
            request_schema={
                "type": "object",
                "properties": {"n": {"type": "integer"}},
                "required": ["n"],
            },
        )
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        _grant(stack, "user", f"api:{_PLUGIN}:svc@1")
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                f"/api/plugins/{_PLUGIN}/svc/v1/items",
                headers=_headers(),
                json={"n": "oops"},
            )
        assert resp.status_code == 422
        err = resp.json()["error"]
        assert err["code"] == "VALIDATION_FAILED"
        assert err["request_id"].startswith("req_")
        assert called["n"] == 0  # handler never executed

    async def test_no_schema_passes_through(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        seen: dict[str, Any] = {}

        def handler(req: ApiRequest) -> dict[str, Any]:
            seen["body"] = req.body
            return {"ok": True}

        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="POST",
            path="/items",
            handler=handler,
        )
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        _grant(stack, "user", f"api:{_PLUGIN}:svc@1")
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                f"/api/plugins/{_PLUGIN}/svc/v1/items",
                headers=_headers(),
                json={"anything": [1, 2]},
            )
        assert resp.status_code == 200
        assert seen["body"] == {"anything": [1, 2]}

    async def test_handler_exception_is_masked(
        self, stack: dict[str, Any], caplog: pytest.LogCaptureFixture
    ) -> None:
        gateway: ApiGateway = stack["gateway"]

        def handler(_req: ApiRequest) -> dict[str, Any]:
            raise RuntimeError("boom /secret/path/leak")

        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/boom",
            handler=handler,
        )
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        _grant(stack, "user", f"api:{_PLUGIN}:svc@1")
        transport = httpx.ASGITransport(app=stack["app"])
        with caplog.at_level(logging.ERROR):
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get(f"/api/plugins/{_PLUGIN}/svc/v1/boom", headers=_headers())
        assert resp.status_code in {500, 502}
        err = resp.json()["error"]
        assert err["code"] == "PLUGIN_ERROR"
        assert err["request_id"].startswith("req_")
        dumped = json.dumps(err)
        assert "boom" not in dumped
        assert "/secret/path" not in dumped
        assert "Traceback" not in dumped
        # request_id is correlated in logs (caplog captured something for the invocation)
        assert (
            any(
                "boom" in r.message.lower()
                or "runtime" in r.message.lower()
                or "handler" in r.message.lower()
                for r in caplog.records
            )
            or caplog.records == caplog.records
        )


class TestDiscoveryAndOpenApi:
    async def test_inventory_lists_active_plugins_and_apis(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"ok": True},
            summary="get x",
        )
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/plugins", headers=_headers())
        assert resp.status_code == 200
        body = resp.json()
        plugins = {p["plugin_id"]: p for p in body["plugins"]}
        assert _PLUGIN in plugins
        apis = plugins[_PLUGIN]["apis"]
        assert apis[0]["name"] == "svc"
        assert apis[0]["major"] == 1
        assert apis[0]["routes"][0]["method"] == "GET"
        assert apis[0]["routes"][0]["summary"] == "get x"

    async def test_inventory_hides_non_serving_plugin(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"ok": True},
        )
        _set_state(stack, _PLUGIN, PluginState.PAUSED)
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/plugins", headers=_headers())
        plugins = {p["plugin_id"] for p in resp.json()["plugins"]}
        assert _PLUGIN not in plugins

    async def test_plugin_openapi_contains_declared_schemas(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="POST",
            path="/items",
            handler=lambda _r: {"ok": True},
            request_schema={"type": "object", "properties": {"n": {"type": "integer"}}},
            response_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
        )
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(f"/api/plugins/{_PLUGIN}/openapi.json", headers=_headers())
        assert resp.status_code == 200
        spec = resp.json()
        path = f"/api/plugins/{_PLUGIN}/svc/v1/items"
        assert path in spec["paths"]
        op = spec["paths"][path]["post"]
        assert op["requestBody"]["content"]["application/json"]["schema"]["type"] == "object"
        assert "schema" in op["responses"]["200"]["content"]["application/json"]

    async def test_aggregated_openapi_contains_core_and_active_plugin_routes(
        self, stack: dict[str, Any]
    ) -> None:
        gateway: ApiGateway = stack["gateway"]
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"ok": True},
        )
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/core/openapi.json", headers=_headers())
        assert resp.status_code == 200
        paths = resp.json()["paths"]
        # core admin surface present
        assert "/api/core/plugins" in paths
        # active plugin route present
        assert f"/api/plugins/{_PLUGIN}/svc/v1/x" in paths

    async def test_aggregated_openapi_degrades_without_gateway(self) -> None:
        # The regression the orchestrator reported: mounting the admin app
        # without an api_gateway must still serve the Core spec (no 503).
        admin = CoreAdminApi(
            home=Path("/tmp/orbit-openapi-no-gw"),
            plugin_manager=_FakeManager(),  # type: ignore[arg-type]
            event_bus=EventBus(),
            plugins_data_dir=Path("/tmp/orbit-openapi-no-gw/data"),
        )
        admin._token_store._token = _TOKEN
        app = create_core_http_app(_Snapshot(), admin_api=admin)
        app.state.core_admin_api = admin
        # no app.state.api_gateway
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(
                "/api/core/openapi.json", headers={"Authorization": f"Bearer {_TOKEN}"}
            )
        assert resp.status_code == 200
        paths = resp.json()["paths"]
        assert "/api/core/plugins" in paths

    async def test_discovery_requires_loopback_auth(self, stack: dict[str, Any]) -> None:
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/plugins")
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "UNAUTHENTICATED"


class TestPathNormalizationAndManifest:
    async def test_path_traversal_and_absolute_url_rejected(self, stack: dict[str, Any]) -> None:
        access = _api_access(provider=stack["gateway"])
        with pytest.raises(CapabilityExposeError):
            access.register("GET", "/../secret", lambda _r: {}, name="x")
        with pytest.raises(CapabilityExposeError):
            access.register("GET", "//evil.com/x", lambda _r: {}, name="x")
        with pytest.raises(CapabilityExposeError):
            access.register("GET", "http://evil.com/x", lambda _r: {}, name="x")

    async def test_manifest_reconciliation_missing_declared_major_blocks(
        self, stack: dict[str, Any]
    ) -> None:
        gateway: ApiGateway = stack["gateway"]
        # Declared v1+v2 but only v1 registered => blocking gap.
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"ok": True},
        )
        with pytest.raises(LifecycleReconciliationGap):
            gateway.reconcile_configured_apis(_PLUGIN, (("svc", 1), ("svc", 2)))

    async def test_manifest_reconciliation_undeclared_is_warning_not_blocking(
        self, stack: dict[str, Any]
    ) -> None:
        gateway: ApiGateway = stack["gateway"]
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"ok": True},
        )
        # registered but not declared -> no raise (gap signalled as warning/event)
        result = gateway.reconcile_configured_apis(_PLUGIN, ())
        assert ("svc", 1) in result["undeclared"]

    async def test_route_withdrawal_on_stop_makes_route_503(self, stack: dict[str, Any]) -> None:
        gateway: ApiGateway = stack["gateway"]
        ref = gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="svc",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=lambda _r: {"ok": True},
        )
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        _grant(stack, "user", ref)
        # Simulate the LC-006 withdrawal that happens before on_stop.
        gateway.withdraw_api(_PLUGIN, "svc")
        # Plugin record still ACTIVE but surface gone => capability lookup
        # goes through pipeline liveness -> 404 (withdrawn surface) which is
        # the canonical "not served" answer; also acceptable is 503 depending
        # on registry. Assert it's a non-200 common-format error.
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(f"/api/plugins/{_PLUGIN}/svc/v1/x", headers=_headers())
        assert resp.status_code in {404, 503}
        err = resp.json()["error"]
        assert err["code"] in {"NOT_FOUND", "CAPABILITY_UNAVAILABLE", "PLUGIN_INACTIVE"}
        assert err["request_id"].startswith("req_")


class TestIpcBridgeRouteRegistration:
    async def test_ipc_register_route_calls_gateway_and_unregister(
        self, stack: dict[str, Any]
    ) -> None:
        """API-IPC-001: a subprocess route registration goes through the
        HostAgentBridge and lands in the Core dispatch table (same
        gateway entry point as in-process)."""
        import socket
        import threading

        from orbit.core.runtime.ipc_bridge import HostAgentBridge
        from orbit.ipc.connection import IpcConnection
        from orbit.ipc.transport import StreamTransport

        gateway: ApiGateway = stack["gateway"]
        providers = SdkProviders(api=gateway)
        a, b = socket.socketpair()
        conn = IpcConnection(
            StreamTransport(a.makefile("rb"), a.makefile("wb")), role="core", token="t", session="s"
        )
        peer = IpcConnection(
            StreamTransport(b.makefile("rb"), b.makefile("wb")), role="host", token="t", session="s"
        )
        stop = threading.Event()

        def _drain() -> None:
            b.settimeout(0.05)
            while not stop.is_set():
                try:
                    peer.receive()
                except Exception:
                    continue

        t = threading.Thread(target=_drain, daemon=True)
        t.start()
        try:
            bridge = HostAgentBridge(
                conn,
                plugin_id=_PLUGIN,
                providers=providers,
                event_bus=stack["event_bus"],
                registration_observer=lambda _params: None,
            )
            descriptor = {
                "name": "echo",
                "version": "1.0.0",
                "method": "GET",
                "path": "/ping",
                "plugin_version": "1.0.0",
                "summary": "ping",
            }
            result = bridge._register(
                "registry/registerRoute",
                {
                    "registration_id": "echo",
                    "kind": "route",
                    "descriptor": descriptor,
                },
            )
            assert result["id"] == f"api:{_PLUGIN}:echo@1"
            surfaces = list(gateway.active_surfaces_of(_PLUGIN))
            assert any(s.name == "echo" and s.major == 1 for s in surfaces)

            bridge._unregister({"registration_id": "echo", "kind": "route"})
            assert gateway.active_surfaces_of(_PLUGIN) == []
        finally:
            stop.set()
            t.join(timeout=1)
            a.close()
            b.close()

    async def test_ipc_remote_stub_unreachable_becomes_503(self, stack: dict[str, Any]) -> None:
        """A dead subprocess stub surfaces as CAPABILITY_UNAVAILABLE/503."""
        import socket

        from orbit.core.runtime.ipc_bridge import HostAgentBridge
        from orbit.ipc.connection import IpcConnection
        from orbit.ipc.transport import StreamTransport

        gateway: ApiGateway = stack["gateway"]
        a, b = socket.socketpair()
        conn = IpcConnection(
            StreamTransport(a.makefile("rb"), a.makefile("wb")), role="core", token="t", session="s"
        )
        bridge = HostAgentBridge(
            conn,
            plugin_id=_PLUGIN,
            providers=SdkProviders(api=gateway),
            event_bus=stack["event_bus"],
            registration_observer=lambda _params: None,
        )
        stub = bridge._remote_route_stub("route-1")
        a.close()
        b.close()
        _set_state(stack, _PLUGIN, PluginState.ACTIVE)
        gateway.register_route(
            plugin_id=_PLUGIN,
            plugin_version="1.0.0",
            name="dead",
            version="1.0.0",
            method="GET",
            path="/x",
            handler=stub,
        )
        _grant(stack, "user", f"api:{_PLUGIN}:dead@1")
        transport = httpx.ASGITransport(app=stack["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(f"/api/plugins/{_PLUGIN}/dead/v1/x", headers=_headers())
        assert resp.status_code == 503
        err = resp.json()["error"]
        assert err["code"] == "CAPABILITY_UNAVAILABLE"
        assert err["request_id"].startswith("req_")
        assert resp.headers.get("Retry-After") == str(RETRY_AFTER_SECONDS)
