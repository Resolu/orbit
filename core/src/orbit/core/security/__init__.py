"""Core security primitives (prompt 11-01).

The identity of a plugin activation is emitted by the Core, never declared
by the plugin (DEC-P08, PERM-004, SDK-001): this package carries the
per-activation identity token registry. Secret storage lives in
:mod:`orbit.core.secrets`; the append-only audit journal in
:mod:`orbit.core.permissions.audit`.
"""

from __future__ import annotations

from orbit.core.security.identity import IdentityClaim, IdentityTokenRegistry

__all__ = ["IdentityClaim", "IdentityTokenRegistry"]
