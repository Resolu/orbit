"""Security audit 11-02 — default-deny matrix (PERM-001, API-AUTH-001, 12 §3).

Every documented principal is exercised against every permission object kind:
the expected answer is a refusal, except the documented exceptions of
``12-permissions-and-authorization.md`` §3:

- the plugin's own capability and its own event space (``plugin.<id>.*``);
- the local UI principal (``user``), whose reading is wide (the write
  confirmations are a UX concern above this engine);
- a grant explicitly created by a human (covered by the dedicated tests).

Every cell also asserts the append-only audit entry of the decision
(PERM-007): an allowed access is ``access.granted``, a refusal
``access.denied``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import PermissionComponents, build_permission_stack, stop_permission_stack
from orbit.core.permissions.audit import AuditAction
from orbit.core.permissions.manager import DecisionCause
from orbit.core.storage.manager import StorageManager

pytestmark = [pytest.mark.integration, pytest.mark.security]

#: The five documented principal families (arch. 12 §1).
PRINCIPALS = (
    "plugin:alpha",
    "core",
    "http-client:ci",
    "mcp-client:cli",
    "user",
)

#: One canonical object per permission object family. Every provider is a
#: *foreign* plugin (``beta``) except the native tool owned by the Core, so the
#: default policy has no self-capability exception to apply.
OBJECTS: dict[str, str] = {
    "tool": "tool:core:clock@1",
    "capability": "generic:beta:summarize@1",
    "api": "api:beta:items@1",
    "event_publish": "event:publish:event.beta.topic",
    "event_subscribe": "event:subscribe:event.beta.topic",
    "mcp": "mcp:beta:tool.search@1",
}


@pytest.fixture
async def permissions(tmp_path: Path):
    storage = StorageManager(tmp_path / "home")
    await storage.start()
    stack = await build_permission_stack(storage)
    try:
        yield stack
    finally:
        await stop_permission_stack(stack)
        await storage.stop()


def _last_entry(stack: PermissionComponents, principal: str, ref: str) -> Any:
    entries = stack.audit.query(principal=principal, object=ref)
    assert entries, f"no audit entry for {principal} on {ref}"
    return entries[-1]


@pytest.mark.parametrize(("kind", "ref"), sorted(OBJECTS.items()))
@pytest.mark.parametrize("principal", PRINCIPALS)
def test_default_deny_for_every_principal_and_object(
    permissions: PermissionComponents, principal: str, kind: str, ref: str
) -> None:
    decision = permissions.manager.check(principal, ref)

    # 12 §3: the only documented exception for these foreign objects is the
    # local UI principal (wide reading); every other principal is refused by
    # default without a grant.
    expected_allowed = principal == "user"
    assert decision.allowed is expected_allowed, (principal, kind, decision)
    if expected_allowed:
        assert decision.cause is DecisionCause.UI_LOCAL
    else:
        assert decision.cause is DecisionCause.NO_GRANT_DEFAULT_DENY

    entry = _last_entry(permissions, principal, ref)
    assert entry.action == (
        AuditAction.ACCESS_GRANTED.value if expected_allowed else AuditAction.ACCESS_DENIED.value
    )
    assert entry.result == ("allowed" if expected_allowed else "denied")
    assert entry.ts  # timestamped (12 §7 entry shape)
    assert entry.details["cause"] == decision.cause.value


@pytest.mark.parametrize(
    ("ref", "cause"),
    [
        ("generic:alpha:own@1", DecisionCause.SELF_CAPABILITY),
        ("event:publish:event.alpha.topic", DecisionCause.SELF_EVENT_SPACE),
        ("event:subscribe:event.alpha.topic", DecisionCause.SELF_EVENT_SPACE),
    ],
)
def test_plugin_own_space_is_allowed_by_default(
    permissions: PermissionComponents, ref: str, cause: DecisionCause
) -> None:
    decision = permissions.manager.check("plugin:alpha", ref)
    assert decision.allowed is True
    assert decision.cause is cause
    assert _last_entry(permissions, "plugin:alpha", ref).action == AuditAction.ACCESS_GRANTED.value


def test_a_grant_is_the_only_way_to_open_a_foreign_object(
    permissions: PermissionComponents,
) -> None:
    from orbit.core.permissions.authorization import GrantRequest
    from orbit.core.permissions.refs import parse_capability_ref

    ref = "generic:beta:summarize@1"
    assert permissions.manager.check("plugin:alpha", ref).allowed is False
    permissions.authorization.grant(
        GrantRequest(
            consumer="plugin:alpha",
            capability=parse_capability_ref(ref),
            granted_by="user",
            reason="security audit matrix",
        )
    )
    decision = permissions.manager.check("plugin:alpha", ref)
    assert decision.allowed is True
    assert decision.cause is DecisionCause.GRANTED


def test_secrets_are_not_a_capability_grant_object(permissions: PermissionComponents) -> None:
    """The secrets surface is scoped by the verified plugin identity, not by a
    permission grant: a ``secret:`` object is not a canonical capability
    reference and is refused explicitly (and audited)."""
    ref = "secret:read:token"
    decision = permissions.manager.check("plugin:alpha", ref)
    assert decision.allowed is False
    assert decision.cause is DecisionCause.INVALID_REFERENCE
    assert _last_entry(permissions, "plugin:alpha", ref).result == "denied"
