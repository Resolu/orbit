"""Unit tests of the AuthorizationRegistry (prompt 05-01 task 3, arch. 12
§1/§6, PERM-002/006, COMPAT-003).

The registry stores the grants; it never evaluates them (the decision
belongs to the 05-02 PermissionManager) and it is decoupled from the
CapabilityRegistry (DEC-V13): a grant can exist without an active
capability and vice versa.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import (
    AuthorizationRegistry,
    GrantRequest,
    GrantState,
)
from orbit.core.permissions.errors import (
    DuplicateGrantError,
    GrantNotFoundError,
    GrantStateError,
)
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


@pytest.fixture
def audit(storage: StorageManager) -> AuditLog:
    return AuditLog(storage)


@pytest.fixture
def registry(storage: StorageManager, audit: AuditLog) -> AuthorizationRegistry:
    return AuthorizationRegistry(storage, audit_log=audit)


def _request(**overrides: Any) -> GrantRequest:
    params: dict[str, Any] = {
        "consumer": "plugin:ci-monitor",
        "capability": parse_capability_ref("generic:github-connector:pr-feed@2"),
        "granted_by": "user",
        "reason": "Suivi des PR",
    }
    params.update(overrides)
    return GrantRequest(**params)


class TestGrantLifecycle:
    async def test_grant_is_created_with_the_documented_shape(
        self, registry: AuthorizationRegistry
    ) -> None:
        grant = registry.grant(_request())
        assert grant.grant_id
        assert grant.consumer == "plugin:ci-monitor"
        assert grant.provider == "github-connector"
        assert grant.capability == "generic:github-connector:pr-feed@2"
        assert grant.state is GrantState.ACTIVE
        assert grant.granted_by == "user"  # a human decision (PERM-002)
        assert grant.granted_at  # ISO 8601 UTC (TIME-001)
        assert grant.reason == "Suivi des PR"
        assert grant.scope == {}

    async def test_grant_is_persisted_and_survives_a_reopen(
        self, storage: StorageManager, audit: AuditLog
    ) -> None:
        first = AuthorizationRegistry(storage, audit_log=audit)
        grant = first.grant(_request())
        second = AuthorizationRegistry(storage, audit_log=audit)
        fetched = second.get(grant.grant_id)
        assert fetched.state is GrantState.ACTIVE
        assert fetched.consumer == grant.consumer

    async def test_duplicate_active_grant_is_refused(self, registry: AuthorizationRegistry) -> None:
        registry.grant(_request())
        with pytest.raises(DuplicateGrantError):
            registry.grant(_request())

    async def test_revoke_is_immediate_and_persisted(self, registry: AuthorizationRegistry) -> None:
        grant = registry.grant(_request())
        revoked = registry.revoke(grant.grant_id)
        assert revoked.state is GrantState.REVOKED
        assert revoked.revoked_at is not None
        assert registry.get(grant.grant_id).state is GrantState.REVOKED

    async def test_revoking_an_unknown_grant_fails(self, registry: AuthorizationRegistry) -> None:
        with pytest.raises(GrantNotFoundError):
            registry.revoke("gr_unknown")

    async def test_revoking_twice_is_refused(self, registry: AuthorizationRegistry) -> None:
        grant = registry.grant(_request())
        registry.revoke(grant.grant_id)
        with pytest.raises(GrantStateError):
            registry.revoke(grant.grant_id)

    async def test_new_grant_for_a_revoked_reference_is_possible(
        self, registry: AuthorizationRegistry
    ) -> None:
        """A revoked decision does not block a new, explicit human grant."""
        first = registry.grant(_request())
        registry.revoke(first.grant_id)
        second = registry.grant(_request())
        assert second.state is GrantState.ACTIVE
        assert second.grant_id != first.grant_id

    async def test_major_is_part_of_the_grant_identity_compat_003(
        self, registry: AuthorizationRegistry
    ) -> None:
        """A grant for ``@1`` never covers ``@2`` (arch. 18 §2.2): the two
        references are distinct grant objects."""
        registry.grant(
            _request(capability=parse_capability_ref("generic:github-connector:pr-feed@1"))
        )
        listed = registry.list(capability="generic:github-connector:pr-feed@2")
        assert listed == []
        assert len(registry.list(capability="generic:github-connector:pr-feed@1")) == 1


class TestConsumerSuspension:
    async def test_suspension_at_uninstallation_keeps_the_grants(
        self, registry: AuthorizationRegistry
    ) -> None:
        """PERM-006: suspended, never deleted."""
        grant = registry.grant(_request())
        suspended = registry.suspend_consumer_grants("plugin:ci-monitor")
        assert suspended == 1
        fetched = registry.get(grant.grant_id)
        assert fetched.state is GrantState.SUSPENDED
        assert fetched.suspended_at is not None
        assert fetched.consumer == "plugin:ci-monitor"  # the row survives

    async def test_restoration_requires_an_explicit_confirmation(
        self, registry: AuthorizationRegistry
    ) -> None:
        registry.grant(_request())
        registry.suspend_consumer_grants("plugin:ci-monitor")
        with pytest.raises(GrantStateError):
            registry.restore_consumer_grants("plugin:ci-monitor", confirmed=False)
        restored = registry.restore_consumer_grants("plugin:ci-monitor", confirmed=True)
        assert restored == 1
        assert all(
            grant.state is GrantState.ACTIVE
            for grant in registry.list(consumer="plugin:ci-monitor")
        )

    async def test_suspension_only_touches_the_consumer_grants(
        self, registry: AuthorizationRegistry
    ) -> None:
        registry.grant(_request())
        registry.grant(_request(consumer="plugin:other"))
        registry.suspend_consumer_grants("plugin:ci-monitor")
        states = {grant.consumer: grant.state for grant in registry.list()}
        assert states["plugin:ci-monitor"] is GrantState.SUSPENDED
        assert states["plugin:other"] is GrantState.ACTIVE

    async def test_suspended_consumer_can_be_revoked(self, registry: AuthorizationRegistry) -> None:
        grant = registry.grant(_request())
        registry.suspend_consumer_grants("plugin:ci-monitor")
        revoked = registry.revoke(grant.grant_id)
        assert revoked.state is GrantState.REVOKED


class TestGrantChangeAudit:
    async def test_every_change_is_audited(self, registry: AuthorizationRegistry) -> None:
        grant = registry.grant(_request())
        registry.suspend_consumer_grants("plugin:ci-monitor")
        registry.restore_consumer_grants("plugin:ci-monitor", confirmed=True)
        registry.revoke(grant.grant_id)
        actions = [entry.action for entry in registry._audit_log.query(principal="user")]
        assert actions == [
            AuditAction.GRANT_CREATED,
            AuditAction.GRANT_SUSPENDED,
            AuditAction.GRANT_RESTORED,
            AuditAction.GRANT_REVOKED,
        ]

    async def test_change_publisher_is_notified(
        self, storage: StorageManager, audit: AuditLog
    ) -> None:
        seen: list[tuple[str, str]] = []
        registry = AuthorizationRegistry(
            storage,
            audit_log=audit,
            on_change=lambda grant, action: seen.append((action, grant.state.value)),
        )
        grant = registry.grant(_request())
        registry.revoke(grant.grant_id)
        assert seen == [
            ("created", "active"),
            ("revoked", "revoked"),
        ]


class TestDecoupling:
    async def test_grants_survive_a_provider_uninstallation(
        self, registry: AuthorizationRegistry
    ) -> None:
        """Arch. 11 §6: the grants of an uninstalled provider are kept (and
        simply have no effect while the capability is absent) — listing a
        grant whose capability is not registered raises nothing."""
        grant = registry.grant(_request(capability=parse_capability_ref("generic:ghost:absent@1")))
        assert registry.get(grant.grant_id).state is GrantState.ACTIVE
        assert len(registry.list(provider="ghost")) == 1
