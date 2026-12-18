"""Unit tests of the admin API access-request endpoints (prompt 05-03
task 3, arch. 11 §4, arch. 12 §6, CUI-803/CUI-804).

Fast paths on a real FastAPI app (:func:`create_core_http_app`) with a real
:class:`~orbit.core.api.service.CoreAdminApi` wired on the **real**
permission truth layer (StorageManager + AuditLog + CapabilityRegistry +
AuthorizationRegistry + AccessRequestRegistry over a temporary home):
listing, grant, reject, the 404 of an unknown request and the 409 of a
double decision (CUI-804: the decision is final, a refusal never removes
the request).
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
    requests = AccessRequestRegistry(storage, audit, capabilities, authorization)
    for service in (audit, capabilities, authorization, requests):
        await service.start()
    api = CoreAdminApi(
        home=tmp_path,
        plugin_manager=Any,  # type: ignore[arg-type]
        event_bus=bus,
        plugins_data_dir=tmp_path / "data" / "plugins",
        authorization_registry=authorization,
        access_request_registry=requests,
        started_at=datetime.now(UTC) - timedelta(seconds=12),
    )
    api._token_store._token = _TOKEN
    # A minimal stand-in for the PluginManager attribute the admin API
    # touches on unrelated endpoints (never reached here).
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


async def _create_pending(admin: CoreAdminApi, *, capability: str = _REF) -> str:
    """Seed one pending request through the real registry."""
    registry = admin._deps.access_request_registry
    assert registry is not None
    registry._capability_registry.register(
        provider_id="github-connector",
        definition=CapabilityDefinition(
            kind="generic", name="pr-feed", version="2.0.0", description="PR feed"
        ),
    )
    request = registry.create(_CONSUMER, capability, "Track pull requests")
    return request.request_id


class TestListAccessRequests:
    async def test_list_returns_pending_requests(self, app: FastAPI, admin: CoreAdminApi) -> None:
        request_id = await _create_pending(admin)
        async with await _client(app) as client:
            response = await client.get("/api/core/permissions/requests", headers=_headers())

        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        item = body["items"][0]
        assert item["request_id"] == request_id
        assert item["consumer"] == _CONSUMER
        assert item["capability"] == _REF
        assert item["state"] == "pending"
        assert item["decided_at"] is None

    async def test_list_filters_by_state(self, app: FastAPI, admin: CoreAdminApi) -> None:
        await _create_pending(admin)
        async with await _client(app) as client:
            granted = await client.get(
                "/api/core/permissions/requests",
                params={"state": "granted"},
                headers=_headers(),
            )
            pending = await client.get(
                "/api/core/permissions/requests",
                params={"state": "pending"},
                headers=_headers(),
            )

        assert granted.json()["total"] == 0
        assert pending.json()["total"] == 1

    async def test_unwired_registry_answers_capability_unavailable(
        self, tmp_path: Path, storage: StorageManager
    ) -> None:
        bus = EventBus()
        await bus.start()
        api = CoreAdminApi(
            home=tmp_path,
            plugin_manager=Any,  # type: ignore[arg-type]
            event_bus=bus,
            plugins_data_dir=tmp_path / "data" / "plugins",
        )
        api._token_store._token = _TOKEN
        application = create_core_http_app(_Snapshot(), admin_api=api)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=application), base_url="http://test"
            ) as client:
                response = await client.get("/api/core/permissions/requests", headers=_headers())
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "CAPABILITY_UNAVAILABLE"
        finally:
            await bus.stop()

    async def test_missing_token_is_401(self, app: FastAPI) -> None:
        async with await _client(app) as client:
            response = await client.get("/api/core/permissions/requests")
        assert response.status_code == 401


class TestGrantDecision:
    async def test_grant_creates_an_active_grant_and_audits(
        self, app: FastAPI, admin: CoreAdminApi
    ) -> None:
        request_id = await _create_pending(admin)
        async with await _client(app) as client:
            response = await client.post(
                f"/api/core/permissions/requests/{request_id}/grant", headers=_headers()
            )

        assert response.status_code == 200
        body = response.json()
        assert body["request"]["state"] == "granted"
        assert body["request"]["decided_by"] == "user"  # LOCAL_PRINCIPAL
        assert body["request"]["grant_id"] == body["grant_id"]
        assert body["grant_id"].startswith("grant-") or body["grant_id"]

        registry = admin._deps.access_request_registry
        assert registry is not None
        authorization = admin._deps.authorization_registry
        assert authorization is not None
        grants = authorization.list(consumer=_CONSUMER)
        assert any(grant.grant_id == body["grant_id"] for grant in grants)
        audit = registry._audit_log
        actions = [entry.action for entry in audit.query()]
        assert AuditAction.ACCESS_REQUEST_GRANTED.value in actions

    async def test_unknown_request_is_404(self, app: FastAPI) -> None:
        async with await _client(app) as client:
            response = await client.post(
                "/api/core/permissions/requests/req-does-not-exist/grant",
                headers=_headers(),
            )
        assert response.status_code == 404

    async def test_double_decision_is_409(self, app: FastAPI, admin: CoreAdminApi) -> None:
        request_id = await _create_pending(admin)
        async with await _client(app) as client:
            first = await client.post(
                f"/api/core/permissions/requests/{request_id}/grant", headers=_headers()
            )
            second = await client.post(
                f"/api/core/permissions/requests/{request_id}/grant", headers=_headers()
            )

        assert first.status_code == 200
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "VALIDATION_FAILED"


class TestRejectDecision:
    async def test_reject_leaves_the_request_consultable(
        self, app: FastAPI, admin: CoreAdminApi
    ) -> None:
        request_id = await _create_pending(admin)
        async with await _client(app) as client:
            response = await client.post(
                f"/api/core/permissions/requests/{request_id}/reject", headers=_headers()
            )
            listing = await client.get(
                "/api/core/permissions/requests?state=rejected", headers=_headers()
            )

        assert response.status_code == 200
        body = response.json()
        assert body["request"]["state"] == "rejected"
        assert body["request"]["decided_by"] == "user"
        assert body["grant_id"] is None
        # CUI-804: a refusal is a state, never a disappearance.
        assert listing.json()["total"] == 1
        assert listing.json()["items"][0]["request_id"] == request_id

        registry = admin._deps.access_request_registry
        assert registry is not None
        actions = [entry.action for entry in registry._audit_log.query()]
        assert AuditAction.ACCESS_REQUEST_REJECTED.value in actions

    async def test_unknown_request_is_404(self, app: FastAPI) -> None:
        async with await _client(app) as client:
            response = await client.post(
                "/api/core/permissions/requests/req-does-not-exist/reject",
                headers=_headers(),
            )
        assert response.status_code == 404
