"""``ctx.config`` - merged, validated plugin configuration (arch. 07 §3.2,
arch. 15 §2.2-2.3, CFG-001/002).

Merge order (arch. 15 §2.3): manifest ``config.defaults`` < plugin file
(``data/plugins/<id>/config.toml``) < global overrides — validated against
the manifest ``config.schema`` by the Core-side provider. A hot change
(CFG-002) revalidates: invalid → the previous values stay active, the error
is journalised and **no** ``on_change`` callback fires.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from orbit.sdk._guard import on_event_loop, run_guarded_async, run_guarded_sync
from orbit.sdk.contracts import ConfigChange, ConfigChangeCallback, Unsubscribe
from orbit.sdk.errors import CapabilityUnavailable

if TYPE_CHECKING:
    from orbit.sdk._host import ConfigProvider
    from orbit.sdk._state import ContextState

__all__ = ["PluginConfig"]

logger = logging.getLogger("orbit.sdk")


class PluginConfig:
    """The ``ctx.config`` service (arch. 07 §3.2).

    Blocking reads exist in sync and async variants (SDK-003); the async
    form is recommended in the event loop (DEC-P02).
    """

    __slots__ = ("_provider", "_state", "_subscriptions", "_timeout")

    def __init__(
        self,
        state: ContextState,
        provider: ConfigProvider | None,
        *,
        timeout: float,
    ) -> None:
        self._state = state
        self._provider = provider
        self._timeout = timeout
        self._subscriptions: list[tuple[ConfigChangeCallback, Unsubscribe]] = []

    # ------------------------------------------------------------- reads ---

    def _require_provider(self) -> ConfigProvider:
        self._state.require_alive()
        if self._provider is None:
            msg = "The config service is not wired in this deployment"
            raise CapabilityUnavailable(msg)
        return self._provider

    def _merged(self) -> dict[str, Any]:
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        if not on_event_loop():
            return dict(provider.merged_values(plugin_id))
        # A sync read made on the loop (a DEC-P02 violation by the caller)
        # is detected and bounded instead of blocking the loop unboundedly.
        logger.debug(
            "Blocking sync SDK call 'config.value' detected on the event loop: "
            "offloading with a %.1fs bound (DEC-P02)",
            self._timeout,
        )
        return dict(
            run_guarded_sync(
                lambda: provider.merged_values(plugin_id),
                what="config.value",
                timeout=self._timeout,
            )
        )

    def value(self) -> dict[str, Any]:
        """Return a **copy** of the current merged, validated configuration.

        A copy is returned on purpose: mutating it would only feed the
        illusion of a write (arch. 15 §2.3 — writes go through the Core).

        Raises:
            CapabilityUnavailable: Provider not wired.
            PluginUnloadedError: Context invalidated (SDK-002).
        """
        return self._merged()

    async def value_async(self) -> dict[str, Any]:
        """Async variant of :meth:`value` (SDK-003, DEC-P02)."""
        provider = self._require_provider()
        return dict(
            await run_guarded_async(
                lambda: provider.merged_values(self._state.identity.plugin_id),
                what="config.value",
                timeout=self._timeout,
            )
        )

    def get(self, key: str, default: Any = None) -> Any:
        """Return one top-level (dotted) key of the merged configuration.

        Raises:
            CapabilityUnavailable: Provider not wired.
            PluginUnloadedError: Context invalidated (SDK-002).
        """
        merged = self._merged()
        if "." not in key:
            return merged.get(key, default)
        node: Any = merged
        for segment in key.split("."):
            if not isinstance(node, dict) or segment not in node:
                return default
            node = node[segment]
        return node

    async def get_async(self, key: str, default: Any = None) -> Any:
        """Async variant of :meth:`get` (SDK-003, DEC-P02)."""
        merged = await self.value_async()
        if "." not in key:
            return merged.get(key, default)
        node: Any = merged
        for segment in key.split("."):
            if not isinstance(node, dict) or segment not in node:
                return default
            node = node[segment]
        return node

    # ------------------------------------------------------------ writes ---

    def _require_active(self) -> None:
        """Writes only exist while the plugin is running (15-10)."""
        self._state.require_alive()
        if self._state.initializing or self._state.stopped:
            raise CapabilityUnavailable(
                "The configuration can only be written while the plugin is active"
            )

    def save(self, patch: dict[str, Any], *, if_revision: str | None = None) -> dict[str, Any]:
        """Validate and persist a configuration patch (15-10).

        The Core merges the patch into the plugin file, validates the
        effective configuration against the manifest schema and writes it
        atomically. ``if_revision`` (the value returned by :meth:`revision`)
        enables optimistic concurrency: a stale value raises
        ``ValidationFailed`` with a ``conflict`` message and nothing is
        written.

        Returns:
            ``{revision, config}`` with every secret masked (``***``).

        Raises:
            PermissionDenied: The explicit ``config:write:<plugin-id>`` grant
                is missing (default deny, PERM-002).
            ValidationFailed: Invalid patch or stale revision (conflict).
            CapabilityUnavailable: Provider not wired or plugin not active.
            PluginUnloadedError: Context invalidated (SDK-002).
        """
        provider = self._require_provider()
        self._require_active()
        plugin_id = self._state.identity.plugin_id
        return dict(
            run_guarded_sync(
                lambda: provider.save(plugin_id, patch, if_revision),
                what="config.save",
                timeout=self._timeout,
            )
        )

    async def save_async(
        self, patch: dict[str, Any], *, if_revision: str | None = None
    ) -> dict[str, Any]:
        """Async variant of :meth:`save` (SDK-003, DEC-P02)."""
        provider = self._require_provider()
        self._require_active()
        plugin_id = self._state.identity.plugin_id
        return dict(
            await run_guarded_async(
                lambda: provider.save(plugin_id, patch, if_revision),
                what="config.save",
                timeout=self._timeout,
            )
        )

    def revision(self) -> str:
        """Current effective revision (SHA-256 hex) for :meth:`save`."""
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id
        return str(
            run_guarded_sync(
                lambda: provider.revision(plugin_id),
                what="config.revision",
                timeout=self._timeout,
            )
        )

    # --------------------------------------------------------- on_change ---

    def _dispatch(self, callback: ConfigChangeCallback, change: ConfigChange) -> None:
        """Deliver one change on the loop (the Core-side watcher fires there);
        a failing callback is isolated (it cannot break the Core watcher)."""
        try:
            result = callback(change)
            if asyncio.iscoroutine(result):
                asyncio.get_running_loop().create_task(result)
        except Exception:
            logger.debug(
                "on_change callback raised; isolated (the plugin is responsible "
                "for its own callbacks)"
            )

    def on_change(self, callback: ConfigChangeCallback) -> Unsubscribe:
        """Subscribe ``callback`` to hot configuration changes (CFG-002).

        The callback is invoked once per changed value with a
        :class:`~orbit.sdk.contracts.ConfigChange`; sync and async callbacks
        are accepted. Returns an idempotent unsubscription callable.

        Raises:
            CapabilityUnavailable: Provider not wired.
            PluginUnloadedError: Context invalidated (SDK-002).
        """
        provider = self._require_provider()
        plugin_id = self._state.identity.plugin_id

        def dispatcher(change: ConfigChange) -> None:
            if self._state.invalidated:
                return  # SDK-002: no delivery after Destroy
            self._dispatch(callback, change)

        unsubscribe = provider.subscribe_changes(plugin_id, dispatcher)
        entry = (callback, unsubscribe)
        self._subscriptions.append(entry)

        def _unsubscribe() -> None:
            try:
                self._subscriptions.remove(entry)
            except ValueError:
                return  # idempotent
            unsubscribe()

        return _unsubscribe

    def _withdraw_subscriptions(self) -> None:
        """Stop step (Core-side): withdraw every ``on_change`` subscription
        (SDK-002: no ghost delivery after the plugin is unloaded)."""
        for _callback, unsubscribe in list(self._subscriptions):
            unsubscribe()
        self._subscriptions.clear()
