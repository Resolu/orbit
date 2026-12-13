"""External authentication/authorization of the API gateway (prompt 07-02).

Covers the OQ-05/DEC-V23 mechanism: local loopback token (loopback only) and
revocable named API keys, the ``http-client:<name>`` principals, refusal by
default (API-AUTH-001), immediate revocation, per-principal quotas, the
per-request audit trail and the non-leakage of secrets.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.api.keys import ApiKeyStore
from orbit.core.api.service import CoreAdminApi
from orbit.core.api_gateway.gateway import ApiGateway
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.permissions.audit import AuditAction
from orbit.core.permissions.authorization import GrantRequest
from orbit.core.permissions.quotas import QuotaEnforcer, QuotaOptions
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.plugins.registry.registry import PluginRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.storage.manager import StorageManager
from orbit.sdk.api import ApiResponse

pytestmark = pytest.mark.asyncio

_TOKEN = "test-loopback-token"
_PLUGIN = "demo-plugin"
_REF = f"api:{_PLUGIN}:echo@1"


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


def _transport(app: Any, *, host: str = "127.0.0.1") -> httpx.ASGITransport:
    return httpx.ASGITransport(app=app, client=(host, 12345))


def _client(app: Any, *, host: str = "127.0.0.1") -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=_transport(app, host=host), base_url="http://test")


def _local_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_TOKEN}"}


def _key_headers(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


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
    plugin_registry.register_installed(
        plugin_id=_PLUGIN,
        name="Demo",
        version="1.0.0",
        execution_mode="in-process",
        folder_path="/plugins/demo",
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
    quota_enforcer = QuotaEnforcer(QuotaOptions(rate_per_minute=100))
    gateway = ApiGateway(
        capability_registry=permissions.capabilities,
        permission_manager=permissions.manager,
        audit_log=permissions.audit,
        plugin_registry=plugin_registry,
        event_bus=event_bus,
        quota_enforcer=quota_enforcer,
    )
    gateway.set_capabilities_provider(capabilities_provider)
    gateway.set_host_loop(asyncio.get_running_loop())
    capabilities_provider.set_host_loop(asyncio.get_running_loop())
    key_store = ApiKeyStore(storage)
    admin = CoreAdminApi(
        home=storage.paths.home,
        plugin_manager=_FakeManager(),  # type: ignore[arg-type]
        event_bus=event_bus,
        plugins_data_dir=storage.paths.home / "data" / "plugins",
        audit_log=permissions.audit,
        permission_manager=permissions.manager,
        api_key_store=key_store,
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
            "admin": admin,
            "key_store": key_store,
            "quota": quota_enforcer,
            "app": app,
        }
    finally:
        await event_bus.stop()
        await plugin_registry.stop()
        await stop_permission_stack(permissions)


def _register_route(stack: dict[str, Any]) -> None:
    gateway: ApiGateway = stack["gateway"]
    gateway.register_route(
        plugin_id=_PLUGIN,
        plugin_version="1.0.0",
        name="echo",
        version="1.0.0",
        method="POST",
        path="/items",
        handler=lambda req: ApiResponse(status=201, body={"ok": True, "n": req.body["n"]}),
        request_schema={
            "type": "object",
            "properties": {"n": {"type": "integer"}},
            "required": ["n"],
        },
    )
    _set_state(stack, PluginState.ACTIVE)


def _set_state(stack: dict[str, Any], state: PluginState) -> None:
    registry: PluginRegistry = stack["plugin_registry"]
    now = "2026-12-12T00:00:00+00:00"
    with registry._write() as connection:
        connection.execute(
            "UPDATE plugin_registry SET state = ?, state_changed_at = ?, updated_at = ? "
            "WHERE plugin_id = ?",
            (state.value, now, now, _PLUGIN),
        )


def _grant(stack: dict[str, Any], consumer: str, capability: str = _REF) -> Any:
    return stack["permissions"].authorization.grant(
        GrantRequest(
            consumer=consumer,
            capability=parse_capability_ref(capability),
            granted_by="test-admin",
            reason="test",
        )
    )


def _new_key(stack: dict[str, Any], name: str) -> tuple[str, str]:
    key, secret = stack["key_store"].create(name)
    return key.principal, secret


async def _post_item(stack: dict[str, Any], headers: dict[str, str], *, host: str = "127.0.0.1"):
    async with _client(stack["app"], host=host) as client:
        return await client.post(
            f"/api/plugins/{_PLUGIN}/echo/v1/items", headers=headers, json={"n": 1}
        )


class TestAuthentication:
    async def test_local_token_from_loopback_is_accepted(self, stack: dict[str, Any]) -> None:
        _register_route(stack)
        _grant(stack, "user")
        response = await _post_item(stack, _local_headers())
        assert response.status_code == 201

    async def test_local_token_is_refused_from_non_loopback(self, stack: dict[str, Any]) -> None:
        _register_route(stack)
        _grant(stack, "user")
        response = await _post_item(stack, _local_headers(), host="10.1.2.3")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"

    async def test_api_key_is_accepted_from_non_loopback(self, stack: dict[str, Any]) -> None:
        _register_route(stack)
        principal, secret = _new_key(stack, "ci-bot")
        _grant(stack, principal)
        response = await _post_item(stack, _key_headers(secret), host="10.1.2.3")
        assert response.status_code == 201

    async def test_missing_credentials_is_401(self, stack: dict[str, Any]) -> None:
        _register_route(stack)
        response = await _post_item(stack, {})
        assert response.status_code == 401
        error = response.json()["error"]
        assert error["code"] == "UNAUTHENTICATED"
        assert error["request_id"].startswith("req_")

    async def test_unknown_key_is_401_and_audited(self, stack: dict[str, Any]) -> None:
        _register_route(stack)
        response = await _post_item(stack, _key_headers("orbit_unknown"))
        assert response.status_code == 401
        entries = stack["permissions"].audit.query(action=AuditAction.AUTHENTICATION_DENIED.value)
        assert entries, "the authentication refusal must be journalised"
        assert entries[-1].principal == "anonymous"
        assert entries[-1].details["decision"] == "deny"


class TestAuthorization:
    async def test_valid_key_with_grant_is_200(self, stack: dict[str, Any]) -> None:
        _register_route(stack)
        principal, secret = _new_key(stack, "ci-bot")
        _grant(stack, principal)
        response = await _post_item(stack, _key_headers(secret))
        assert response.status_code == 201
        assert response.json() == {"ok": True, "n": 1}

    async def test_valid_key_without_grant_is_403(self, stack: dict[str, Any]) -> None:
        _register_route(stack)
        _principal, secret = _new_key(stack, "ci-bot")
        response = await _post_item(stack, _key_headers(secret))
        assert response.status_code == 403
        error = response.json()["error"]
        assert error["code"] == "PERMISSION_DENIED"
        assert error["request_id"].startswith("req_")

    async def test_grant_revocation_is_immediate(self, stack: dict[str, Any]) -> None:
        _register_route(stack)
        principal, secret = _new_key(stack, "ci-bot")
        grant = _grant(stack, principal)
        assert (await _post_item(stack, _key_headers(secret))).status_code == 201
        stack["permissions"].authorization.revoke(grant.grant_id)
        response = await _post_item(stack, _key_headers(secret))
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "PERMISSION_DENIED"

    async def test_key_revocation_is_immediate(self, stack: dict[str, Any]) -> None:
        _register_route(stack)
        principal, secret = _new_key(stack, "ci-bot")
        _grant(stack, principal)
        assert (await _post_item(stack, _key_headers(secret))).status_code == 201
        key = stack["key_store"].list_keys()[0]
        stack["key_store"].revoke(key.key_id)
        response = await _post_item(stack, _key_headers(secret))
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"


class TestQuotas:
    async def test_rate_limit_is_per_principal(self, stack: dict[str, Any]) -> None:
        _register_route(stack)
        stack["quota"]._options = QuotaOptions(rate_per_minute=1)
        principal_a, secret_a = _new_key(stack, "bot-a")
        principal_b, secret_b = _new_key(stack, "bot-b")
        _grant(stack, principal_a)
        _grant(stack, principal_b)
        assert (await _post_item(stack, _key_headers(secret_a))).status_code == 201
        limited = await _post_item(stack, _key_headers(secret_a))
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "RATE_LIMITED"
        assert limited.headers.get("Retry-After")
        # The other principal is not penalised by the saturated one.
        assert (await _post_item(stack, _key_headers(secret_b))).status_code == 201
        quota_entries = stack["permissions"].audit.query(action=AuditAction.QUOTA_EXCEEDED.value)
        assert quota_entries
        assert quota_entries[-1].principal == principal_a


class TestAudit:
    async def test_each_request_is_audited_with_decision_and_latency(
        self, stack: dict[str, Any]
    ) -> None:
        _register_route(stack)
        principal, secret = _new_key(stack, "ci-bot")
        assert (await _post_item(stack, _key_headers(secret))).status_code == 403
        _grant(stack, principal)
        assert (await _post_item(stack, _key_headers(secret))).status_code == 201
        entries = stack["permissions"].audit.query(action=AuditAction.API_REQUEST.value)
        by_decision = {entry.result for entry in entries}
        assert {"allowed", "denied"} <= by_decision
        for entry in entries:
            assert entry.principal == principal
            assert entry.object.endswith(f"/api/plugins/{_PLUGIN}/echo/v1/items")
            assert isinstance(entry.details["latency_ms"], float)
            assert entry.request_id is not None

    async def test_key_creation_and_revocation_are_audited(self, stack: dict[str, Any]) -> None:
        async with _client(stack["app"]) as client:
            created = await client.post(
                "/api/core/api-keys", headers=_local_headers(), json={"name": "ci-bot"}
            )
            assert created.status_code == 200
            key_id = created.json()["key_id"]
            revoked = await client.post(
                f"/api/core/api-keys/{key_id}/revoke", headers=_local_headers()
            )
            assert revoked.status_code == 200
        audit = stack["permissions"].audit
        assert audit.query(action=AuditAction.API_KEY_CREATED.value)
        assert audit.query(action=AuditAction.API_KEY_REVOKED.value)

    async def test_unauthenticated_and_unauthorised_leave_two_distinct_entries(
        self, stack: dict[str, Any]
    ) -> None:
        """11-02 audit: ``UNAUTHENTICATED`` (no credential) and
        ``PERMISSION_DENIED`` (valid key, no grant) are two distinct audited
        facts, never collapsed into one."""
        _register_route(stack)
        audit = stack["permissions"].audit

        # 1. No credential: authentication refuses, principal anonymous.
        assert (await _post_item(stack, {})).status_code == 401
        authentication = audit.query(action=AuditAction.AUTHENTICATION_DENIED.value)
        assert authentication
        assert authentication[-1].principal == "anonymous"
        assert authentication[-1].details["cause"] == "unauthenticated"

        # 2. Valid key, no grant: authentication succeeds, authorization
        #    refuses, and the request is journalled with its decision.
        principal, secret = _new_key(stack, "ci-bot")
        assert (await _post_item(stack, _key_headers(secret))).status_code == 403
        access = audit.query(principal=principal, action=AuditAction.ACCESS_DENIED.value)
        requests = audit.query(principal=principal, action=AuditAction.API_REQUEST.value)
        assert access and access[-1].result == "denied"
        assert requests and requests[-1].result == "denied"
        assert requests[-1].details["status"] == 403
        # The two families of entry are distinct rows with distinct actions.
        assert {entry.action for entry in authentication} == {
            AuditAction.AUTHENTICATION_DENIED.value
        }
        assert access[-1].action != authentication[-1].action


class TestSeparation:
    async def test_external_key_cannot_use_the_admin_surface(self, stack: dict[str, Any]) -> None:
        _principal, secret = _new_key(stack, "ci-bot")
        async with _client(stack["app"]) as client:
            response = await client.get("/api/core/api-keys", headers=_key_headers(secret))
        assert response.status_code == 401

    async def test_key_creation_creates_no_grant(self, stack: dict[str, Any]) -> None:
        async with _client(stack["app"]) as client:
            created = await client.post(
                "/api/core/api-keys", headers=_local_headers(), json={"name": "ci-bot"}
            )
        principal = created.json()["principal"]
        assert principal == "http-client:ci-bot"
        assert stack["permissions"].authorization.list(consumer=principal) == []

    async def test_external_principal_cannot_use_a_plugin_reserved_capability(
        self, stack: dict[str, Any]
    ) -> None:
        # Without a grant the external principal is refused by default, even
        # though it is authenticated (API-AUTH-001).
        _register_route(stack)
        _principal, secret = _new_key(stack, "ci-bot")
        response = await _post_item(stack, _key_headers(secret))
        assert response.status_code == 403

    async def test_plugin_has_no_key_management_api(self) -> None:
        import orbit.sdk as sdk

        assert not hasattr(sdk, "ApiKeyStore")


class TestKeyLifecycle:
    async def test_invalid_name_is_422(self, stack: dict[str, Any]) -> None:
        async with _client(stack["app"]) as client:
            response = await client.post(
                "/api/core/api-keys", headers=_local_headers(), json={"name": "bad name!"}
            )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_FAILED"

    async def test_duplicate_active_name_is_409(self, stack: dict[str, Any]) -> None:
        async with _client(stack["app"]) as client:
            first = await client.post(
                "/api/core/api-keys", headers=_local_headers(), json={"name": "ci-bot"}
            )
            assert first.status_code == 200
            second = await client.post(
                "/api/core/api-keys", headers=_local_headers(), json={"name": "ci-bot"}
            )
        assert second.status_code == 409

    async def test_revoked_name_can_be_reused(self, stack: dict[str, Any]) -> None:
        async with _client(stack["app"]) as client:
            first = await client.post(
                "/api/core/api-keys", headers=_local_headers(), json={"name": "ci-bot"}
            )
            key_id = first.json()["key_id"]
            await client.post(f"/api/core/api-keys/{key_id}/revoke", headers=_local_headers())
            again = await client.post(
                "/api/core/api-keys", headers=_local_headers(), json={"name": "ci-bot"}
            )
        assert again.status_code == 200
        # Revocation is a state: the history row is never deleted.
        assert len(stack["key_store"].list_keys()) == 2


class TestSecrets:
    async def test_secret_is_revealed_once_and_never_listed(self, stack: dict[str, Any]) -> None:
        async with _client(stack["app"]) as client:
            created = await client.post(
                "/api/core/api-keys", headers=_local_headers(), json={"name": "ci-bot"}
            )
            secret = created.json()["secret"]
            assert secret.startswith("orbit_")
            listing = await client.get("/api/core/api-keys", headers=_local_headers())
        body = listing.text
        assert secret not in body
        assert "secret" not in json.loads(body)["items"][0]

    async def test_secret_is_not_stored_in_clear(self, stack: dict[str, Any]) -> None:
        _principal, secret = _new_key(stack, "ci-bot")
        connection = stack["key_store"]._storage.core_database.connection()
        rows = connection.execute("SELECT * FROM api_keys").fetchall()
        dumped = " ".join(str(value) for row in rows for value in row)
        assert secret not in dumped
