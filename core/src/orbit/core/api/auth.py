"""Local loopback authentication of the Core admin API (prompt 04-04).

Minimal version of the OQ-05 decision (DEC-V23): a **local token** generated
by the Core, required by the UI. Refusal by default (API-AUTH-001): every
request that does not carry the token is unauthenticated — v1 has no named
API keys and no OAuth (they arrive with phases 05/07, DEC-V23).

Token lifecycle:

- generated with :func:`secrets.token_urlsafe` at the Core's **first launch**
  and persisted at ``<orbit-home>/state/loopback-token`` (file mode ``0600``
  on POSIX) so the local UI and desktop shell can read it across restarts;
- an unreadable or corrupted token file is an explicit startup error (the
  token is the single authentication factor of the admin API — serving the
  API without it would silently disable authentication).

Transport: ``Authorization: Bearer <token>`` on HTTP routes; the WebSocket
route also accepts ``?token=<token>`` (browsers cannot set custom headers on
a WebSocket handshake).

Every authentication decision is journalised (principal, route, decision —
arch. 12 §7) at the INFO level for refusals and DEBUG for acceptances; the
append-only AuditLog of refusals arrives in phase 05.
"""

from __future__ import annotations

import contextlib
import logging
import os
import secrets
import stat
from pathlib import Path

from fastapi import Request, WebSocket

logger = logging.getLogger("orbit.core.api.auth")

#: Directory (relative to the Orbit home) holding the loopback token file.
STATE_DIR_NAME = "state"

#: Name of the loopback token file inside the state directory.
TOKEN_FILE_NAME = "loopback-token"

#: HTTP scheme of the ``Authorization`` header (RFC 6750 bearer tokens).
BEARER_SCHEME = "bearer"

#: Query parameter accepted on the WebSocket handshake (browsers cannot set
#: custom headers there).
WS_TOKEN_QUERY_PARAM = "token"

#: Principal attributed to the local UI in v1 (UI-DEC-V10: no login screen,
#: actions attributed to the ``user`` principal).
LOCAL_PRINCIPAL = "user"


class LoopbackTokenError(RuntimeError):
    """The loopback token file cannot be created or read (blocking failure)."""


class LoopbackTokenStore:
    """Creates, persists and verifies the local loopback token (DEC-V23).

    The store is the single owner of the token material: routes never read
    the file themselves and never log the token value (SEC-004).
    """

    def __init__(self, home: Path) -> None:
        self._token_path = home / STATE_DIR_NAME / TOKEN_FILE_NAME
        self._token: str | None = None

    @property
    def token_path(self) -> Path:
        """Location of the persisted token file (for the UI dev tooling)."""
        return self._token_path

    def resolve(self) -> str:
        """Return the token, generating and persisting it on first launch.

        Returns:
            The loopback token (never logged).

        Raises:
            LoopbackTokenError: If the file cannot be created or read — a
                blocking startup failure (see module docstring).
        """
        if self._token is not None:
            return self._token
        try:
            self._token_path.parent.mkdir(parents=True, exist_ok=True)
            if self._token_path.exists():
                token = self._token_path.read_text(encoding="utf-8").strip()
            else:
                token = secrets.token_urlsafe(32)
                self._write_private(token)
        except OSError as error:
            msg = f"Cannot access the loopback token file {self._token_path}: {error}"
            raise LoopbackTokenError(msg) from error
        if not token:
            msg = f"The loopback token file {self._token_path} is empty"
            raise LoopbackTokenError(msg)
        self._token = token
        logger.info(
            "Loopback token ready at %s (generated on first launch, DEC-V23)", self._token_path
        )
        return self._token

    def _write_private(self, token: str) -> None:
        """Write the token with owner-only permissions (best-effort on OSes
        that do not support POSIX modes)."""
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        descriptor = os.open(self._token_path, flags, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(token + "\n")
        if os.name == "posix":
            with contextlib.suppress(OSError):
                os.chmod(self._token_path, stat.S_IRUSR | stat.S_IWUSR)

    def verify(self, candidate: str | None) -> bool:
        """Constant-time comparison of ``candidate`` against the token."""
        if not candidate:
            return False
        return secrets.compare_digest(candidate, self.resolve())


def bearer_token_from_request(request: Request) -> str | None:
    """Extract the bearer token from the ``Authorization`` header, if any."""
    header = request.headers.get("authorization")
    if not header:
        return None
    scheme, _, value = header.partition(" ")
    if scheme.lower() != BEARER_SCHEME or not value.strip():
        return None
    return value.strip()


def token_from_websocket(websocket: WebSocket) -> str | None:
    """Token of a WebSocket handshake: header first, then ``?token=``."""
    header = websocket.headers.get("authorization")
    if header:
        scheme, _, value = header.partition(" ")
        if scheme.lower() == BEARER_SCHEME and value.strip():
            return value.strip()
    return websocket.query_params.get(WS_TOKEN_QUERY_PARAM)
