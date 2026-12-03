"""Permission layer of the Core (phase 05, prompt 05-01): the three
decoupled registers of the DEC-V13 model plus the append-only audit
journal.

- :mod:`orbit.core.permissions.refs` — ``CapabilityRef``, the canonical
  capability reference and its strict parser (arch. 11 §2);
- :mod:`orbit.core.permissions.capabilities` — :class:`CapabilityRegistry`,
  the inventory of the **active** capabilities ("what is exposed?");
- :mod:`orbit.core.permissions.authorization` —
  :class:`AuthorizationRegistry`, the persistent grants ("who may use
  what?");
- :mod:`orbit.core.permissions.audit` — :class:`AuditLog`, the append-only
  journal (PERM-007);
- :mod:`orbit.core.permissions.manager` — :class:`PermissionManager`, the
  authorization evaluation engine (prompt 05-02, arch. 03 §3/§4: refus par
  défaut, re-evaluated at every invocation, no cache);
- :mod:`orbit.core.permissions.quota`-related symbols — the encadrement
  quotas of the invocation pipeline (prompt 05-02, arch. 12 §8);
- :mod:`orbit.core.permissions.availability` — the wiring adapter driving
  the capability availability from the plugin state events (Pause/Resume,
  arch. 11 §6); the adapter is not one of the registries.

The registries **describe and store, they never judge**: the authorization
evaluation belongs to the PermissionManager (prompt 05-02). They depend on
the storage layer only (CORE-003).
"""

from __future__ import annotations

from orbit.core.permissions.audit import (
    AUDIT_RETENTION_AUTHORITY,
    AuditAction,
    AuditEntry,
    AuditLog,
)
from orbit.core.permissions.authorization import (
    GRANT_CHANGE_ACTIONS,
    AuthorizationRegistry,
    Grant,
    GrantRequest,
    GrantState,
)
from orbit.core.permissions.capabilities import (
    CapabilityDefinition,
    CapabilityRecord,
    CapabilityRegistry,
    CapabilityStatus,
)
from orbit.core.permissions.manager import (
    DecisionCause,
    PermissionDecision,
    PermissionManager,
    PermissionOptions,
)
from orbit.core.permissions.quotas import (
    QuotaEnforcer,
    QuotaOptions,
)
from orbit.core.permissions.refs import CAPABILITY_KINDS, CapabilityRef, parse_capability_ref

__all__ = [
    "AUDIT_RETENTION_AUTHORITY",
    "CAPABILITY_KINDS",
    "GRANT_CHANGE_ACTIONS",
    "AuditAction",
    "AuditEntry",
    "AuditLog",
    "AuthorizationRegistry",
    "CapabilityDefinition",
    "CapabilityRecord",
    "CapabilityRef",
    "CapabilityRegistry",
    "CapabilityStatus",
    "DecisionCause",
    "Grant",
    "GrantRequest",
    "GrantState",
    "PermissionDecision",
    "PermissionManager",
    "PermissionOptions",
    "QuotaEnforcer",
    "QuotaOptions",
    "parse_capability_ref",
]
