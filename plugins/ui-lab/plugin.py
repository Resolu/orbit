"""Entry point of the ``ui-lab`` reference plugin."""

from __future__ import annotations

from ui_lab_plugin.plugin import UiLabPlugin

from orbit.sdk import OrbitPlugin


def create_plugin() -> OrbitPlugin:
    """Return a fresh ``UiLabPlugin`` instance (PLUGIN-CLS-001)."""
    return UiLabPlugin()
