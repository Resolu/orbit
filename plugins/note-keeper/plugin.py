"""Entry point of the ``note-keeper`` plugin."""

from __future__ import annotations

from note_keeper_plugin.plugin import NoteKeeperPlugin

from orbit.sdk import OrbitPlugin


def create_plugin() -> OrbitPlugin:
    """Return a fresh ``NoteKeeperPlugin`` instance (PLUGIN-CLS-001)."""
    return NoteKeeperPlugin()
