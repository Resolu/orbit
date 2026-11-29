"""Orbit Core — generic Python plugin-management core.

Orbit provides the mechanisms only (lifecycle, permissions, storage, events,
HTTP API, MCP, tools, monitoring, UI bridge). All business logic lives in
plugins (ARCH-001). Plugins never import core internals: they use the public
SDK package ``orbit.sdk`` (ARCH-002).

This module currently exposes the shared environment-variable names and
default paths only. Actual resolution of ``ORBIT_HOME`` (environment lookup,
platform defaults, Windows handling) is implemented by the bootstrap
(prompt 01-02), not here.
"""

from __future__ import annotations

# --- Shared constants: environment variables (architecture 02, section 3) ---

#: Name of the environment variable overriding the Orbit home directory.
ENV_ORBIT_HOME: str = "ORBIT_HOME"

#: Name of the environment variable overriding the plugins directory.
ENV_ORBIT_PLUGINS_DIR: str = "ORBIT_PLUGINS_DIR"

# --- Shared constants: documented default locations ---

#: Default Orbit home directory as a portable string (``~`` is expanded by
#: the resolver in the bootstrap, not here).
DEFAULT_ORBIT_HOME: str = "~/.orbit"

#: Default Orbit home directory on Windows (confirmed at prompt 01-01).
DEFAULT_ORBIT_HOME_WINDOWS: str = "%APPDATA%\\orbit"

#: Name of the plugins directory inside the Orbit home.
DEFAULT_PLUGINS_DIR_NAME: str = "plugins"

__all__ = [
    "DEFAULT_ORBIT_HOME",
    "DEFAULT_ORBIT_HOME_WINDOWS",
    "DEFAULT_PLUGINS_DIR_NAME",
    "ENV_ORBIT_HOME",
    "ENV_ORBIT_PLUGINS_DIR",
]
