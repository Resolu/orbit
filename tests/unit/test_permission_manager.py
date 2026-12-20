"""Unit tests of the PermissionManager (prompt 05-02, arch. 12 §3, arch. 03
§3 ``IPermissionManager``).

Scenarios: the default-deny policy of arch. 12 §3 (no grant → refusal for
every inter-principal access), the two documented exceptions (publication in
the plugin's own event space, safe native tools list), the explicit
pre-authorization policy option, the revoked/suspended grant states, the
explicit (never boolean) decision object, the absence of any caching
(a revocation is effective at the very next ``check``) and the audit of
every decision in the append-only AuditLog.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry, GrantRequest
from orbit.core.permissions.capabilities import CapabilityDefinition, CapabilityRegistry
from orbit.core.permissions.manager import (
    DecisionCause,
    PermissionDecision,
    PermissionManager,
    PermissionOptions,
)
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.unit


class PermissionUnitStack:
    """Storage + the three registers + the PermissionManager, all real."""

    def __init__(self, home: Path) -> None:
        self.storage = StorageManager(home)
        self.audit = AuditLog(self.storage)
        self.capabilities = CapabilityRegistry(self.storage)
        self.authorization = AuthorizationRegistry(self.storage, self.audit)
        self.manager = PermissionManager(
            capability_registry=self.capabilities,
            authorization_registry=self.authorization,
            audit_log=self.audit,
        )

    async def start(self) -> None:
        await self.storage.start()
        await self.audit.start()
        await self.capabilities.start()
        await self.authorization.start()
        await self.manager.start()

    async def aclose(self) -> None:
        await self.manager.stop()
        await self.authorization.stop()
        await self.capabilities.stop()
        await self.audit.stop()
        await self.storage.stop()


@pytest.fixture(name="stack")
async def _stack(tmp_path: Path):
    unit = PermissionUnitStack(tmp_path / "home")
    await unit.start()
    try:
        yield unit
    finally:
        await unit.aclose()


def _register_provider_capability(stack: PermissionUnitStack, provider: str = "provider") -> str:
    record = stack.capabilities.register(
        provider_id=provider,
        definition=CapabilityDefinition(
            kind="generic",
            name="pr-feed",
            version="2.0.0",
            description="PR feed",
        ),
    )
    return str(record.ref)


async def test_no_grant_invoking_another_plugin_is_denied_by_default(stack: PermissionUnitStack):
    ref = _register_provider_capability(stack)
    decision = stack.manager.check("plugin:ci-monitor", ref)
    assert isinstance(decision, PermissionDecision)
    assert decision.allowed is False
    assert decision.cause is DecisionCause.NO_GRANT_DEFAULT_DENY
    assert decision.consumer == "plugin:ci-monitor"
    assert decision.capability == ref


async def test_active_grant_allows_the_invocation(stack: PermissionUnitStack):
    ref = _register_provider_capability(stack)
    stack.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor",
            capability=parse_capability_ref(ref),
            granted_by="user",
            reason="PR follow-up",
        )
    )
    decision = stack.manager.check("plugin:ci-monitor", ref)
    assert decision.allowed is True
    assert decision.cause is DecisionCause.GRANTED
    assert decision.grant_id is not None


async def test_revocation_is_effective_at_the_next_check_without_cache(
    stack: PermissionUnitStack,
):
    """PERM-005/CAP-005: the very next ``check`` after ``revoke`` refuses."""
    ref = _register_provider_capability(stack)
    grant = stack.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor",
            capability=parse_capability_ref(ref),
            granted_by="user",
        )
    )
    assert stack.manager.check("plugin:ci-monitor", ref).allowed is True
    stack.authorization.revoke(grant.grant_id)
    decision = stack.manager.check("plugin:ci-monitor", ref)
    assert decision.allowed is False
    assert decision.cause is DecisionCause.GRANT_REVOKED


async def test_suspended_grant_is_denied(stack: PermissionUnitStack):
    ref = _register_provider_capability(stack)
    stack.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor",
            capability=parse_capability_ref(ref),
            granted_by="user",
        )
    )
    stack.authorization.suspend_consumer_grants("ci-monitor")
    decision = stack.manager.check("plugin:ci-monitor", ref)
    assert decision.allowed is False
    assert decision.cause is DecisionCause.GRANT_SUSPENDED


async def test_publication_in_the_own_event_space_is_allowed_by_default(
    stack: PermissionUnitStack,
):
    """PERM-001 exception: the plugin's own event space (arch. 12 §3)."""
    decision = stack.manager.check(
        "plugin:ci-monitor", "event:publish:event.ci-monitor.pipelines.finished"
    )
    assert decision.allowed is True
    assert decision.cause is DecisionCause.SELF_EVENT_SPACE


async def test_publication_outside_the_own_event_space_is_denied_by_default(
    stack: PermissionUnitStack,
):
    decision = stack.manager.check(
        "plugin:ci-monitor", "event:publish:event.other-plugin.feed.updated"
    )
    assert decision.allowed is False
    assert decision.cause is DecisionCause.NO_GRANT_DEFAULT_DENY


async def test_subscription_to_another_plugin_events_is_denied_by_default(
    stack: PermissionUnitStack,
):
    """The own-space exception does NOT extend to subscriptions (arch. 12 §3)."""
    decision = stack.manager.check("plugin:ci-monitor", "event:subscribe:event.other.*")
    assert decision.allowed is False
    assert decision.cause is DecisionCause.NO_GRANT_DEFAULT_DENY


async def test_subscription_inside_the_own_event_space_is_allowed(stack: PermissionUnitStack):
    decision = stack.manager.check("plugin:ci-monitor", "event:subscribe:event.ci-monitor.*")
    assert decision.allowed is True
    assert decision.cause is DecisionCause.SELF_EVENT_SPACE


async def test_event_grant_authorizes_a_foreign_publication(stack: PermissionUnitStack):
    stack.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor",
            capability=parse_capability_ref("event:publish:event.other-plugin.*"),
            granted_by="user",
        )
    )
    decision = stack.manager.check(
        "plugin:ci-monitor", "event:publish:event.other-plugin.feed.updated"
    )
    assert decision.allowed is True
    assert decision.cause is DecisionCause.GRANTED


async def test_native_tool_is_denied_outside_the_safe_list(stack: PermissionUnitStack):
    decision = stack.manager.check("plugin:ci-monitor", "tool:core:http-request@1")
    assert decision.allowed is False
    assert decision.cause is DecisionCause.NO_GRANT_DEFAULT_DENY


async def test_safe_native_tool_option_is_applied(stack: PermissionUnitStack):
    """The safe-tools option is wired; the default list stays empty (refus)."""
    manager = PermissionManager(
        capability_registry=stack.capabilities,
        authorization_registry=stack.authorization,
        audit_log=stack.audit,
        options=PermissionOptions(safe_native_tools=frozenset({"clock"})),
    )
    allowed = manager.check("plugin:ci-monitor", "tool:core:clock@1")
    denied = manager.check("plugin:ci-monitor", "tool:core:http-request@1")
    assert allowed.allowed is True
    assert allowed.cause is DecisionCause.SAFE_NATIVE_TOOL
    assert denied.allowed is False


async def test_pre_authorization_policy_option(stack: PermissionUnitStack):
    """Pre-authorization by policy is configurable; the default is empty."""
    manager = PermissionManager(
        capability_registry=stack.capabilities,
        authorization_registry=stack.authorization,
        audit_log=stack.audit,
        options=PermissionOptions(pre_authorized_prefixes=("tool:core:",)),
    )
    decision = manager.check("plugin:ci-monitor", "tool:core:json-format@1")
    assert decision.allowed is True
    assert decision.cause is DecisionCause.PRE_AUTHORIZED


async def test_user_principal_has_the_local_ui_reading_access(stack: PermissionUnitStack):
    """UI locale: wide reading (arch. 12 §3, last row)."""
    decision = stack.manager.check("user", "generic:provider:pr-feed@2")
    assert decision.allowed is True
    assert decision.cause is DecisionCause.UI_LOCAL


async def test_malformed_reference_is_refused_and_audited(stack: PermissionUnitStack):
    decision = stack.manager.check("plugin:ci-monitor", "not-a-capability-ref")
    assert decision.allowed is False
    assert decision.cause is DecisionCause.INVALID_REFERENCE


async def test_core_principal_invoking_its_own_capability_is_allowed(stack: PermissionUnitStack):
    """Intra-principal access (consumer == provider) is not an inter-principal
    access: the PERM-001 refusal covers inter-principal accesses only."""
    ref = _register_provider_capability(stack, provider="ci-monitor")
    decision = stack.manager.check("plugin:ci-monitor", ref)
    assert decision.allowed is True
    assert decision.cause is DecisionCause.SELF_CAPABILITY


async def test_every_decision_is_audited(stack: PermissionUnitStack):
    ref = _register_provider_capability(stack)
    stack.manager.check("plugin:ci-monitor", ref, invocation_id="inv-1")
    stack.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor",
            capability=parse_capability_ref(ref),
            granted_by="user",
        )
    )
    stack.manager.check("plugin:ci-monitor", ref, invocation_id="inv-2")
    entries = stack.audit.query(principal="plugin:ci-monitor")
    actions = [entry.action for entry in entries]
    assert actions == [AuditAction.ACCESS_DENIED.value, AuditAction.ACCESS_GRANTED.value]
    assert [entry.invocation_id for entry in entries] == ["inv-1", "inv-2"]
    refused = entries[0]
    assert refused.result == "denied"
    assert refused.object == ref


async def test_no_decision_is_cached_between_checks(stack: PermissionUnitStack):
    """The evaluation queries the AuthorizationRegistry every time: no
    memoised decision survives an invocation (CAP-005, PERM-003)."""
    ref = _register_provider_capability(stack)
    assert stack.manager.check("plugin:ci-monitor", ref).allowed is False
    stack.authorization.grant(
        GrantRequest(
            consumer="plugin:ci-monitor",
            capability=parse_capability_ref(ref),
            granted_by="user",
        )
    )
    assert stack.manager.check("plugin:ci-monitor", ref).allowed is True
    grants = stack.authorization.list(consumer="plugin:ci-monitor")
    stack.authorization.revoke(grants[0].grant_id)
    assert stack.manager.check("plugin:ci-monitor", ref).allowed is False


# ------------------------------- 15-10: config-write service permission ---


async def test_config_write_is_denied_by_default(stack: PermissionUnitStack):
    decision = stack.manager.check("plugin:demo", "config:write:demo")
    assert decision.allowed is False
    assert decision.cause is DecisionCause.NO_GRANT_DEFAULT_DENY


async def test_config_write_human_grant_allows_only_its_plugin(stack: PermissionUnitStack):
    stack.authorization.grant_service(
        consumer="plugin:demo",
        object="config:write:demo",
        provider="demo",
        granted_by="user",
        reason="operator decision",
    )
    allowed = stack.manager.check("plugin:demo", "config:write:demo")
    assert allowed.allowed is True
    assert allowed.cause is DecisionCause.GRANTED
    # The object of one plugin never authorizes another plugin.
    other = stack.manager.check("plugin:other", "config:write:demo")
    assert other.allowed is False


async def test_revoked_config_write_grant_is_immediately_refused(
    stack: PermissionUnitStack,
):
    grant = stack.authorization.grant_service(
        consumer="plugin:demo",
        object="config:write:demo",
        provider="demo",
        granted_by="user",
    )
    assert stack.manager.check("plugin:demo", "config:write:demo").allowed is True
    stack.authorization.revoke(grant.grant_id)
    decision = stack.manager.check("plugin:demo", "config:write:demo")
    assert decision.allowed is False
    assert decision.cause is DecisionCause.GRANT_REVOKED
