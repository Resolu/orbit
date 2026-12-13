"""Unit tests for the capabilities catalog admin endpoints (prompt 04-09)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from orbit.core.api.service import CoreAdminApi
from orbit.core.events.bus import EventBus
from orbit.core.permissions.audit import AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry, GrantRequest
from orbit.core.permissions.capabilities import CapabilityDefinition, CapabilityRegistry
from orbit.core.permissions.manager import PermissionManager
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.permissions.requests import AccessRequestRegistry
from orbit.core.plugins.registry.states import PluginState
from orbit.core.storage.manager import StorageManager


class _FakeManager:
    def list_plugins(self):
        return [
            type(
                "P",
                (),
                {
                    "plugin_id": "demo-provider",
                    "name": "Demo Provider",
                    "version": "1.0.0",
                    "state": PluginState.ACTIVE,
                    "cause": None,
                    "execution_mode": "in-process",
                    "installed_at": None,
                    "state_changed_at": None,
                },
            )()
        ]

    def get_state(self, plugin_id: str):
        if plugin_id == "demo-provider":
            return PluginState.ACTIVE
        return PluginState.ABSENT


async def _build(tmp_path: Path):
    storage = StorageManager(tmp_path)
    await storage.start()
    registry = CapabilityRegistry(storage)
    audit = AuditLog(storage)
    authz = AuthorizationRegistry(storage, audit_log=audit)
    requests = AccessRequestRegistry(
        storage,
        audit_log=audit,
        capability_registry=registry,
        authorization_registry=authz,
    )

    cap_api = parse_capability_ref("api:demo-provider:echo@1")
    registry.register(
        provider_id="demo-provider",
        definition=CapabilityDefinition(
            kind="api",
            name="echo",
            version="1.0.0",
            description="Echo API",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        ),
    )
    registry.register(
        provider_id="demo-provider",
        definition=CapabilityDefinition(
            kind="tool",
            name="search",
            version="1.0.0",
            description="Search tool",
        ),
    )

    authz.grant(GrantRequest(consumer="plugin:consumer.a", capability=cap_api, granted_by="user"))
    requests.create(consumer="plugin:consumer.b", capability=cap_api, reason="Need echo")

    bus = EventBus()
    await bus.start()
    admin = CoreAdminApi(
        home=tmp_path,
        plugin_manager=_FakeManager(),
        event_bus=bus,
        plugins_data_dir=tmp_path / "data" / "plugins",
        authorization_registry=authz,
        access_request_registry=requests,
        capability_registry=registry,
        audit_log=audit,
        permission_manager=PermissionManager(
            capability_registry=registry, authorization_registry=authz, audit_log=audit
        ),
        started_at=datetime.now(UTC) - timedelta(seconds=12),
    )
    return admin, storage, bus


@pytest.mark.anyio
async def test_list_capabilities_returns_catalog_with_access_counts(tmp_path: Path) -> None:
    admin, storage, bus = await _build(tmp_path)
    body = admin.list_capabilities()
    await bus.stop()
    await storage.stop()
    assert body.total == 2
    refs = [item.ref for item in body.items]
    assert "api:demo-provider:echo@1" in refs
    echo = next(item for item in body.items if item.ref == "api:demo-provider:echo@1")
    assert echo.provider.plugin_id == "demo-provider"
    assert echo.provider.plugin_name == "Demo Provider"
    assert echo.access.grants_active == 1
    assert echo.access.requests_pending == 1
    assert echo.availability.provider_state == "active"
    assert echo.availability.status == "available"


@pytest.mark.anyio
async def test_list_capabilities_filters(tmp_path: Path) -> None:
    admin, storage, bus = await _build(tmp_path)
    by_kind = admin.list_capabilities(kind="tool")
    by_q = admin.list_capabilities(query="echo")
    await bus.stop()
    await storage.stop()
    assert by_kind.total == 1
    assert by_kind.items[0].kind == "tool"
    assert by_q.total == 1
    assert by_q.items[0].ref == "api:demo-provider:echo@1"


@pytest.mark.anyio
async def test_capability_detail_includes_consumers_and_contract(tmp_path: Path) -> None:
    admin, storage, bus = await _build(tmp_path)
    body = admin.get_capability_detail("api:demo-provider:echo@1")
    await bus.stop()
    await storage.stop()
    assert body.ref == "api:demo-provider:echo@1"
    assert body.input_schema == {"type": "object"}
    states = {c.consumer: c.state for c in body.consumers}
    assert states["plugin:consumer.a"] == "granted"
    assert states["plugin:consumer.b"] == "request_pending"
    pending = next(c for c in body.consumers if c.state == "request_pending")
    assert pending.reason == "Need echo"
    assert pending.request_id


@pytest.mark.anyio
async def test_capability_detail_unknown_ref_404(tmp_path: Path) -> None:
    from orbit.core.errors import NotFoundError

    admin, storage, bus = await _build(tmp_path)
    with pytest.raises(NotFoundError):
        admin.get_capability_detail("api:demo-provider:nope@1")
    await bus.stop()
    await storage.stop()


@pytest.mark.anyio
async def test_capability_detail_malformed_ref_400(tmp_path: Path) -> None:
    from orbit.core.errors import OrbitError

    admin, storage, bus = await _build(tmp_path)
    with pytest.raises(OrbitError) as err:
        admin.get_capability_detail("not-a-ref")
    assert err.value.code == "VALIDATION_FAILED"
    await bus.stop()
    await storage.stop()
