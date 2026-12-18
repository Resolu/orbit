"""Unit tests of the AccessRequestRegistry (prompt 05-03, arch. 11 §4,
arch. 12 §2/§5/§6, CAP-003/004, PERM-002, CUI-804).

The registry stores the access requests; a decision is a human action and
never removes a decided request (consultable ``rejected`` state).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from orbit.core.permissions.audit import AuditAction, AuditLog
from orbit.core.permissions.authorization import AuthorizationRegistry
from orbit.core.permissions.capabilities import CapabilityDefinition, CapabilityRegistry
from orbit.core.permissions.errors import (
    AccessRequestNotFoundError,
    AccessRequestStateError,
    CapabilityNotFoundError,
    CapabilityRefError,
)
from orbit.core.permissions.refs import parse_capability_ref
from orbit.core.permissions.requests import (
    AccessRequest,
    AccessRequestRegistry,
    AccessRequestState,
)
from orbit.core.storage.manager import StorageManager

pytestmark = pytest.mark.asyncio

_REF = "generic:github-connector:pr-feed@2"
_CONSUMER = "plugin:ci-monitor"


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


class Stack:
    """Started permission truth layer + the access-request registry."""

    def __init__(self, storage: StorageManager) -> None:
        self.audit = AuditLog(storage)
        self.capabilities = CapabilityRegistry(storage)
        self.authorization = AuthorizationRegistry(storage, self.audit)
        self.created: list[AccessRequest] = []
        self.decided: list[AccessRequest] = []
        self.requests = AccessRequestRegistry(
            storage,
            self.audit,
            self.capabilities,
            self.authorization,
            on_created=self.created.append,
            on_decided=self.decided.append,
        )


@pytest.fixture
async def stack(storage: StorageManager) -> Stack:
    bundle = Stack(storage)
    for service in (
        bundle.audit,
        bundle.capabilities,
        bundle.authorization,
        bundle.requests,
    ):
        await service.start()
    return bundle


def _expose_provider_capability(stack: Stack, *, name: str = "pr-feed", major: int = 2) -> str:
    stack.capabilities.register(
        provider_id="github-connector",
        definition=CapabilityDefinition(
            kind="generic",
            name=name,
            version=f"{major}.0.0",
            description="PR feed",
        ),
    )
    return f"generic:github-connector:{name}@{major}"


async def test_create_persists_a_pending_request_and_notifies(stack: Stack) -> None:
    ref = _expose_provider_capability(stack)

    request = stack.requests.create(_CONSUMER, ref, "Track pull requests")

    assert request.state is AccessRequestState.PENDING
    assert request.capability == ref
    assert request.consumer == _CONSUMER
    assert request.reason == "Track pull requests"
    assert request.decided_at is None and request.grant_id is None
    assert stack.created == [request]
    created = stack.audit.query(action=AuditAction.ACCESS_REQUEST_CREATED.value)
    assert len(created) == 1
    assert created[0].principal == _CONSUMER


async def test_request_unknown_capability_is_a_typed_error_not_pending(
    stack: Stack,
) -> None:
    with pytest.raises(CapabilityNotFoundError):
        stack.requests.create(_CONSUMER, _REF, "Track pull requests")
    assert stack.requests.list() == []


async def test_request_malformed_reference_is_rejected(stack: Stack) -> None:
    _expose_provider_capability(stack)
    with pytest.raises(CapabilityRefError):
        stack.requests.create(_CONSUMER, "not-a-capability-ref", "reason")


async def test_duplicate_pending_request_updates_reason_without_duplicating(
    stack: Stack,
) -> None:
    """Documented policy (prompt 05-03 task 1): a second request for the
    same (consumer, capability) while still pending refreshes the reason."""
    ref = _expose_provider_capability(stack)
    first = stack.requests.create(_CONSUMER, ref, "First intent")
    second = stack.requests.create(_CONSUMER, ref, "Updated intent")

    assert second.request_id == first.request_id
    assert second.reason == "Updated intent"
    assert len(stack.requests.list(state=AccessRequestState.PENDING)) == 1
    # The creation notification fired only once (no duplicated card).
    assert len(stack.created) == 1


async def test_decide_granted_creates_an_active_grant_naming_decided_by(
    stack: Stack,
) -> None:
    ref = _expose_provider_capability(stack)
    request = stack.requests.create(_CONSUMER, ref, "Track pull requests")

    decided = stack.requests.decide(request.request_id, granted=True, decided_by="user")

    assert decided.state is AccessRequestState.GRANTED
    assert decided.decided_by == "user"
    assert decided.decided_at is not None
    assert decided.grant_id is not None
    grant = stack.authorization.get(decided.grant_id)
    assert grant.state.value == "active"
    assert grant.consumer == _CONSUMER
    assert grant.reason == "Track pull requests"
    # Both the request decision and the grant creation are audited (CUI-804,
    # PERM-007), and the plugin is notified (on_decided + core.grant.changed
    # wiring of the bootstrap on the authorization side).
    assert stack.decided == [decided]
    actions = {entry.action for entry in stack.audit.query(principal="user")}
    assert AuditAction.ACCESS_REQUEST_GRANTED.value in actions
    assert AuditAction.GRANT_CREATED.value in actions


async def test_decide_rejected_keeps_the_request_consultable(stack: Stack) -> None:
    ref = _expose_provider_capability(stack)
    request = stack.requests.create(_CONSUMER, ref, "Track pull requests")

    decided = stack.requests.decide(request.request_id, granted=False, decided_by="user")

    assert decided.state is AccessRequestState.REJECTED
    assert decided.grant_id is None
    assert stack.authorization.list(consumer=_CONSUMER) == []
    # The refusal is audited and the request remains listed (CUI-804: no
    # disappearance of the request).
    actions = {entry.action for entry in stack.audit.query(principal="user")}
    assert AuditAction.ACCESS_REQUEST_REJECTED.value in actions
    assert stack.requests.get(request.request_id) == decided
    assert stack.requests.latest_request(_CONSUMER, ref, AccessRequestState.REJECTED) == decided


async def test_double_decision_is_an_explicit_rejection(stack: Stack) -> None:
    ref = _expose_provider_capability(stack)
    request = stack.requests.create(_CONSUMER, ref, "Track pull requests")
    stack.requests.decide(request.request_id, granted=True, decided_by="user")

    with pytest.raises(AccessRequestStateError):
        stack.requests.decide(request.request_id, granted=True, decided_by="user")
    with pytest.raises(AccessRequestStateError):
        stack.requests.decide(request.request_id, granted=False, decided_by="user")
    # The decision was not changed by the refused attempts.
    assert stack.requests.get(request.request_id).state is AccessRequestState.GRANTED


async def test_decision_on_unknown_request_raises_typed_error(stack: Stack) -> None:
    with pytest.raises(AccessRequestNotFoundError):
        stack.requests.decide("does-not-exist", granted=True, decided_by="user")


async def test_listing_survives_a_capability_leaving_the_inventory(
    stack: Stack,
) -> None:
    """CUI-804: a decided request stays consultable even when its capability
    is withdrawn (LC-006) — listing never raises."""
    ref = _expose_provider_capability(stack)
    request = stack.requests.create(_CONSUMER, ref, "Track pull requests")
    stack.requests.decide(request.request_id, granted=False, decided_by="user")

    stack.capabilities.withdraw(parse_capability_ref(ref))

    listed = stack.requests.list(state=AccessRequestState.REJECTED)
    assert [item.request_id for item in listed] == [request.request_id]
