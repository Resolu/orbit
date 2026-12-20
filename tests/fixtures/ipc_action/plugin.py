"""IPC view-action fixture: the handler must run in this (plugin) process.

Used by the ``python -m orbit.sdk.host`` subprocess tests of prompt 15-06.
The Core-side registry only receives a remote stub; ``invoke/call`` comes
back here and the real handler answers.
"""

from __future__ import annotations

import os
import threading

from orbit.sdk import OrbitPlugin, PluginContext


class IpcActionPlugin(OrbitPlugin):
    """Registers one synchronous action during Initialize."""

    def __init__(self) -> None:
        self.pid = os.getpid()
        self.thread = threading.get_ident()

    async def on_initialize(self, ctx: PluginContext) -> None:
        ctx.ui.register_action("echo", self.echo)

    def echo(self, args: dict[str, object]) -> dict[str, object]:
        """Answer with the plugin process identity and the received args."""
        return {
            "echo": args.get("value"),
            "pid": self.pid,
            "thread": self.thread,
        }


def create_plugin() -> OrbitPlugin:
    """Return a fresh fixture plugin instance."""
    return IpcActionPlugin()
