"""The ``ctx.permissions`` bridge (prompt 05-03 task 5, arch. 07 §3.9,
arch. 12 §6, SDK-004/DEC-V11).

A **consultation-only** surface: the plugin sees **its own** grants and may
ask whether it is authorized, but it can **never** mutate a permission —
no create, no revoke, no self-attribution (SDK-004, DEC-V11, PERM-002:
only a human decision, through the Core administration, creates a grant;
ARCH-004: discovery ≠ authorization). The surface is strictly read-side:

- ``my_grants`` — the grants of the calling plugin (the ``plugin:<id>``
  principal is the Core-verified identity, PERM-004: the call carries no
  identity parameter);
- ``is_authorized`` — a **point-in-time consultation** (CAP-005: never a
  token, never a cache of the decision; it creates and modifies nothing);
- ``request`` — the alias of ``ctx.capabilities.request_access`` (arch. 07
  §3.9): the same non-blocking, persisted request (CAP-003).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from orbit.sdk._guard import (
    DEFAULT_OPERATION_TIMEOUT_SECONDS,
    on_event_loop,
    run_guarded_async,
    run_guarded_sync,
)
from orbit.sdk._state import ContextState
from orbit.sdk.capabilities import AccessRequest
from orbit.sdk.errors import CapabilityUnavailable

if TYPE_CHECKING:
    from orbit.sdk._host import PermissionsProvider

__all__ = ["PERMISSIONS_VERSION", "GrantView", "PermissionAccess"]

#: Version of the ``ctx.permissions`` contract surface (SDK-005).
PERMISSIONS_VERSION = "1.0.0"


@dataclass(frozen=True, slots=True)
class GrantView:
    """One grant of the calling plugin (arch. 12 §1 shape, read-only view).

    Attributes:
        grant_id: Core-emitted grant identifier.
        capability: The granted canonical capability reference (the major
            version is part of the identity, COMPAT-003).
        provider: The provider identifier of the granted capability.
        state: ``active`` / ``suspended`` / ``revoked`` (arch. 12 §1).
        granted_by: The principal who took the human decision (PERM-002).
        granted_at: UTC ISO 8601 timestamp of the decision (TIME-001).
        reason: The rationale recorded with the decision (may be empty).
        scope: Optional constraints (ex. a rate limit) — informational.
    """

    grant_id: str
    capability: str
    provider: str
    state: str
    granted_by: str
    granted_at: str
    reason: str
    scope: dict[str, Any]


class PermissionAccess:
    """The SDK proxy for the caller's own authorization view (SDK-001/002,
    SDK-004: consultation, never mutation)."""

    __slots__ = ("_provider", "_state")

    def __init__(self, state: ContextState, provider: PermissionsProvider | None) -> None:
        self._state = state
        self._provider = provider

    def _require_provider(self) -> PermissionsProvider:
        self._state.require_alive()
        provider = self._provider
        if provider is None:
            raise CapabilityUnavailable("The permissions service is not wired in this deployment")
        return provider

    # -------------------------------------------------------- my_grants ---

    def my_grants(self, *, timeout: float | None = None) -> list[GrantView]:
        """The grants of the calling plugin (sync variant, arch. 07 §3.9:
        "ce qui m'est accordé").

        The principal is the **verified** identity of this context (the
        call carries no identity parameter, PERM-004). All the states are
        returned with their ``state`` field — a plugin in degraded mode
        reads its ``active`` grants; a suspended/revoked grant appears with
        its state (CUI-801: nothing disappears silently).

        Raises:
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityUnavailable: The permissions service is not wired.
            OperationTimeout: ``timeout`` elapsed.
        """
        provider = self._require_provider()
        state = self._state
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> list[dict[str, Any]]:
            return provider.my_grants(plugin_id=state.identity.plugin_id)

        if on_event_loop():
            rows = _call()
        else:
            rows = run_guarded_sync(_call, what="permissions.my_grants()", timeout=bound_timeout)
        return [_grant_from_mapping(row) for row in rows]

    async def my_grants_async(self, *, timeout: float | None = None) -> list[GrantView]:
        """Consultation off the loop (async variant, SDK-003, DEC-P02)."""
        provider = self._require_provider()
        state = self._state
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> list[dict[str, Any]]:
            return provider.my_grants(plugin_id=state.identity.plugin_id)

        rows = await run_guarded_async(_call, what="permissions.my_grants()", timeout=bound_timeout)
        return [_grant_from_mapping(row) for row in rows]

    # ----------------------------------------------------- is_authorized ---

    def is_authorized(self, capability: str, *, timeout: float | None = None) -> bool:
        """Point-in-time consultation (sync variant, CAP-005: never a
        token, never a cache — see
        :meth:`orbit.sdk.capabilities.CapabilityAccess.is_authorized`).
        Creates and modifies nothing.

        Raises:
            CapabilityNotFound: The reference is malformed.
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityUnavailable: The permissions service is not wired.
        """
        provider = self._require_provider()
        state = self._state
        ref = str(capability)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> bool:
            return provider.is_authorized(plugin_id=state.identity.plugin_id, capability=ref)

        if on_event_loop():
            return _call()
        return run_guarded_sync(
            _call, what=f"permissions.is_authorized({ref})", timeout=bound_timeout
        )

    async def is_authorized_async(self, capability: str, *, timeout: float | None = None) -> bool:
        """Consultation off the loop (async variant, SDK-003, DEC-P02)."""
        provider = self._require_provider()
        state = self._state
        ref = str(capability)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> bool:
            return provider.is_authorized(plugin_id=state.identity.plugin_id, capability=ref)

        return await run_guarded_async(
            _call, what=f"permissions.is_authorized({ref})", timeout=bound_timeout
        )

    # ----------------------------------------------------------- request ---

    def request(
        self,
        capability: str,
        reason: str,
        *,
        timeout: float | None = None,
    ) -> AccessRequest:
        """Request access — the alias of
        ``ctx.capabilities.request_access`` (arch. 07 §3.9): the same
        non-blocking, persisted request (CAP-003), never a grant (PERM-002).

        Raises:
            CapabilityNotFound: The capability is not active or the
                reference is malformed.
            PluginUnloadedError: The context is destroyed (SDK-002).
            CapabilityUnavailable: The permissions service is not wired.
        """
        provider = self._require_provider()
        state = self._state
        ref = str(capability)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> dict[str, Any]:
            return provider.request_access(
                plugin_id=state.identity.plugin_id, capability=ref, reason=reason
            )

        if on_event_loop():
            row = _call()
        else:
            row = run_guarded_sync(_call, what=f"permissions.request({ref})", timeout=bound_timeout)
        return AccessRequest(
            request_id=str(row["request_id"]),
            capability=str(row["capability"]),
            reason=str(row["reason"]),
            state=str(row["state"]),
            created_at=str(row["created_at"]),
        )

    async def request_async(
        self,
        capability: str,
        reason: str,
        *,
        timeout: float | None = None,
    ) -> AccessRequest:
        """Request off the loop (async variant, SDK-003, DEC-P02)."""
        provider = self._require_provider()
        state = self._state
        ref = str(capability)
        bound_timeout = timeout if timeout is not None else DEFAULT_OPERATION_TIMEOUT_SECONDS

        def _call() -> dict[str, Any]:
            return provider.request_access(
                plugin_id=state.identity.plugin_id, capability=ref, reason=reason
            )

        row = await run_guarded_async(
            _call, what=f"permissions.request({ref})", timeout=bound_timeout
        )
        return AccessRequest(
            request_id=str(row["request_id"]),
            capability=str(row["capability"]),
            reason=str(row["reason"]),
            state=str(row["state"]),
            created_at=str(row["created_at"]),
        )


def _grant_from_mapping(row: Any) -> GrantView:
    """Build the public view from the JSON-ready provider row."""
    return GrantView(
        grant_id=str(row["grant_id"]),
        capability=str(row["capability"]),
        provider=str(row["provider"]),
        state=str(row["state"]),
        granted_by=str(row["granted_by"]),
        granted_at=str(row["granted_at"]),
        reason=str(row.get("reason", "")),
        scope=dict(row.get("scope") or {}),
    )
