"""Unit tests of the SDK access-request and permissions surfaces
(prompt 05-03 tasks 2/5, arch. 07 §3.7/§3.9, arch. 11 §3/§4, CAP-003/005,
SDK-004, PERM-004).

The proxies are validated on their own contract: the verified identity is
stamped by the host (PERM-004 — no identity parameter), the access request
is non-blocking and persisted Core-side, the consultations create and
modify nothing, the destroyed context refuses everything (SDK-002) and the
unwired provider raises ``CapabilityUnavailable``.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from orbit.sdk._host import CapabilitiesProvider, PermissionsProvider
from orbit.sdk._state import ContextState, Identity
from orbit.sdk.capabilities import (
    AccessRequest,
    AuthorizationState,
    CapabilityAccess,
    CapabilityDescription,
)
from orbit.sdk.errors import (
    CapabilityNotFound,
    CapabilityUnavailable,
    PluginUnloadedError,
)
from orbit.sdk.permissions import GrantView, PermissionAccess

SDK_VERSION_TEST = "1.2.0"

_REF = "generic:pr-feed:pr-feed@2"
_REF_OTHER = "tool:ci-runner:build@1"


class FakeAccessRequestProvider(CapabilitiesProvider):
    """In-memory host provider for the discovery/request/consultation
    surface: exposes nothing, but serves discover/request_access/
    is_authorized the way the Core-side provider would."""

    def __init__(self) -> None:
        self.exposed: dict[str, Any] = {}
        self.withdrawn: list[str] = []
        self.capabilities: dict[str, dict[str, Any]] = {
            _REF: {
                "ref": _REF,
                "kind": "generic",
                "provider": "pr-feed",
                "name": "pr-feed",
                "major": 2,
                "version": "2.0.0",
                "description": "Paged pull-request feed.",
                "input_schema": {"type": "object"},
                "output_schema": {"type": "object"},
                "idempotent": True,
                "status": "available",
                "authorization_state": "not_authorized",
            },
            _REF_OTHER: {
                "ref": _REF_OTHER,
                "kind": "tool",
                "provider": "ci-runner",
                "name": "build",
                "major": 1,
                "version": "1.0.0",
                "description": "Run the build.",
                "input_schema": {},
                "output_schema": {},
                "idempotent": False,
                "status": "available",
                "authorization_state": "authorized",
            },
        }
        self.requests: list[dict[str, Any]] = []
        self.grants: set[tuple[str, str]] = set()
        self.call_log: list[tuple[str, str]] = []  # (operation, plugin_id)

    # -- exposure (unused here, part of the protocol) --

    def expose_capability(
        self,
        *,
        plugin_id: str,
        plugin_version: str,
        definition: Any,
        handler: Any,
    ) -> str:
        ref = f"{definition.kind}:{plugin_id}:{definition.name}@{definition.version.split('.')[0]}"
        self.exposed[ref] = (plugin_id, definition, handler)
        return ref

    def withdraw_capability(self, plugin_id: str, ref: str) -> None:
        self.withdrawn.append((plugin_id, ref))
        self.exposed.pop(ref, None)

    def invoke_capability(self, *, plugin_id: str, ref: str, payload: Any) -> dict[str, Any]:
        self.call_log.append(("invoke", plugin_id))
        return {"echo": payload}

    # -- prompt 05-03 surface --

    def discover_capabilities(
        self, *, plugin_id: str, kind: str | None = None
    ) -> list[dict[str, Any]]:
        self.call_log.append(("discover", plugin_id))
        rows = [
            {**row, "authorization_state": self._state_of(plugin_id, ref, row)}
            for ref, row in self.capabilities.items()
        ]
        rows.sort(key=lambda row: row["ref"])
        if kind is not None:
            rows = [row for row in rows if row["kind"] == kind]
        return rows

    def request_access(self, *, plugin_id: str, capability: str, reason: str) -> dict[str, Any]:
        self.call_log.append(("request_access", plugin_id))
        if capability not in self.capabilities:
            raise CapabilityNotFound(f"Unknown capability {capability!r}")
        row = {
            "request_id": f"req-{len(self.requests) + 1}",
            "capability": capability,
            "reason": reason,
            "state": "pending",
            "created_at": "2026-12-03T10:00:00+00:00",
        }
        self.requests.append(row)
        return dict(row)

    def is_authorized(self, *, plugin_id: str, capability: str) -> bool:
        self.call_log.append(("is_authorized", plugin_id))
        if capability == "not:even:a:ref@1":
            raise CapabilityNotFound("Malformed reference")
        return (plugin_id, capability) in {(pid, ref) for pid, ref in self.grants}

    # -- helpers of the double --

    def _state_of(self, plugin_id: str, ref: str, row: dict[str, Any]) -> str:
        if (plugin_id, ref) in self.grants:
            return AuthorizationState.AUTHORIZED
        if any(r["capability"] == ref for r in self.requests):
            return AuthorizationState.PENDING_REQUEST
        return str(row["authorization_state"])

    def grant(self, plugin_id: str, ref: str) -> None:
        """Simulate the human decision (the fake has no registry)."""
        self.grants.add((plugin_id, ref))


class FakePermissionsProvider(PermissionsProvider):
    def __init__(self) -> None:
        self.grants: dict[str, list[dict[str, Any]]] = {}
        self.call_log: list[tuple[str, str]] = []

    def my_grants(self, *, plugin_id: str) -> list[dict[str, Any]]:
        self.call_log.append(("my_grants", plugin_id))
        return list(self.grants.get(plugin_id, []))

    def is_authorized(self, *, plugin_id: str, capability: str) -> bool:
        self.call_log.append(("is_authorized", plugin_id))
        for row in self.grants.get(plugin_id, []):
            if row["capability"] == capability and row["state"] == "active":
                return True
        return False

    def request_access(self, *, plugin_id: str, capability: str, reason: str) -> dict[str, Any]:
        self.call_log.append(("request_access", plugin_id))
        return {
            "request_id": f"req-{len(self.call_log)}",
            "capability": capability,
            "reason": reason,
            "state": "pending",
            "created_at": "2026-12-03T10:00:00+00:00",
        }


def _state(*, invalidated: bool = False) -> ContextState:
    state = ContextState(
        Identity(
            plugin_id="ci-monitor",
            plugin_version="1.0.0",
            instance_id="inst-1",
            sdk_version=SDK_VERSION_TEST,
        )
    )
    state.initializing = False
    state.invalidated = invalidated
    return state


def _access(
    provider: FakeAccessRequestProvider | None = None,
) -> tuple[CapabilityAccess, FakeAccessRequestProvider, ContextState]:
    provider = provider if provider is not None else FakeAccessRequestProvider()
    return CapabilityAccess(_state(), provider), provider, _state()


class TestCapabilityAccessDiscovery:
    def test_discover_returns_descriptions_with_authorization_state(self) -> None:
        access, _provider, _state = _access()
        rows = access.discover()
        assert [r.ref for r in rows] == sorted([_REF, _REF_OTHER])  # CAP-001
        by_ref = {r.ref: r for r in rows}
        assert isinstance(by_ref[_REF], CapabilityDescription)
        assert by_ref[_REF].authorization_state is AuthorizationState.NOT_AUTHORIZED
        assert by_ref[_REF_OTHER].authorization_state is AuthorizationState.AUTHORIZED
        assert by_ref[_REF].idempotent is True  # CAP-002: the declared contract
        assert by_ref[_REF].description == "Paged pull-request feed."

    def test_discover_carries_the_verified_identity_no_parameter(self) -> None:
        access, provider, _state = _access()
        access.discover(kind="tool")
        # PERM-004: the identity is stamped by the proxy; the kind filter is
        # the only caller-controlled argument.
        assert provider.call_log == [("discover", "ci-monitor")]

    def test_discover_is_a_pure_consultation(self) -> None:
        access, provider, _state = _access()
        provider.requests.append(
            {
                "request_id": "req-1",
                "capability": _REF,
                "reason": "r",
                "state": "pending",
                "created_at": "2026-12-03T10:00:00+00:00",
            }
        )
        before = list(provider.requests)
        rows = access.discover()
        assert rows[0].authorization_state is AuthorizationState.PENDING_REQUEST
        assert provider.requests == before  # nothing created nor modified

    def test_discover_async_variant(self) -> None:
        access, _provider, _state = _access()
        rows = asyncio.run(access.discover_async())
        assert len(rows) == 2


class TestCapabilityAccessRequests:
    def test_request_access_persists_and_returns_pending(self) -> None:
        access, provider, _state = _access()
        request = access.request_access(_REF, "Needs the PR feed for digests")
        assert isinstance(request, AccessRequest)
        assert request.state == "pending"
        assert request.capability == _REF
        assert request.request_id == "req-1"
        assert provider.requests[-1]["reason"] == "Needs the PR feed for digests"

    def test_request_access_is_non_blocking_and_returns_immediately(self) -> None:
        # CAP-003: the call returns before any decision exists — the fake
        # never blocks, and the returned state is already readable.
        access, _provider, _state = _access()
        request = access.request_access(_REF, "reason")
        assert request.state == "pending"

    def test_unknown_capability_is_a_typed_error_never_a_request(self) -> None:
        access, provider, _state = _access()
        with pytest.raises(CapabilityNotFound):
            access.request_access("generic:ghost:ghost@1", "reason")
        assert provider.requests == []  # no pending request was persisted

    def test_request_access_async_variant(self) -> None:
        access, _provider, _state = _access()
        request = asyncio.run(access.request_access_async(_REF, "reason"))
        assert request.state == "pending"


class TestCapabilityAccessIsAuthorized:
    def test_is_authorized_reflects_the_grant_state(self) -> None:
        access, provider, _state = _access()
        assert access.is_authorized(_REF) is False
        provider.grant("ci-monitor", _REF)
        # CAP-005: the evaluation is re-run on every call — the answer
        # flips after the human decision without any cache or token.
        assert access.is_authorized(_REF) is True

    def test_is_authorized_is_a_pure_consultation(self) -> None:
        access, provider, _state = _access()
        requests_before = list(provider.requests)
        operations_before = list(provider.call_log)
        assert access.is_authorized(_REF) is False
        assert provider.requests == requests_before
        # The consultation itself touches nothing but its own call log.
        assert provider.call_log[len(operations_before) :] == [("is_authorized", "ci-monitor")]

    def test_is_authorized_malformed_reference_is_a_typed_error(self) -> None:
        access, _provider, _state = _access()
        with pytest.raises(CapabilityNotFound):
            access.is_authorized("not:even:a:ref@1")

    def test_is_authorized_async_variant(self) -> None:
        access, _provider, _state = _access()
        assert asyncio.run(access.is_authorized_async(_REF)) is False


class TestCapabilityAccessLifecycle:
    def test_destroyed_context_refuses_everything_sdk_002(self) -> None:
        broken = CapabilityAccess(_state(invalidated=True), FakeAccessRequestProvider())
        for call in (
            lambda: broken.discover(),
            lambda: broken.request_access(_REF, "reason"),
            lambda: broken.is_authorized(_REF),
        ):
            with pytest.raises(PluginUnloadedError):
                call()

    def test_unwired_provider_raises_capability_unavailable(self) -> None:
        access = CapabilityAccess(_state(), None)
        with pytest.raises(CapabilityUnavailable, match="not wired"):
            access.discover()
        with pytest.raises(CapabilityUnavailable, match="not wired"):
            access.request_access(_REF, "reason")
        with pytest.raises(CapabilityUnavailable, match="not wired"):
            access.is_authorized(_REF)


class TestPermissionAccess:
    def _permission(
        self,
        provider: FakePermissionsProvider | None = None,
    ) -> tuple[PermissionAccess, FakePermissionsProvider]:
        provider = provider if provider is not None else FakePermissionsProvider()
        return PermissionAccess(_state(), provider), provider

    def test_my_grants_returns_the_verified_caller_grants_only(self) -> None:
        access, provider = self._permission()
        provider.grants["ci-monitor"] = [
            {
                "grant_id": "g-1",
                "capability": _REF,
                "provider": "pr-feed",
                "state": "active",
                "granted_by": "user",
                "granted_at": "2026-12-03T10:05:00+00:00",
                "reason": "Approved",
                "scope": {},
            },
            {
                "grant_id": "g-2",
                "capability": _REF_OTHER,
                "provider": "ci-runner",
                "state": "revoked",
                "granted_by": "user",
                "granted_at": "2026-12-03T10:06:00+00:00",
                "reason": "",
                "scope": {},
            },
        ]
        grants = access.my_grants()
        assert [g.grant_id for g in grants] == ["g-1", "g-2"]
        assert isinstance(grants[0], GrantView)
        assert grants[1].state == "revoked"  # CUI-801: nothing disappears
        # PERM-004: the principal is the verified identity, no parameter.
        assert provider.call_log == [("my_grants", "ci-monitor")]

    def test_permissions_request_is_the_alias_of_request_access(self) -> None:
        access, provider = self._permission()
        request = access.request(_REF, "Same request through ctx.permissions")
        assert request.state == "pending"
        assert request.capability == _REF
        assert provider.call_log[-1] == ("request_access", "ci-monitor")

    def test_permissions_is_authorized_is_a_consultation(self) -> None:
        access, provider = self._permission()
        assert access.is_authorized(_REF) is False
        provider.grants["ci-monitor"] = [
            {
                "grant_id": "g-1",
                "capability": _REF,
                "provider": "pr-feed",
                "state": "active",
                "granted_by": "user",
                "granted_at": "2026-12-03T10:05:00+00:00",
                "reason": "Approved",
                "scope": {},
            }
        ]
        assert access.is_authorized(_REF) is True

    def test_sdk_004_no_mutation_method_exists(self) -> None:
        # The consultation surface exposes no create/revoke/self-attribution.
        access, _provider = self._permission()
        for forbidden in ("grant", "revoke", "create", "suspend", "delete"):
            assert not hasattr(access, forbidden)

    def test_destroyed_context_and_unwired_provider(self) -> None:
        broken = PermissionAccess(_state(invalidated=True), FakePermissionsProvider())
        with pytest.raises(PluginUnloadedError):
            broken.my_grants()
        unwired = PermissionAccess(_state(), None)
        with pytest.raises(CapabilityUnavailable, match="not wired"):
            unwired.my_grants()
        with pytest.raises(CapabilityUnavailable, match="not wired"):
            unwired.is_authorized(_REF)

    def test_async_variants(self) -> None:
        access, _provider = self._permission()
        assert asyncio.run(access.my_grants_async()) == []
        assert asyncio.run(access.is_authorized_async(_REF)) is False
        request = asyncio.run(access.request_async(_REF, "reason"))
        assert request.state == "pending"
