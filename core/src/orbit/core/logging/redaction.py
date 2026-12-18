"""Sensitive-data redaction — last line of defense before any write
(SEC-004, arch. 17 §4/§9: secrets are never logged in clear).

Two complementary mechanisms, both applied by the log formatters (file and
console) and by the structured-error rendering:

1. **Sensitive keys** (``password``, ``token``, ``secret``, ``authorization``,
   extensible): a value carried under such a key is replaced by
   :data:`REDACTED`, whatever its actual value.
2. **Registered secret values**: components that handle a secret (tokens,
   keyring material — the actual producers arrive in later prompts) register
   its value via :func:`register_secret`; every occurrence of that value —
   under any key or inside a log message — is masked.

The shared redactor (:data:`SHARED_REDACTOR`) is process-wide by design:
the formatters are a global last line of defense, so the registry must be
global too. It is deliberately simple (exact substring matching, no heuristics
that could produce false confidence) and is **not** a substitute for not
logging secrets in the first place.

Note (arch. 12 §7): redaction concerns diagnostic logs and error payloads.
It is **not** an audit mechanism and knows nothing about the AuditLog.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

__all__ = [
    "DEFAULT_SENSITIVE_KEYS",
    "REDACTED",
    "SHARED_REDACTOR",
    "Redactor",
    "add_sensitive_key",
    "mask_text",
    "mask_value",
    "register_secret",
]

#: Marker written in place of any redacted value (SEC-004).
REDACTED: str = "[REDACTED]"

#: Default sensitive key names (prompt 01-05 §5.7: ``password``, ``token``,
#: ``secret``, ``authorization`` plus close variants; extensible at runtime).
DEFAULT_SENSITIVE_KEYS: tuple[str, ...] = (
    "password",
    "passwd",
    "token",
    "secret",
    "authorization",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "client_secret",
    "private_key",
    "credential",
    "credentials",
    "cookie",
    "set_cookie",
)

_UNREDACTABLE = (bool, int, float)


class Redactor:
    """Masking engine: sensitive keys + registered secret values."""

    def __init__(
        self,
        *,
        extra_sensitive_keys: Sequence[str] = (),
        secret_values: Sequence[str] = (),
    ) -> None:
        self._keys: set[str] = {key.lower() for key in DEFAULT_SENSITIVE_KEYS}
        self._keys.update(key.lower() for key in extra_sensitive_keys)
        self._secrets: list[str] = [value for value in secret_values if value]

    # --- Registry -----------------------------------------------------------

    @property
    def sensitive_keys(self) -> frozenset[str]:
        """Current sensitive key names (lower-cased)."""
        return frozenset(self._keys)

    def add_sensitive_key(self, name: str) -> None:
        """Extend the sensitive-key list (prompt 01-05 §5.7: « liste extensible »).

        Matching is case-insensitive; keys such as ``authToken`` and
        ``AUTH_TOKEN`` are normalised to ``authtoken``.
        """
        name = name.strip().lower()
        if not name:
            msg = "A sensitive key name must not be empty"
            raise ValueError(msg)
        self._keys.add(name)

    def register_secret(self, value: str) -> None:
        """Register a secret **value** to be masked wherever it appears.

        Empty values are ignored (masking an empty string would redact
        everything); the value is masked as an exact substring.
        """
        if not value:
            return
        if value not in self._secrets:
            self._secrets.append(value)

    # --- Masking ------------------------------------------------------------

    def is_sensitive_key(self, name: str) -> bool:
        """Return whether ``name`` (any case) is a sensitive key."""
        return name.lower() in self._keys

    def mask_text(self, text: str) -> str:
        """Mask every registered secret value occurring in ``text``."""
        result = text
        for secret in self._secrets:
            if secret in result:
                result = result.replace(secret, REDACTED)
        return result

    def mask_value(self, key: str, value: Any) -> Any:
        """Mask ``value`` according to its key and its content (recursive)."""
        if isinstance(value, Mapping):
            return {
                str(inner_key): self.mask_value(str(inner_key), inner_value)
                for inner_key, inner_value in value.items()
            }
        if isinstance(value, (list, tuple)):
            masked_items = [self.mask_value(key, item) for item in value]
            return type(value)(masked_items) if isinstance(value, tuple) else masked_items
        if self.is_sensitive_key(key) and not isinstance(value, _UNREDACTABLE):
            # Numbers/booleans under a sensitive name are structural (counts,
            # flags), not secrets; everything else is masked wholesale.
            if value is not None:
                return REDACTED
            return None
        if isinstance(value, str):
            return self.mask_text(value)
        return value


#: Process-wide redactor used by the log formatters and the structured-error
#: rendering (see module docstring).
SHARED_REDACTOR = Redactor()


def add_sensitive_key(name: str) -> None:
    """Register an additional sensitive key on the shared redactor."""
    SHARED_REDACTOR.add_sensitive_key(name)


def register_secret(value: str) -> None:
    """Register a secret value on the shared redactor."""
    SHARED_REDACTOR.register_secret(value)


def mask_text(text: str) -> str:
    """Mask registered secret values in ``text`` (shared redactor)."""
    return SHARED_REDACTOR.mask_text(text)


def mask_value(key: str, value: Any) -> Any:
    """Mask ``value`` by key/content (shared redactor)."""
    return SHARED_REDACTOR.mask_value(key, value)
