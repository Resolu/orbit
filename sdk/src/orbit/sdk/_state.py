"""Shared, private runtime state of one plugin context (SDK-001, SDK-002).

Every service proxy of a :class:`~orbit.sdk.PluginContext` holds the same
:class:`ContextState` object, so invalidating the context kills **all**
the proxies at once — including those the plugin captured in closures or
handed to callbacks (SDK-002, prompt 03-01 §12).
"""

from __future__ import annotations

from dataclasses import dataclass

from orbit.sdk.errors import PluginUnloadedError

__all__ = ["ContextState", "Identity"]


@dataclass(frozen=True)
class Identity:
    """The verified plugin identity, emitted by the Core (SDK-001, DEC-P08).

    Frozen value object: a plugin cannot alter its own identity through a
    normal attribute write. The remaining in-process bypasses (direct
    ``object.__setattr__`` on the internals) are out of scope by design —
    permissions are not a sandbox (ARCH-007), and the identity is verified
    again Core-side on every operation (arch. 03 §4).
    """

    plugin_id: str
    plugin_version: str
    instance_id: str
    sdk_version: str


class ContextState:
    """Liveness flag shared by every proxy of one context.

    ``invalidated`` is flipped once by the Destroy step (or the Core-side
    compensation of a failed activation); ``stopped`` is flipped by the
    Stop teardown (tasks cancelled, subscriptions withdrawn). Both checks
    are performed **at every call** (ARCH-004: no cached decision).
    """

    __slots__ = ("identity", "initializing", "invalidated", "stopped")

    def __init__(self, identity: Identity) -> None:
        self.identity = identity
        # The Core closes this gate immediately after on_initialize returns.
        # Keeping it in the shared state makes a captured ctx.ui proxy observe
        # the same lifecycle boundary as the live context (CUI-1501).
        self.initializing = True
        self.invalidated = False
        self.stopped = False

    def require_alive(self) -> None:
        """Raise :class:`PluginUnloadedError` unless the context is alive
        (SDK-002)."""
        if self.invalidated:
            raise PluginUnloadedError(
                f"The plugin context of {self.identity.plugin_id!r} "
                f"(instance {self.identity.instance_id!r}) is invalidated "
                "(PluginUnloaded): no SDK operation is possible after Destroy "
                "(SDK-002)"
            )

    def invalidate(self) -> None:
        """Destroy step (idempotent): every later SDK operation fails."""
        self.invalidated = True

    def end_initialize(self) -> None:
        """Close the Initialize-only registration window (Core-side)."""
        self.initializing = False
