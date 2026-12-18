"""Integration scenarios of the access-request flow (prompt 05-03 §8).

The scenarios run the **real** stack — StorageManager, AuditLog,
CapabilityRegistry, AuthorizationRegistry, PermissionManager,
AccessRequestRegistry, EventBus — behind the real SDK proxies
(``PluginContext`` → ``CapabilityAccess`` / ``PermissionAccess``), exactly
as an in-process plugin reaches the Core:

1. the complete §8 scenario: discovery → non-blocking request (``pending``)
   → human grant through the administration → invocation OK → revocation →
   invocation refused (PERM-005) → clean degraded mode;
2. non-blocking (CAP-003): the request returns immediately, the plugin
   keeps running degraded while the decision is pending;
3. discovery states: ``not_authorized`` → ``pending_request`` →
   ``authorized`` → ``rejected`` (CUI-804: consultable, never removed);
4. failure cases: unknown capability → ``CapabilityNotFound`` (never a
   pending request); a double decision is explicitly refused (CUI-804);
5. audit: the creation, the grant and the rejection each produce an
   append-only entry; the consultations produce none;
6. notification (degraded variant): the plugin consumer observes
   ``core.access.request.created`` / ``core.access.request.decided`` and
   ``core.grant.changed`` on the EventBus;
7. no SDK mutation (SDK-004): no SDK surface creates, modifies or revokes
   a grant.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import build_permission_stack, stop_permission_stack
from orbit.core.events.bus import EventBus
from orbit.core.permissions.audit import AuditAction
from orbit.core.permissions.capabilities import CapabilityDefinition as CoreCapabilityDefinition
from orbit.core.permissions.errors import AccessRequestNotFoundError, AccessRequestStateError
from orbit.core.permissions.requests import AccessRequestRegistry, AccessRequestState
from orbit.core.sdkhost.capabilities import SdkCapabilitiesProvider
from orbit.core.sdkhost.providers import SdkPermissionsProvider
from orbit.core.storage.manager import StorageManager
from orbit.sdk._host import SdkProviders
from orbit.sdk.capabilities import AuthorizationState
from orbit.sdk.capabilities import CapabilityDefinition as SdkCapabilityDefinition
from orbit.sdk.context import PluginContext
from orbit.sdk.errors import CapabilityNotFound, PermissionDenied

pytestmark = pytest.mark.integration

_REF = "generic:provider:pr-feed@2"
_DECIDED_BY = "user"


class AccessRequestProxyStack:
    """The real permission + access-request stack behind the SDK proxies."""

    def __init__(self, home: Path) -> None:
        self._home = home
        self.storage = StorageManager(home)
        self.request_created_events: list[dict[str, Any]] = []
        self.request_decided_events: list[dict[str, Any]] = []
        self.grant_changed_events: list[dict[str, Any]] = []

    async def start(self) -> None:
        await self.storage.start()
        self.bus = EventBus()
        await self.bus.start()
        self.permissions = await build_permission_stack(self.storage, event_bus=self.bus)
        # Same wiring as app.py: the publications go through injected
        # callbacks — the registry never imports the EventBus (CORE-003).
        access_producer = self.bus.create_producer("core.access")

        def _publish_request_created(request: Any) -> None:
            self.bus.publish_threadsafe(
                "core.access.request.created",
                {
                    "request_id": request.request_id,
                    "consumer": request.consumer,
                    "capability": request.capability,
                    "reason": request.reason,
                    "created_at": request.created_at,
                },
                producer=access_producer,
            )

        def _publish_request_decided(request: Any) -> None:
            self.bus.publish_threadsafe(
                "core.access.request.decided",
                {
                    "request_id": request.request_id,
                    "consumer": request.consumer,
                    "capability": request.capability,
                    "decision": request.state.value,
                    "decided_by": request.decided_by or "",
                    "grant_id": request.grant_id,
                },
                producer=access_producer,
            )

        self.requests = AccessRequestRegistry(
            self.storage,
            self.permissions.audit,
            self.permissions.capabilities,
            self.permissions.authorization,
            on_created=_publish_request_created,
            on_decided=_publish_request_decided,
        )
        await self.requests.start()
        self.capabilities_provider = SdkCapabilitiesProvider(
            self.permissions.capabilities,
            self.bus,
            permission_manager=self.permissions.manager,
            audit_log=self.permissions.audit,
            authorization_registry=self.permissions.authorization,
            request_registry=self.requests,
        )
        # The factory binds the Core loop at each activation assembly; the
        # test coroutine runs on that same loop (pytest-asyncio).
        self.capabilities_provider.set_host_loop(asyncio.get_running_loop())
        self.permissions_provider = SdkPermissionsProvider(
            authorization_registry=self.permissions.authorization,
            permission_manager=self.permissions.manager,
            request_registry=self.requests,
        )
        self._subscribe(self.request_created_events, "core.access.request.created")
        self._subscribe(self.request_decided_events, "core.access.request.decided")
        self._subscribe(self.grant_changed_events, "core.grant.changed")

    def _subscribe(self, sink: list[dict[str, Any]], event_type: str) -> None:
        async def _record(event: Any) -> None:
            sink.append(event.data)

        self.bus.subscribe(event_type, _record, consumer="test:harness")

    async def aclose(self) -> None:
        await stop_permission_stack(self.permissions)
        await self.requests.stop()
        await self.bus.stop()
        await self.storage.stop()

    # ------------------------------------------------------------ helpers ---

    def make_context(self, plugin_id: str) -> PluginContext:
        providers = SdkProviders(
            capabilities=self.capabilities_provider,  # type: ignore[arg-type]
            permissions=self.permissions_provider,  # type: ignore[arg-type]
        )
        return PluginContext(
            plugin_id=plugin_id,
            plugin_version="1.0.0",
            instance_id=f"{plugin_id}-instance",
            providers=providers,
        )

    def expose_feed(self, *, handler: Callable[[dict[str, Any]], Any]) -> str:
        provider_context = self.make_context("provider")
        return provider_context.capabilities.expose(
            SdkCapabilityDefinition(
                kind="generic",
                name="pr-feed",
                version="2.0.0",
                description="PR feed",
            ),
            handler,
        )

    def decide(self, request_id: str, *, granted: bool) -> Any:
        """The human decision through the administration surface (05-03
        task 3): the same call the CoreAdminApi endpoint makes."""
        return self.requests.decide(request_id, granted=granted, decided_by=_DECIDED_BY)

    def audit_actions(self) -> list[str]:
        return [entry.action for entry in self.permissions.audit.query()]


@pytest.fixture(name="access_stack")
async def _access_stack(tmp_path: Path):
    stack = AccessRequestProxyStack(tmp_path / "home")
    await stack.start()
    try:
        yield stack
    finally:
        await stack.aclose()


# --- 1. The complete §8 scenario ---------------------------------------------


async def test_full_flow_request_grant_invoke_revoke(access_stack: AccessRequestProxyStack):
    ref = access_stack.expose_feed(handler=lambda payload: {"prs": []})
    consumer = access_stack.make_context("consumer")

    # 1. Discovery: the capability is visible but not authorized (wall of
    #    glass, arch. 11 §7) — that is how the plugin builds its request.
    descriptions = {row.ref: row for row in consumer.capabilities.discover()}
    assert descriptions[ref].authorization_state is AuthorizationState.NOT_AUTHORIZED

    # 2. The non-blocking request is persisted and returned immediately.
    request = consumer.capabilities.request_access(ref, "Needs the PR feed for digests")
    assert request.state == "pending"
    assert request.capability == ref

    # 3. Degraded mode: still no grant — the invocation is refused (the
    #    request never shortcuts the authorization, PERM-001).
    with pytest.raises(PermissionDenied):
        consumer.capabilities.invoke(ref, {"page": 1})
    assert consumer.capabilities.is_authorized(ref) is False
    descriptions = {row.ref: row for row in consumer.capabilities.discover()}
    assert descriptions[ref].authorization_state is AuthorizationState.PENDING_REQUEST

    # 4. The human grants the request through the administration.
    decided = access_stack.decide(request.request_id, granted=True)
    assert decided.state is AccessRequestState.GRANTED
    assert decided.decided_by == _DECIDED_BY
    assert decided.grant_id is not None

    # 5. The authorization is re-evaluated at every step: the invocation
    #    now succeeds without any restart nor invalidation.
    assert consumer.capabilities.is_authorized(ref) is True
    result = consumer.capabilities.invoke(ref, {"page": 1})
    assert result == {"prs": []}

    # 6. Revocation (PERM-005): the very next invocation is refused and the
    #    plugin falls back to its degraded mode cleanly.
    access_stack.permissions.authorization.revoke(decided.grant_id)
    with pytest.raises(PermissionDenied):
        consumer.capabilities.invoke(ref, {"page": 2})
    assert consumer.capabilities.is_authorized(ref) is False

    # 7. The plugin sees its own grants through ctx.permissions (SDK-004):
    #    the revoked grant is consultable, nothing disappeared (CUI-801).
    grants = consumer.permissions.my_grants()
    assert [g.state for g in grants] == ["revoked"]
    assert grants[0].grant_id == decided.grant_id


# --- 2. Non-blocking (CAP-003) ------------------------------------------------


async def test_request_is_non_blocking_and_degraded_mode_keeps_running(
    access_stack: AccessRequestProxyStack,
):
    ref = access_stack.expose_feed(handler=lambda payload: {"prs": []})
    consumer = access_stack.make_context("consumer")

    request = consumer.capabilities.request_access(ref, "reason")
    # The call returned a persisted pending request; no decision exists
    # yet, and the plugin keeps running degraded: every invocation stays
    # refused until a human decides (CAP-004, PERM-002).
    assert access_stack.requests.get(request.request_id).state is AccessRequestState.PENDING
    with pytest.raises(PermissionDenied):
        consumer.capabilities.invoke(ref, {"page": 1})

    # A second request on the same pair refreshes the pending reason
    # instead of duplicating it (documented policy of requests.py).
    refreshed = consumer.capabilities.request_access(ref, "Sharper reason")
    assert refreshed.request_id == request.request_id
    assert access_stack.requests.get(request.request_id).reason == "Sharper reason"
    # Let the bus drain task deliver the publications (async subscribers).
    await asyncio.sleep(0.05)
    assert len(access_stack.request_created_events) == 1


# --- 3. Discovery states -------------------------------------------------------


async def test_discovery_states_not_authorized_pending_authorized_rejected(
    access_stack: AccessRequestProxyStack,
):
    ref = access_stack.expose_feed(handler=lambda payload: {"prs": []})
    consumer = access_stack.make_context("consumer")

    def state() -> AuthorizationState:
        rows = {row.ref: row for row in consumer.capabilities.discover()}
        return rows[ref].authorization_state

    assert state() is AuthorizationState.NOT_AUTHORIZED
    request = consumer.capabilities.request_access(ref, "reason")
    assert state() is AuthorizationState.PENDING_REQUEST

    decided = access_stack.decide(request.request_id, granted=True)
    assert state() is AuthorizationState.AUTHORIZED

    access_stack.permissions.authorization.revoke(decided.grant_id)
    assert state() is AuthorizationState.NOT_AUTHORIZED

    # A new request, rejected this time: the refusal is a consultable
    # state, never a removal (CUI-804).
    second = consumer.capabilities.request_access(ref, "Second try")
    access_stack.decide(second.request_id, granted=False)
    assert access_stack.requests.get(second.request_id).state is AccessRequestState.REJECTED
    assert state() is AuthorizationState.REJECTED
    assert consumer.capabilities.is_authorized(ref) is False


# --- 4. Failure cases -----------------------------------------------------------


async def test_unknown_capability_is_a_typed_error_never_a_request(
    access_stack: AccessRequestProxyStack,
):
    access_stack.expose_feed(handler=lambda payload: {"prs": []})
    consumer = access_stack.make_context("consumer")
    with pytest.raises(CapabilityNotFound):
        consumer.capabilities.request_access("generic:ghost:ghost@1", "reason")
    assert access_stack.requests.list() == []
    with pytest.raises(CapabilityNotFound):
        consumer.capabilities.request_access("not-even-a-ref", "reason")


async def test_double_decision_is_explicitly_refused(access_stack: AccessRequestProxyStack):
    ref = access_stack.expose_feed(handler=lambda payload: {"prs": []})
    consumer = access_stack.make_context("consumer")
    request = consumer.capabilities.request_access(ref, "reason")

    access_stack.decide(request.request_id, granted=True)
    with pytest.raises(AccessRequestStateError, match="final"):
        access_stack.decide(request.request_id, granted=False)


async def test_decision_of_an_unknown_request_is_a_typed_error(
    access_stack: AccessRequestProxyStack,
):
    with pytest.raises(AccessRequestNotFoundError):
        access_stack.decide("req-does-not-exist", granted=True)


# --- 5. Audit --------------------------------------------------------------------


async def test_creation_grant_and_rejection_are_audited_consultations_are_not(
    access_stack: AccessRequestProxyStack,
):
    ref = access_stack.expose_feed(handler=lambda payload: {"prs": []})
    consumer = access_stack.make_context("consumer")

    request = consumer.capabilities.request_access(ref, "reason")
    created_actions = [
        action
        for action in access_stack.audit_actions()
        if action == AuditAction.ACCESS_REQUEST_CREATED.value
    ]
    assert len(created_actions) == 1

    # Consultations create nothing: discover + is_authorized + my_grants
    # leave the audit trail untouched (a consultation is not an access
    # attempt, arch. 12 §7).
    audit_len = len(access_stack.permissions.audit.query())
    consumer.capabilities.discover()
    consumer.capabilities.is_authorized(ref)
    consumer.permissions.my_grants()
    consumer.permissions.is_authorized(ref)
    assert len(access_stack.permissions.audit.query()) == audit_len

    decided = access_stack.decide(request.request_id, granted=True)
    actions = access_stack.audit_actions()
    assert AuditAction.ACCESS_REQUEST_GRANTED.value in actions
    assert AuditAction.GRANT_CREATED.value in actions  # the grant itself

    access_stack.permissions.authorization.revoke(decided.grant_id)
    second = consumer.capabilities.request_access(ref, "Second try")
    access_stack.decide(second.request_id, granted=False)
    actions = access_stack.audit_actions()
    assert AuditAction.ACCESS_REQUEST_REJECTED.value in actions


# --- 6. Notification (degraded variant of task 4) ----------------------------------


async def test_plugin_notified_of_request_and_decision_events(
    access_stack: AccessRequestProxyStack,
):
    ref = access_stack.expose_feed(handler=lambda payload: {"prs": []})
    consumer = access_stack.make_context("consumer")

    request = consumer.capabilities.request_access(ref, "reason")
    decided = access_stack.decide(request.request_id, granted=True)

    # A second capability (same provider, same consumer) follows the
    # rejection path.
    access_stack.permissions.capabilities.register(
        provider_id="provider",
        definition=CoreCapabilityDefinition(
            kind="generic", name="digest", version="1.0.0", description="Digests"
        ),
    )
    other_ref = "generic:provider:digest@1"
    second = consumer.capabilities.request_access(other_ref, "Digests too")
    access_stack.decide(second.request_id, granted=False)

    # Let the bus drain task deliver the publications (async subscribers).
    await asyncio.sleep(0.05)

    assert [e["capability"] for e in access_stack.request_created_events] == [ref, other_ref]
    assert access_stack.request_created_events[0]["consumer"] == f"plugin:{consumer.plugin_id}"
    decided_events = access_stack.request_decided_events
    assert [e["decision"] for e in decided_events] == ["granted", "rejected"]
    assert decided_events[0]["request_id"] == request.request_id
    assert decided_events[0]["decided_by"] == _DECIDED_BY
    assert decided_events[0]["grant_id"] == decided.grant_id
    assert decided_events[1]["grant_id"] is None
    # The grant itself is published (the plugin is notified of the
    # authorization change through core.grant.changed too).
    assert any(e["capability"] == ref for e in access_stack.grant_changed_events)


# --- 7. No SDK mutation (SDK-004) ----------------------------------------------------


async def test_sdk_surfaces_cannot_mutate_permissions(access_stack: AccessRequestProxyStack):
    ref = access_stack.expose_feed(handler=lambda payload: {"prs": []})
    consumer = access_stack.make_context("consumer")

    # No mutation method exists on the consultation surface.
    for surface in (consumer.capabilities, consumer.permissions):
        for forbidden in ("grant", "revoke", "create_grant", "suspend", "delete_grant"):
            assert not hasattr(surface, forbidden)

    # The only path to a grant is the human decision (PERM-002).
    request = consumer.capabilities.request_access(ref, "reason")
    grants_before = list(
        access_stack.permissions.authorization.list(consumer=f"plugin:{consumer.plugin_id}")
    )
    assert grants_before == []
    access_stack.decide(request.request_id, granted=True)
    grants_after = access_stack.permissions.authorization.list(
        consumer=f"plugin:{consumer.plugin_id}"
    )
    assert len(grants_after) == 1
    assert grants_after[0].granted_by == _DECIDED_BY
