"""Default constants for the Orbit Core HTTP server and shutdown policy.

Single source of truth for the connection defaults until configuration
loading lands (prompt 01-04, DEC-P06). The values mirror the documented
defaults (architecture 15 §2.1: loopback host, port 8420) and will be
superseded by ``config/orbit.toml`` at that point; nothing else in the code
base may hardcode them.
"""

from __future__ import annotations

#: Default bind address of the single Core HTTP server (loopback, arch. 15 §2.1).
DEFAULT_HOST: str = "127.0.0.1"

#: Default port of the single Core HTTP server (arch. 15 §2.1).
DEFAULT_PORT: int = 8420

#: Default per-component timeout for the graceful shutdown (prompt 01-02 §5.8).
DEFAULT_STOP_TIMEOUT_SECONDS: float = 20.0

#: Default timeout for the HTTP server to accept connections at startup.
DEFAULT_HTTP_START_TIMEOUT_SECONDS: float = 10.0

__all__ = [
    "DEFAULT_HOST",
    "DEFAULT_HTTP_START_TIMEOUT_SECONDS",
    "DEFAULT_PORT",
    "DEFAULT_STOP_TIMEOUT_SECONDS",
]
