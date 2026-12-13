"""Unit tests of the admin API permission endpoints consumed by the
permissions UI (prompt 05-04, arch. 12 §6 — the UI/CLI administration
surface; CUI-801..806 semantics).

Fast paths on a real FastAPI app (:func:`create_core_http_app`) with a real
:class:`~orbit.core.api.service.CoreAdminApi` wired on the **real** permission
truth layer (StorageManager + AuditLog + CapabilityRegistry +
AuthorizationRegistry + PermissionManager + AccessRequestRegistry over a
temporary home):

- ``GET /permissions/grants`` — the full list including ``suspended`` and
  ``revoked`` grants (CUI-801: never removed), with the state/consumer/
  provider/capability filters;
- ``POST /permissions/grants`` — the spontaneous grant of the modal (CUI-803):
  created ``active``, audited (``grant.created``), duplicate answered 409,
  malformed capability reference refused (never stored);
- ``POST /permissions/grants/{id}/revoke`` — PERM-005 (immediate): the very
  next consultation of the PermissionManager denies the invocation; unknown
  id 404, double revocation 409;
- ``GET /permissions/capabilities`` — the active inventory feeding the modal
  select (discovery layer, CAP-001);
- ``GET /permissions/audit`` — the read-only audit projection filtered on the
  authorization domain (CUI-805, PERM-007); no mutation route exists;
- ``GET /permissions/check`` — the no-cache consultation path used by the
  navigation permission evaluation (CUI-317/CUI-318, UI-EVOL-03): the UI
  masks, the Core decides (CUI-1701).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.http.app import create_core_http_app
from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.permissions.capabilities import CapabilityDefinition, CapabilityRegistry
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.requests import AccessRequestRegistry
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.asyncio

_TOKEN = "test-loopback-token"
_REF = "generic:github-connector:pr-feed@2"
_CONSUMER = "plugin:ci-monitor"


class _Snapshot:
    def current_state(self) -> str:
        return "running"

    def component_states(self) -> dict[str, str]:
        return {}


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


@pytest.fixture
async def admin(tmp_path: Path, storage: StorageManager) -> CoreAdminApi:
    bus = EventBus()
    await bus.start()
    audit = AuditLog(storage)
    capabilities = CapabilityRegistry(storage)
    authorization = AuthorizationRegistry(storage, audit)
    manager = PermissionManager(
        capability_registry=capabilities,
        authorization_registry=authorization,
        audit_log=audit,
    )
    requests = AccessRequestRegistry(storage, audit, capabilities, authorization)
    for service in (audit, capabilities, authorization, manager, requests):
        await service.start()
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=Any,  # type: ignore[arg-type]
        event_bus=bus,
        plugins_data_dir=tmp_path / "data" / "plugins",
        authorization_registry=authorization,
        access_request_registry=requests,
        capability_registry=capabilities,
        audit_log=audit,
        permission_manager=manager,
        started_at=datetime.now(UTC) - timedelta(seconds=12),
    )
    api._token_store._token = _TOKEN
    api._deps.plugin_manager = Any  # type: ignore[assignment]
    yield api  # type: ignore[misc]
    await bus.stop()


@pytest.fixture
def app(admin: CoreAdminApi) -> FastAPI:
    application = create_core_http_app(_Snapshot(), admin_api=admin)
    application.state.core_admin_api = admin
    return application


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_TOKEN}"}


async def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _seed_capability(admin: CoreAdminApi, ref: str = _REF, kind: str = "generic") -> None:
    """Register one active capability through the real registry (05-01)."""
    registry = admin._deps.capability_registry
    assert registry is not None
    _, provider, name_version = ref.split(":", 2)
    name, major = name_version.split("@")
    registry.register(
        provider_id=provider,
        definition=CapabilityDefinition(
            kind=kind,
            name=name,
            version=f"{major}.0.0",
            description="Read the pull-request feed.",
        ),
    )


async def _seed_grant(admin: CoreAdminApi, *, state: str = "active") -> str:
    """Seed one grant through the real registry; returns the grant id."""
    registry = admin._deps.authorization_registry
    assert registry is not None
    from orbit.core.permissions.authorization import GrantRequest
    from orbit.core.permissions.refs import parse_capability_ref

    grant = registry.grant(
        GrantRequest(
            consumer=_CONSUMER,
            capability=parse_capability_ref(_REF),
            granted_by="user",
            reason="CI monitoring",
        )
    )
    if state == "revoked":
        registry.revoke(grant.grant_id)
    return grant.grant_id


async def test_list_grants_is_empty_before_any_grant(app: FastAPI) -> None:
    async with await _client(app) as client:
        response = await client.get("/api/core/permissions/grants", headers=_headers())
    assert response.status_code == 200
    body = response.json()
    assert body == {"items": [], "total": 0}


async def test_list_grants_returns_every_state_never_removes(app: FastAPI) -> None:
    await _seed_grant(admin=app.state.core_admin_api, state="active")
    registry = app.state.core_admin_api._deps.authorization_registry
    assert registry is not None
    from orbit.core.permissions.authorization import GrantRequest
    from orbit.core.permissions.refs import parse_capability_ref

    other = registry.grant(
        GrantRequest(
            consumer="plugin:reporting",
            capability=parse_capability_ref("api:github-connector:pulls@1"),
            granted_by="user",
        )
    )
    registry.revoke(other.grant_id)

    async with await _client(app) as client:
        response = await client.get("/api/core/permissions/grants", headers=_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    states = sorted(item["state"] for item in body["items"])
    assert states == ["active", "revoked"]
    first = body["items"][0]
    for field in (
        "grant_id",
        "consumer",
        "provider",
        "capability",
        "scope",
        "state",
        "granted_by",
        "granted_at",
        "reason",
    ):
        assert field in first


async def test_list_grants_filters(app: FastAPI) -> None:
    await _seed_grant(admin=app.state.core_admin_api)
    async with await _client(app) as client:
        by_state = await client.get(
            "/api/core/permissions/grants",
            params={"state": "revoked"},
            headers=_headers(),
        )
        by_consumer = await client.get(
            "/api/core/permissions/grants",
            params={"consumer": _CONSUMER},
            headers=_headers(),
        )
        by_capability = await client.get(
            "/api/core/permissions/grants",
            params={"capability": _REF},
            headers=_headers(),
        )
        bad_state = await client.get(
            "/api/core/permissions/grants",
            params={"state": "nonsense"},
            headers=_headers(),
        )
    assert by_state.json() == {"items": [], "total": 0}
    assert by_consumer.json()["total"] == 1
    assert by_capability.json()["total"] == 1
    assert bad_state.status_code == 422  # validated enum, never a silent pass


async def test_create_grant_creates_active_and_audits(app: FastAPI) -> None:
    await _seed_capability(app.state.core_admin_api)
    async with await _client(app) as client:
        response = await client.post(
            "/api/core/permissions/grants",
            json={
                "consumer": _CONSUMER,
                "capability": _REF,
                "reason": "Requested by the CI plugin",
                "scope": {"rate_limit": "100/min"},
            },
            headers=_headers(),
        )
    assert response.status_code == 200
    body = response.json()
    assert body["grant"]["state"] == "active"
    assert body["grant"]["consumer"] == _CONSUMER
    assert body["grant"]["capability"] == _REF
    assert body["grant"]["granted_by"] == "user"
    audit = app.state.core_admin_api._deps.audit_log
    assert audit is not None
    actions = [entry.action for entry in audit.query()]
    assert AuditAction.GRANT_CREATED.value in actions


async def test_create_grant_duplicate_answers_409(app: FastAPI) -> None:
    await _seed_grant(admin=app.state.core_admin_api)
    async with await _client(app) as client:
        response = await client.post(
            "/api/core/permissions/grants",
            json={"consumer": _CONSUMER, "capability": _REF},
            headers=_headers(),
        )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_create_grant_malformed_reference_is_refused(app: FastAPI) -> None:
    async with await _client(app) as client:
        response = await client.post(
            "/api/core/permissions/grants",
            json={"consumer": _CONSUMER, "capability": "plugin.github-connector.view"},
            headers=_headers(),
        )
    assert response.status_code == 422
    audit = app.state.core_admin_api._deps.audit_log
    assert audit is not None
    assert audit.query() == []  # nothing was written


async def test_revoke_grant_immediate_effect_on_next_check(app: FastAPI) -> None:
    await _seed_grant(admin=app.state.core_admin_api)
    grant_id = app.state.core_admin_api.list_grants(state="active").items[0].grant_id
    check = "/api/core/permissions/check"
    async with await _client(app) as client:
        before = await client.get(
            check, params={"consumer": _CONSUMER, "capability": _REF}, headers=_headers()
        )
        response = await client.post(
            f"/api/core/permissions/grants/{grant_id}/revoke", headers=_headers()
        )
        after = await client.get(
            check, params={"consumer": _CONSUMER, "capability": _REF}, headers=_headers()
        )
    assert response.status_code == 200
    assert response.json()["grant"]["state"] == "revoked"
    assert before.json()["allowed"] is True
    # PERM-005: the immediate effect is proven against the real no-cache
    # evaluation — the very next consultation denies the invocation.
    assert after.json()["allowed"] is False
    audit = app.state.core_admin_api._deps.audit_log
    assert audit is not None
    assert AuditAction.GRANT_REVOKED.value in [entry.action for entry in audit.query()]


async def test_revoke_unknown_grant_answers_404(app: FastAPI) -> None:
    async with await _client(app) as client:
        response = await client.post(
            "/api/core/permissions/grants/gr_unknown/revoke", headers=_headers()
        )
    assert response.status_code == 404


async def test_double_revocation_answers_409(app: FastAPI) -> None:
    await _seed_grant(admin=app.state.core_admin_api, state="revoked")
    grant_id = app.state.core_admin_api.list_grants(state="revoked").items[0].grant_id
    async with await _client(app) as client:
        response = await client.post(
            f"/api/core/permissions/grants/{grant_id}/revoke", headers=_headers()
        )
    assert response.status_code == 409


async def test_list_admin_capabilities_returns_active_inventory(app: FastAPI) -> None:
    await _seed_capability(app.state.core_admin_api)
    async with await _client(app) as client:
        response = await client.get("/api/core/permissions/capabilities", headers=_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["ref"] == _REF
    assert item["kind"] == "generic"
    assert item["provider_id"] == "github-connector"
    assert item["name"] == "pr-feed"
    assert item["major"] == 2
    assert "description" in item


async def test_audit_projection_is_domain_filtered_and_read_only(app: FastAPI) -> None:
    await _seed_grant(admin=app.state.core_admin_api)
    async with await _client(app) as client:
        response = await client.get("/api/core/permissions/audit", headers=_headers())
        plugin_state = await client.get(
            "/api/core/permissions/audit",
            params={"action": "plugin.installed"},
            headers=_headers(),
        )
        unknown = await client.get(
            "/api/core/permissions/audit",
            params={"action": "grant.wiped"},
            headers=_headers(),
        )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 1
    entry = body["items"][-1]
    for field in ("entry_id", "ts", "principal", "object", "action", "result"):
        assert field in entry
    # Out-of-domain actions are refused, never silently returned (CUI-805:
    # the tab shows the authorization domain only).
    assert plugin_state.status_code == 422
    assert unknown.status_code == 422
    # Read-only: no mutation route exists on the audit namespace (PERM-007).
    from orbit.core.api.routes import admin_router

    audit_routes = {
        (route.path, tuple(sorted(getattr(route, "methods", []) or ())))
        for route in admin_router.routes
        if getattr(route, "path", "").startswith("/api/core/permissions/audit")
    }
    assert audit_routes == {("/api/core/permissions/audit", ("GET",))}


async def test_check_endpoint_evaluates_without_cache(app: FastAPI) -> None:
    await _seed_capability(app.state.core_admin_api)
    check = "/api/core/permissions/check"
    async with await _client(app) as client:
        denied = await client.get(
            check, params={"consumer": _CONSUMER, "capability": _REF}, headers=_headers()
        )
        await client.post(
            "/api/core/permissions/grants",
            json={"consumer": _CONSUMER, "capability": _REF},
            headers=_headers(),
        )
        allowed = await client.get(
            check, params={"consumer": _CONSUMER, "capability": _REF}, headers=_headers()
        )
        malformed = await client.get(
            check,
            params={"consumer": _CONSUMER, "capability": "not-a-ref"},
            headers=_headers(),
        )
    assert denied.json()["allowed"] is False
    assert allowed.json()["allowed"] is True
    assert malformed.json()["allowed"] is False
    assert malformed.json()["cause"] == "invalid_reference"


async def test_permission_endpoints_require_the_token(app: FastAPI) -> None:
    async with await _client(app) as client:
        response = await client.get("/api/core/permissions/grants")
    assert response.status_code == 401
