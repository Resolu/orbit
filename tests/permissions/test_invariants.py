"""Permission invariants (prompt 12-02, arch. 11/12: CAP-001, PERM-001,
PERM-005, PERM-007, SDK-004/DEC-V11).

The detailed permission suite lives with each phase (``tests/unit/
test_permission_manager.py``, ``tests/integration/test_permissions_registries
.py``, ``tests/security/test_default_deny_matrix.py``). This module states the
project-level invariants explicitly, on the real registers:

- CAP-001: discovery ≠ authorization (a registered capability is listed but
  refused without a grant);
- PERM-001: default deny per principal;
- PERM-005: revocation is effective at the next check (no cache);
- PERM-007: every access and refusal is audited;
- SDK-004/DEC-V11: no self-grant is possible from the SDK surface.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from conftest import PermissionComponents, build_permission_stack, stop_permission_stack
from orbit.core.permissions.audit import AuditAction
from orbit.core.permissions.authorization import GrantRequest
from orbit.core.permissions.capabilities import CapabilityDefinition
from orbit.core.permissions.manager import DecisionCause
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.storage.manager import StorageManager

pytestmark = [pytest.mark.integration, pytest.mark.permissions]


@pytest.fixture
async def permissions(tmp_path: Path) -> AsyncIterator[PermissionComponents]:
    storage = StorageManager(tmp_path / "home")
    await storage.start()
    stack = await build_permission_stack(storage)
    try:
        yield stack
    finally:
        await stop_permission_stack(stack)
        await storage.stop()


def _register(permissions: PermissionComponents, provider: str = "github-connector") -> str:
    record = permissions.capabilities.register(
        provider_id=provider,
        definition=CapabilityDefinition(
            kind="generic", name="pr-feed", version="1.0.0", description="PR feed"
        ),
    )
    return str(record.ref)


def test_cap_001_discovery_is_not_authorization(permissions: PermissionComponents) -> None:
    """CAP-001: the capability is discoverable, but invoking it without a
    grant is refused."""
    ref = _register(permissions)
    # Discovery: the capability is listed (it is not a secret).
    assert [str(record.ref) for record in permissions.capabilities.list()] == [ref]
    assert permissions.manager.evaluate("plugin:ci-monitor", ref).allowed is False
    decision = permissions.manager.check("plugin:ci-monitor", ref)
    assert decision.allowed is False
    assert decision.cause is DecisionCause.NO_GRANT_DEFAULT_DENY


@pytest.mark.parametrize("principal", ["plugin:ci-monitor", "plugin:other"])
def test_perm_001_default_deny_per_principal(
    permissions: PermissionComponents, principal: str
) -> None:
    ref = _register(permissions)
    decision = permissions.manager.check(principal, ref)
    assert decision.allowed is False
    assert decision.consumer == principal


def test_perm_001_user_principal_keeps_the_documented_local_reading_access(
    permissions: PermissionComponents,
) -> None:
    """The only documented non-grant allowance: the local UI user reads
    (arch. 12 §3). It is named, not an implicit deny bypass."""
    ref = _register(permissions)
    decision = permissions.manager.check("user", ref)
    assert decision.allowed is True
    assert decision.cause is DecisionCause.UI_LOCAL


def test_perm_005_revocation_is_immediate_at_the_next_check(
    permissions: PermissionComponents,
) -> None:
    ref = _register(permissions)
    grant = permissions.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor", capability=parse_capability_ref(ref), granted_by="user"
        )
    )
    assert permissions.manager.check("plugin:ci-monitor", ref).allowed is True
    permissions.authorization.revoke(grant.grant_id)
    assert permissions.manager.check("plugin:ci-monitor", ref).allowed is False


def test_perm_007_accesses_and_refusals_are_audited(
    permissions: PermissionComponents,
) -> None:
    ref = _register(permissions)
    permissions.manager.check("plugin:ci-monitor", ref, invocation_id="denied-1")
    permissions.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor", capability=parse_capability_ref(ref), granted_by="user"
        )
    )
    permissions.manager.check("plugin:ci-monitor", ref, invocation_id="allowed-1")
    entries = permissions.audit.query(principal="plugin:ci-monitor")
    # The grant itself is audited too: filter on the access decisions.
    access = [entry for entry in entries if entry.action.startswith("access.")]
    assert [entry.action for entry in access] == [
        AuditAction.ACCESS_DENIED.value,
        AuditAction.ACCESS_GRANTED.value,
    ]
    assert [entry.invocation_id for entry in access] == ["denied-1", "allowed-1"]
    assert access[0].result == "denied"


async def test_acheck_has_the_same_evaluation_as_check(
    permissions: PermissionComponents,
) -> None:
    ref = _register(permissions)
    sync_decision = permissions.manager.check("plugin:ci-monitor", ref)
    async_decision = await permissions.manager.acheck("plugin:ci-monitor", ref)
    assert async_decision.allowed == sync_decision.allowed
    assert async_decision.cause == sync_decision.cause


def test_options_are_exposed(permissions: PermissionComponents) -> None:
    options = permissions.manager.options
    assert options is not None
    assert permissions.manager.options is options  # immutable, no per-call rebuild


async def test_event_grant_covers_the_granted_provider_space(
    permissions: PermissionComponents,
) -> None:
    """An event grant is scoped to the plugin namespace named by its pattern.

    A trailing ``*`` covers the multi-segment event types of that plugin
    (the documented example ``event:publish:github-connector.*``), and a
    grant for another plugin never covers this one (regression fixed in
    12-02: the fallback used to accept every grant of the same operation).
    """
    permissions.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor",
            capability=parse_capability_ref("event:publish:event.other-plugin.*"),
            granted_by="user",
        )
    )
    same_provider = permissions.manager.check(
        "plugin:ci-monitor", "event:publish:event.other-plugin.feed.updated"
    )
    assert same_provider.allowed is True
    deeper = permissions.manager.check(
        "plugin:ci-monitor", "event:publish:event.other-plugin.feed.updated.extra"
    )
    assert deeper.allowed is True  # trailing wildcard covers the remainder
    other_provider = permissions.manager.check(
        "plugin:ci-monitor", "event:publish:event.third-plugin.feed.updated"
    )
    assert other_provider.allowed is False
    # A middle wildcard matches exactly one segment.
    permissions.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor",
            capability=parse_capability_ref("event:subscribe:event.other-plugin.*.updated"),
            granted_by="user",
        )
    )
    assert (
        permissions.manager.check(
            "plugin:ci-monitor", "event:subscribe:event.other-plugin.feed.updated"
        ).allowed
        is True
    )
    assert (
        permissions.manager.check(
            "plugin:ci-monitor", "event:subscribe:event.other-plugin.feed.deep.updated"
        ).allowed
        is False
    )


async def test_a_versioned_grant_does_not_open_an_event_object(
    permissions: PermissionComponents,
) -> None:
    ref = _register(permissions)
    permissions.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor", capability=parse_capability_ref(ref), granted_by="user"
        )
    )
    decision = permissions.manager.check(
        "plugin:ci-monitor", "event:publish:event.other-plugin.feed.updated"
    )
    assert decision.allowed is False


def test_sdk_004_no_self_grant_from_the_sdk_surface() -> None:
    """SDK-004/DEC-V11: the plugin-facing permission access is read-only
    (consultation and request), never a grant/revoke."""
    from orbit.sdk.context import PermissionAccess

    surface = {name for name in dir(PermissionAccess) if not name.startswith("_")}
    assert "is_authorized" in surface
    assert "request" in surface
    assert not surface & {"grant", "create_grant", "revoke", "authorize", "set_grant"}
    # And the manager itself exposes no mutation entry point either.
    from orbit.core.permissions.manager import PermissionManager

    manager_surface = {name for name in dir(PermissionManager) if not name.startswith("_")}
    assert not manager_surface & {"grant", "revoke", "create_grant", "authorize"}
