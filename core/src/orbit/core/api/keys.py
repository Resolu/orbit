"""Named external API keys of the Core API (prompt 07-02, OQ-05/DEC-V23).

This module owns the **external** half of the OQ-05 authentication mechanism:
revocable named API keys for non-loopback consumers. The local loopback token
(:mod:`orbit.core.api.auth`) stays the credential of the local UI, so the two
authentication factors are deliberately distinct:

- the **local token** identifies the in-process/loopback ``user`` principal and
  is refused from any non-loopback client (it must never bypass the grants);
- a **named API key** identifies one ``http-client:<name>`` principal, a
  consumer like any other in the AuthorizationRegistry (arch. 12 §1).

Security posture (arch. 17 §4, SEC-004):

- a key is generated with :func:`secrets.token_urlsafe` and revealed **once**,
  at creation; only its one-way SHA-256 digest is persisted — no clear value
  ever reaches the configuration, the logs or an API response;
- a key is bound to exactly one name and therefore to exactly one principal
  (``http-client:<name>``); authentication and authorization stay two distinct
  steps (a valid key is never a right, API-AUTH-001);
- revocation is a **state** (``revoked_at``), never a row deletion: the history
  and the audit entries remain consultable (prompt 07-02 §12) and the next
  request fails as ``UNAUTHENTICATED`` with no propagation delay.

Storage is the internal Core database (CORE-003, migration 7 of
:mod:`orbit.core.storage.core_db`). It is intentionally **provisional** until
prompt 11-01 delivers the encrypted secret store: because the verifier is
one-way, a database dump still cannot be replayed as a usable key. The report
of 07-02 flags the migration to the future SecretStore.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from orbit.core.api.auth import LOCAL_PRINCIPAL
from orbit.core.permissions.errors import PermissionLayerError
from orbit.core.storage.manager import StorageManager

__all__ = [
    "API_KEY_PREFIX",
    "EXTERNAL_PRINCIPAL_PREFIX",
    "ApiKey",
    "ApiKeyNameError",
    "ApiKeyNotFoundError",
    "ApiKeyStore",
    "DuplicateApiKeyNameError",
    "external_principal",
    "hash_api_key",
    "is_external_principal",
]

logger = logging.getLogger("orbit.core.api.keys")

#: Prefix of a freshly created secret (helps secret scanners and the user
#: recognise a credential; the prefix is not a security control).
API_KEY_PREFIX = "orbit_"

#: Prefix of every external principal (arch. 12 §1: ``http-client:<name>``).
EXTERNAL_PRINCIPAL_PREFIX = "http-client:"

#: Name grammar of a key: 1-64 characters, letters/digits/``._-``. The name is
#: part of the principal, so it stays readable and stable.
_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

_TABLE = "api_keys"
_COLUMNS = "key_id, name, principal, created_at, created_by, last_used_at, revoked_at, revoked_by"


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def hash_api_key(secret: str) -> str:
    """Return the one-way digest persisted for ``secret``.

    Keys are generated with high entropy (``token_urlsafe(32)``), so a plain
    SHA-256 digest is sufficient and lets the verifier be indexed; the digest
    can never be turned back into a usable key.
    """
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def external_principal(name: str) -> str:
    """The principal attributed to the named key ``name``."""
    return f"{EXTERNAL_PRINCIPAL_PREFIX}{name}"


def is_external_principal(principal: str) -> bool:
    """Whether ``principal`` is an external ``http-client:<name>`` identity."""
    return principal.startswith(EXTERNAL_PRINCIPAL_PREFIX) and len(principal) > len(
        EXTERNAL_PRINCIPAL_PREFIX
    )


@dataclass(frozen=True, slots=True)
class ApiKey:
    """One named key as consulted by the administration (never the secret)."""

    key_id: str
    name: str
    principal: str
    created_at: str
    created_by: str
    last_used_at: str | None = None
    revoked_at: str | None = None
    revoked_by: str | None = None

    @property
    def state(self) -> str:
        """``active`` or ``revoked`` (the projection state)."""
        return "revoked" if self.revoked_at else "active"


class ApiKeyNameError(ValueError):
    """The requested key name does not follow the documented grammar."""


class ApiKeyNotFoundError(LookupError):
    """No key carries the requested identifier."""


class DuplicateApiKeyNameError(RuntimeError):
    """An active key already carries the requested name."""


class ApiKeyStore:
    """Create, list, revoke and verify the named external API keys.

    The store is the **single** owner of the key material: routes never read
    or log the secret, and the list projection never selects the digest.
    """

    def __init__(self, storage: StorageManager) -> None:
        self._storage = storage

    # ----------------------------------------------------------- creation ---

    def create(self, name: str, *, created_by: str = LOCAL_PRINCIPAL) -> tuple[ApiKey, str]:
        """Create one named key and return ``(metadata, secret)``.

        The secret is returned **exactly once**; the caller must not persist
        it (the API response is the only place it is shown).

        Raises:
            ApiKeyNameError: The name is blank or malformed.
            DuplicateApiKeyNameError: An active key already carries the name.
            PermissionLayerError: The storage operation failed.
        """
        normalized = name.strip()
        if not _NAME_PATTERN.fullmatch(normalized):
            msg = (
                f"Invalid api key name {name!r}: expected 1-64 letters, digits, "
                "dots, underscores or dashes, starting with a letter or digit."
            )
            raise ApiKeyNameError(msg)
        secret = f"{API_KEY_PREFIX}{secrets.token_urlsafe(32)}"
        key_id = uuid.uuid4().hex
        principal = external_principal(normalized)
        created_at = _utc_now_iso()
        try:
            self._execute(
                f"INSERT INTO {_TABLE} "
                "(key_id, name, principal, secret_hash, created_at, created_by) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (key_id, normalized, principal, hash_api_key(secret), created_at, created_by),
            )
        except PermissionLayerError as error:
            # The partial unique index on the active name is the only
            # constraint a well-formed insert can violate.
            if not isinstance(error.__cause__, sqlite3.IntegrityError):
                raise
            msg = f"An active api key named {normalized!r} already exists."
            raise DuplicateApiKeyNameError(msg) from error
        return self.get(key_id), secret

    # ------------------------------------------------------------ queries ---

    def get(self, key_id: str) -> ApiKey:
        """Return one key (any state).

        Raises:
            ApiKeyNotFoundError: No key carries this identifier.
        """
        row = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE} WHERE key_id = ?", (key_id,)
        ).fetchone()
        if row is None:
            msg = f"Unknown api key {key_id!r}."
            raise ApiKeyNotFoundError(msg)
        return _row_to_key(row)

    def list_keys(self) -> list[ApiKey]:
        """Every key in every state, oldest first (revoked keys included)."""
        rows = self._execute(
            f"SELECT {_COLUMNS} FROM {_TABLE} ORDER BY created_at, key_id"
        ).fetchall()
        return [_row_to_key(row) for row in rows]

    # ---------------------------------------------------------- revocation ---

    def revoke(self, key_id: str, *, revoked_by: str = LOCAL_PRINCIPAL) -> ApiKey:
        """Revoke one key; the next request using it is ``UNAUTHENTICATED``.

        Revocation is idempotent and never deletes the row: a revoked key stays
        listable and its audit history remains consultable.

        Raises:
            ApiKeyNotFoundError: No key carries this identifier.
        """
        current = self.get(key_id)
        if current.revoked_at is not None:
            return current
        self._execute(
            f"UPDATE {_TABLE} SET revoked_at = ?, revoked_by = ? "
            "WHERE key_id = ? AND revoked_at IS NULL",
            (_utc_now_iso(), revoked_by, key_id),
        )
        return self.get(key_id)

    # ------------------------------------------------------- authentication ---

    def authenticate(self, secret: str | None) -> str | None:
        """Resolve an active key to its principal, or ``None``.

        A revoked or unknown key never resolves (refusal by default,
        API-AUTH-001). The successful verification records ``last_used_at``
        for the administration projection.
        """
        if not secret:
            return None
        digest = hash_api_key(secret)
        row = self._execute(
            f"SELECT key_id, principal FROM {_TABLE} WHERE secret_hash = ? AND revoked_at IS NULL",
            (digest,),
        ).fetchone()
        if row is None:
            return None
        key_id, principal = str(row[0]), str(row[1])
        self._execute(
            f"UPDATE {_TABLE} SET last_used_at = ? WHERE key_id = ?",
            (_utc_now_iso(), key_id),
        )
        return principal

    # ----------------------------------------------------------- internals ---

    def _execute(self, statement: str, params: tuple[object, ...] = ()) -> sqlite3.Cursor:
        """Run one statement on the Core database connection (CORE-003)."""
        connection = self._storage.core_database.connection()
        try:
            return connection.execute(statement, params)
        except sqlite3.Error as error:
            msg = f"ApiKeyStore storage operation failed: {error}"
            raise PermissionLayerError(msg) from error


def _row_to_key(row: sqlite3.Row | tuple[object, ...]) -> ApiKey:
    return ApiKey(
        key_id=str(row[0]),
        name=str(row[1]),
        principal=str(row[2]),
        created_at=str(row[3]),
        created_by=str(row[4]),
        last_used_at=str(row[5]) if row[5] is not None else None,
        revoked_at=str(row[6]) if row[6] is not None else None,
        revoked_by=str(row[7]) if row[7] is not None else None,
    )
