"""Typed errors of the permission layer (prompt 05-01).

These errors are **Core-internal** (they never cross the SDK boundary
directly): the proxies of the SDK host (prompt 03-01, arch. 03 §4) convert
them into the canonical SDK errors (:mod:`orbit.sdk.errors`) at the
boundary.
"""

from __future__ import annotations

__all__ = [
    "AccessRequestNotFoundError",
    "AccessRequestStateError",
    "AuditAccessError",
    "AuthorizationRegistryError",
    "CapabilityNotFoundError",
    "CapabilityRefError",
    "CapabilityRegistryError",
    "CapabilityUnavailableError",
    "DuplicateCapabilityError",
    "DuplicateGrantError",
    "GrantNotFoundError",
    "GrantStateError",
    "PermissionLayerError",
]


class PermissionLayerError(Exception):
    """Base class of the permission-layer errors (registries + audit)."""


class CapabilityRefError(PermissionLayerError, ValueError):
    """A capability reference does not satisfy the canonical format
    ``<kind>:<provider>:<name>@<major>`` (arch. 11 §2).

    A malformed reference is rejected, never silently normalised
    (prompt 05-01 task 1).
    """


class CapabilityRegistryError(PermissionLayerError):
    """Base class of the CapabilityRegistry errors."""


class DuplicateCapabilityError(CapabilityRegistryError):
    """The same capability reference is registered twice (double
    registration of the Initialize step, arch. 06 §3.1)."""


class CapabilityNotFoundError(CapabilityRegistryError, LookupError):
    """The capability is absent from the active inventory (never exposed,
    withdrawn by a Stop or the provider is uninstalled) — the caller sees
    the canonical SDK ``CapabilityNotFound``."""


class CapabilityUnavailableError(CapabilityRegistryError, LookupError):
    """The capability exists but is not invokable right now (provider
    paused/stopping, arch. 11 §6) — the caller sees the canonical SDK
    ``CapabilityUnavailable``."""


class AuthorizationRegistryError(PermissionLayerError):
    """Base class of the AuthorizationRegistry errors."""


class DuplicateGrantError(AuthorizationRegistryError):
    """An active or suspended grant already exists for the same
    (consumer, capability) pair — revoke it first."""


class GrantNotFoundError(AuthorizationRegistryError, LookupError):
    """The grant identifier does not exist."""


class GrantStateError(AuthorizationRegistryError):
    """The requested transition is illegal for the grant's current state
    (ex. restoring a grant that is not suspended, PERM-006)."""


class AccessRequestNotFoundError(AuthorizationRegistryError, LookupError):
    """The access-request identifier does not exist (prompt 05-03,
    arch. 11 §4)."""


class AccessRequestStateError(AuthorizationRegistryError):
    """A decision was attempted on an access request that is not
    ``pending`` anymore — an explicit rejection, never a silent no-op
    (prompt 05-03 §8 test 4: CUI-804 idempotence of the human decision)."""


class AuditAccessError(PermissionLayerError):
    """A mutation of the audit journal was attempted without the retention
    authority (PERM-007: the AuditLog is append-only; the only deletion
    path is the explicit, authority-gated retention command)."""
