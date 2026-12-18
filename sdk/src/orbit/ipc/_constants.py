"""Wire constants of ``orbit.ipc/1`` (private, imported before submodules)."""

from __future__ import annotations

PROTOCOL_ID: str = "orbit.ipc/1"
PROTOCOL_VERSION: int = 1

FAMILIES: tuple[str, ...] = (
    "lifecycle",
    "registry",
    "invoke",
    "sdk",
    "health",
    "log",
)

DEFAULT_REQUEST_TIMEOUT_MS: int = 5_000
MAX_TIMEOUT_MS: int = 60_000
MAX_PAYLOAD_BYTES: int = 1_048_576
