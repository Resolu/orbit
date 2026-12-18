"""Entry point of the ``github-connector`` reference plugin."""

from __future__ import annotations

from github_connector_plugin.plugin import GithubConnectorPlugin

from orbit.sdk import OrbitPlugin


def create_plugin() -> OrbitPlugin:
    """Return a fresh ``GithubConnectorPlugin`` instance (PLUGIN-CLS-001)."""
    return GithubConnectorPlugin()
