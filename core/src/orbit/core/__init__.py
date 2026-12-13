"""Orbit Core — generic Python plugin-management core.

Orbit provides the mechanisms only (lifecycle, permissions, storage, events,
HTTP API, MCP, tools, monitoring, UI bridge). All business logic lives in
plugins (ARCH-001). Plugins never import core internals: they use the public
SDK package ``orbit.sdk`` (ARCH-002).

This module exposes the shared environment-variable names and default paths.
``ORBIT_HOME``/``ORBIT_PLUGINS_DIR`` resolution is implemented in
:mod:`orbit.core.paths` and the application bootstrap (lifecycle, service
registry, HTTP server) in :mod:`orbit.core.app` (prompt 01-02).
"""

from __future__ import annotations

# --- Shared constants: environment variables (architecture 02, section 3) ---

#: Name of the environment variable overriding the Orbit home directory.
ENV_ORBIT_HOME: str = "ORBIT_HOME"

#: Name of the environment variable overriding the plugins directory.
ENV_ORBIT_PLUGINS_DIR: str = "ORBIT_PLUGINS_DIR"

#: Name of the environment variable overriding the served web UI directory
#: (prompt 13-01; default ``<orbit-home>/web``).
ENV_ORBIT_WEB_DIR: str = "ORBIT_WEB_DIR"

# --- Shared constants: documented default locations ---

#: Default Orbit home directory as a portable string (``~`` is expanded by
#: the resolver in the bootstrap, not here).
DEFAULT_ORBIT_HOME: str = "~/.orbit"

#: Default Orbit home directory on Windows (confirmed at prompt 01-01).
DEFAULT_ORBIT_HOME_WINDOWS: str = "%APPDATA%\\orbit"

#: Name of the plugins directory inside the Orbit home.
DEFAULT_PLUGINS_DIR_NAME: str = "plugins"

#: Name of the served web UI directory inside the Orbit home (prompt 13-01).
DEFAULT_WEB_DIR_NAME: str = "web"

__all__ = [
    "DEFAULT_ORBIT_HOME",
    "DEFAULT_ORBIT_HOME_WINDOWS",
    "DEFAULT_PLUGINS_DIR_NAME",
    "DEFAULT_WEB_DIR_NAME",
    "ENV_ORBIT_HOME",
    "ENV_ORBIT_PLUGINS_DIR",
    "ENV_ORBIT_WEB_DIR",
]
