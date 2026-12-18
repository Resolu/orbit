"""Configuration of the Orbit Core (prompt 01-04, arch. 15 §2, DEC-P06).

Exposes the public surface of the ConfigurationManager: the versioned schema,
the CFG-001/CFG-002 errors, the polling watcher and the manager itself.
"""

from __future__ import annotations

from orbit.core.config.errors import (
    ConfigurationError,
    ConfigurationNotLoadedError,
    ConfigurationReadError,
    ConfigurationValidationError,
    ConfigViolation,
)
from orbit.core.config.manager import (
    ORBIT_CONFIG_FILE_NAME,
    RESERVED_OVERRIDE_KEYS,
    ConfigCallback,
    ConfigurationManager,
    Unsubscribe,
)
from orbit.core.config.schema import (
    CONFIG_SECTIONS,
    ORBIT_CONFIG_SCHEMA_VERSION,
    SCOPE_GLOBAL,
    EventsConfig,
    LogsConfig,
    OrbitConfig,
    PluginOverrides,
    PluginsConfig,
    ServerConfig,
    deep_merge,
)
from orbit.core.config.watch import (
    DEFAULT_DEBOUNCE_SECONDS,
    DEFAULT_POLL_INTERVAL_SECONDS,
    ConfigFileWatcher,
)

__all__ = [
    "CONFIG_SECTIONS",
    "DEFAULT_DEBOUNCE_SECONDS",
    "DEFAULT_POLL_INTERVAL_SECONDS",
    "ORBIT_CONFIG_FILE_NAME",
    "ORBIT_CONFIG_SCHEMA_VERSION",
    "RESERVED_OVERRIDE_KEYS",
    "SCOPE_GLOBAL",
    "ConfigCallback",
    "ConfigFileWatcher",
    "ConfigViolation",
    "ConfigurationError",
    "ConfigurationManager",
    "ConfigurationNotLoadedError",
    "ConfigurationReadError",
    "ConfigurationValidationError",
    "EventsConfig",
    "LogsConfig",
    "OrbitConfig",
    "PluginOverrides",
    "PluginsConfig",
    "ServerConfig",
    "Unsubscribe",
    "deep_merge",
]
