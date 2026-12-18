"""The ``ctx.secrets`` bridge (prompt 08-02, hardened by 11-01; arch. 07
§3.2, arch. 15 §5/§6).

Secrets are **never** part of the manifest or of the configuration
(CFG-003): a plugin stores opaque values through this surface and the Core
keeps them encrypted at rest in the plugin's own data space (OQ-07/DEC-V25:
OS keyring when available, Core-encrypted files otherwise). The values are
read back on demand and handed to an external service only through an
explicit environment mapping (``McpServerSpec.env``, arch. 13 §4).

The surface is deliberately minimal (set/get/delete) and stays stable across
backend changes: the Core may move from keyring to encrypted files without
any plugin change. Prompt 11-01 adds :meth:`SecretsAccess.get_secret`, which
returns a :class:`SecretValue` — a dedicated type whose textual
representation is masked by default (SEC-004): a value accidentally logged or
formatted never appears in clear. The historic ``get`` keeps returning a
plain string for backward compatibility.

No value is ever logged or audited by this proxy; the Core-side provider
audits the access by name only (PERM-007).
"""

from __future__ import annotations

import hmac
import re
from typing import TYPE_CHECKING

from orbit.sdk._state import ContextState
from orbit.sdk.errors import CapabilityUnavailable, ValidationFailed

if TYPE_CHECKING:
    from orbit.sdk._host import SecretsProvider

__all__ = ["SECRETS_VERSION", "SecretValue", "SecretsAccess"]

#: Version of the ``ctx.secrets`` contract surface (SDK-005).
SECRETS_VERSION = "1.1.0"

#: Marker written by the masked representations (same wording as the Core).
MASKED: str = "[REDACTED]"

_SECRET_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _validate_name(name: str) -> str:
    if not isinstance(name, str) or not _SECRET_NAME_RE.fullmatch(name):
        msg = (
            "A secret name must start with a letter or digit and contain only "
            "letters, digits, dots, dashes or underscores"
        )
        raise ValidationFailed(msg)
    return name


class SecretValue:
    """An opaque secret value with a masked-by-default representation.

    ``str()``/``repr()``/f-strings never reveal the value (SEC-004): only
    the explicit :meth:`reveal` does, at the point where the plugin hands
    it to its intended consumer. Equality is constant-time and never
    coerces to a plain string.
    """

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not isinstance(value, str):
            msg = "A secret value must be a string"
            raise ValidationFailed(msg)
        self._value = value

    def reveal(self) -> str:
        """Return the clear value — call it only at the use point."""
        return self._value

    def __str__(self) -> str:
        return MASKED

    def __repr__(self) -> str:
        return f"SecretValue({MASKED})"

    def __format__(self, format_spec: str) -> str:
        return format(MASKED, format_spec)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, SecretValue):
            return hmac.compare_digest(self._value, other._value)
        return NotImplemented

    def __hash__(self) -> int:
        # Hashing the masked marker keeps the value out of hash-derived
        # side channels while remaining consistent with __eq__.
        return hash(MASKED)

    def __bool__(self) -> bool:
        return bool(self._value)


class SecretsAccess:
    """The SDK proxy of the encrypted secret store (SDK-001/002)."""

    __slots__ = ("_provider", "_state")

    def __init__(self, state: ContextState, provider: SecretsProvider | None) -> None:
        self._state = state
        self._provider = provider

    def _require_provider(self) -> SecretsProvider:
        self._state.require_alive()
        if self._provider is None:
            raise CapabilityUnavailable("The secrets service is not wired in this deployment")
        return self._provider

    def set(self, name: str, value: str) -> None:
        """Store (or replace) one secret, encrypted at rest.

        Args:
            name: Stable secret name (``github_token``...).
            value: The secret value; it is never returned by the Core logs.
        """
        provider = self._require_provider()
        if not isinstance(value, str):
            raise ValidationFailed("A secret value must be a string")
        provider.set(self._state.identity.plugin_id, _validate_name(name), value)

    def get(self, name: str, default: str | None = None) -> str | None:
        """Read one secret, ``default`` when it does not exist."""
        provider = self._require_provider()
        value = provider.get(self._state.identity.plugin_id, _validate_name(name))
        return default if value is None else value

    def get_secret(self, name: str) -> SecretValue | None:
        """Read one secret as a masked-by-default :class:`SecretValue`.

        ``None`` when the secret does not exist. Prefer this over
        :meth:`get` whenever the value may end up in a log, an exception or
        an error payload: the dedicated type is masked at the source.
        """
        provider = self._require_provider()
        value = provider.get(self._state.identity.plugin_id, _validate_name(name))
        return None if value is None else SecretValue(value)

    def delete(self, name: str) -> bool:
        """Delete one secret; ``True`` when it existed."""
        provider = self._require_provider()
        return provider.delete(self._state.identity.plugin_id, _validate_name(name))
