"""Entry point for the ``hello-world`` demonstration plugin."""

from __future__ import annotations

from orbit_plugin.plugin import HelloWorldPlugin

from orbit.sdk import OrbitPlugin


def create_plugin() -> OrbitPlugin:
    """Return a fresh ``HelloWorldPlugin`` instance (PLUGIN-CLS-001)."""
    return HelloWorldPlugin()
