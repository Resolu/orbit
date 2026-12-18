"""Entry point of the ``ci-monitor`` consumer plugin."""

from __future__ import annotations

from ci_monitor_plugin.plugin import CiMonitorPlugin

from orbit.sdk import OrbitPlugin


def create_plugin() -> OrbitPlugin:
    """Return a fresh ``CiMonitorPlugin`` instance (PLUGIN-CLS-001)."""
    return CiMonitorPlugin()
