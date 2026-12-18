"""SDK-owned Host Agent for subprocess plugins (prompt 03-04, RT-004).

Run it with ``python -m orbit.sdk.host``. The plugin never writes this
component and never imports it: it only sees the usual ``orbit.sdk`` API.

The host is **not a sandbox**: the process has every right of the user
account. It isolates errors and dependencies, not memory or privileges
(arch. 09 §4.2, ARCH-007).
"""

from __future__ import annotations

from orbit.sdk.host.agent import HostAgent
from orbit.sdk.host.cli import build_parser, main
from orbit.sdk.host.loader import (
    PluginMetadata,
    load_manifest_metadata,
    load_plugin,
)

__all__ = [
    "HostAgent",
    "PluginMetadata",
    "build_parser",
    "load_manifest_metadata",
    "load_plugin",
    "main",
]
