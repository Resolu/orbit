"""Core ``UiBridge``: registry and validation of plugin navigation metadata.

This component deliberately has no rendering responsibility.  It accepts
only the fields consumed by navigation/sidebar/search and publishes one
typed ``ui.navigation.changed`` event per mutation.
"""

from __future__ import annotations

import logging
import re
import threading
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from orbit.core.events.bus import EventBus, EventBusError
from orbit.core.manifest.model import NavigationItem, PluginManifest
from orbit.core.ui.version import ORBIT_UI_MAJOR, ORBIT_UI_VERSION
from orbit.sdk.ui import CANONICAL_SHORTCUTS, NavigationView

__all__ = ["IUiBridge", "UiBridge", "UiBridgeError"]

logger = logging.getLogger("orbit.core.ui")
_VIEW_ID_RE = re.compile(r"^[a-z][a-z0-9.-]*$")
_PLUGIN_ROUTE = "/plugins/"


class UiBridgeError(RuntimeError):
    """A Core-side UiBridge validation or reconciliation failure."""


@dataclass(frozen=True, slots=True)
class RegisteredView:
    """Immutable navigation data held by the Core registry."""

    view_id: str
    plugin_id: str
    label: str
    icon: str
    route: str
    section: str
    permission: str | None
    title: str | None
    description: str | None
    shortcuts: tuple[str, ...]
    ui_version: str
    #: Rendering mode of the view (15-02): ``declarative`` or ``web``. The Host
    #: only needs it to choose its component (15-04), never the asset content.
    renderer: str = "declarative"
    #: Entry page relative to the asset root for a web view, else ``None``.
    #: Never a ticket, a token or an asset body.
    web_entry: str | None = None

    def as_payload(self, operation: str) -> dict[str, Any]:
        """Stable event payload consumed by the UI Host (04-03/04-07)."""
        return {
            "operation": operation,
            "plugin_id": self.plugin_id,
            "view_id": self.view_id,
            "label": self.label,
            "icon": self.icon,
            "route": self.route,
            "section": self.section,
            "permission": self.permission,
            "title": self.title,
            "description": self.description,
            "shortcuts": list(self.shortcuts),
            "ui_version": self.ui_version,
            "renderer": self.renderer,
            "web_entry": self.web_entry,
        }


class IUiBridge(ABC):
    """Core contract for navigation registration; never a renderer."""

    @abstractmethod
    def register_view(self, plugin_id: str, view: NavigationView) -> str:
        """Validate, register and return the confirmed view id."""

    @abstractmethod
    def unregister_view(self, plugin_id: str, view_id: str) -> None:
        """Withdraw a view and publish the corresponding mutation."""


class UiBridge(IUiBridge):
    """In-memory Core registry for plugin navigation metadata."""

    def __init__(self, event_bus: EventBus) -> None:
        self._event_bus = event_bus
        self._producer = event_bus.create_producer("ui-bridge")
        self._manifests: dict[str, PluginManifest] = {}
        self._views: dict[str, RegisteredView] = {}
        self._manifest_keys: dict[str, dict[str, str]] = {}
        self._plugin_icons: dict[str, set[str]] = {}
        # Synchronous lifecycle hooks run in ``asyncio.to_thread``.  The
        # registry is therefore protected independently of the EventBus,
        # whose queue mutations stay confined to its own loop.
        self._lock = threading.RLock()

    @property
    def contract_version(self) -> str:
        """The version joined to every SDK registration (PLUGIN-API-003)."""
        return ORBIT_UI_VERSION

    def prepare_plugin(self, plugin_id: str, manifest: PluginManifest) -> None:
        """Attach the validated manifest to one activation context."""
        if manifest.id != plugin_id:
            raise UiBridgeError(
                f"Manifest identity {manifest.id!r} does not match plugin {plugin_id!r}"
            )
        with self._lock:
            self._manifests[plugin_id] = manifest
            self._manifest_keys[plugin_id] = {}
            self._plugin_icons[plugin_id] = set()

    def register_view(self, plugin_id: str, view: NavigationView) -> str:
        with self._lock:
            manifest = self._manifests.get(plugin_id)
            if manifest is None:
                raise UiBridgeError(f"No validated manifest is attached to plugin {plugin_id!r}")
            if view.ui_version.split(".", 1)[0] != str(ORBIT_UI_MAJOR):
                raise UiBridgeError(
                    f"Plugin {plugin_id!r} uses incompatible orbit.ui major in registration: "
                    f"{view.ui_version!r}; Core provides {ORBIT_UI_VERSION!r}"
                )
            view_id = f"{plugin_id}.{view.id}"
            if view_id in self._views:
                raise UiBridgeError(f"View {view_id!r} is already registered")
            if not view.route.startswith(f"{_PLUGIN_ROUTE}{plugin_id}/"):
                raise UiBridgeError(
                    f"UI route {view.route!r} is outside the reserved namespace "
                    f"{_PLUGIN_ROUTE}{plugin_id}/ (CUI-313)"
                )
            declaration = self._find_declaration(plugin_id, manifest, view)
            if declaration.route != view.route:
                raise UiBridgeError(
                    f"View {view.id!r} route {view.route!r} differs from its manifest "
                    f"declaration {declaration.route!r} (MANIFEST-001)"
                )
            renderer, web_entry = self._check_renderer(plugin_id, view, declaration)
            icon = self._resolve_icon(plugin_id, view, declaration)
            shortcuts = self._validate_shortcuts(view.shortcuts)
            registered = RegisteredView(
                view_id=view_id,
                plugin_id=plugin_id,
                label=view.label or declaration.label,
                icon=icon,
                route=view.route,
                section=view.section or declaration.section or "default",
                permission=(
                    view.permission if view.permission is not None else declaration.permission
                ),
                title=view.title if view.title is not None else declaration.title,
                description=(
                    view.description if view.description is not None else declaration.description
                ),
                shortcuts=shortcuts or self._validate_shortcuts(declaration.shortcuts),
                ui_version=view.ui_version,
                renderer=renderer,
                web_entry=web_entry,
            )
            try:
                self._publish(registered, "added")
            except EventBusError as error:
                raise UiBridgeError(
                    f"Cannot register view {view_id!r}: navigation event was not accepted: {error}"
                ) from error
            self._views[view_id] = registered
            self._manifest_keys[plugin_id][view_id] = declaration.id
            self._plugin_icons[plugin_id].add(icon)
            return view_id

    def unregister_view(self, plugin_id: str, view_id: str) -> None:
        with self._lock:
            registered = self._views.get(view_id)
            if registered is None:
                return
            if registered.plugin_id != plugin_id:
                raise UiBridgeError(
                    f"Plugin {plugin_id!r} cannot withdraw view owned by {registered.plugin_id!r}"
                )
            try:
                self._publish(registered, "removed")
            except EventBusError as error:
                raise UiBridgeError(
                    f"Cannot withdraw view {view_id!r}: navigation event was not accepted: {error}"
                ) from error
            del self._views[view_id]
            self._manifest_keys.get(plugin_id, {}).pop(view_id, None)
            self._plugin_icons.get(plugin_id, set()).discard(registered.icon)

    def views(self, plugin_id: str | None = None) -> tuple[RegisteredView, ...]:
        """Read-only snapshot for the UI Host and tests."""
        with self._lock:
            values: Iterable[RegisteredView] = self._views.values()
            if plugin_id is not None:
                values = (view for view in values if view.plugin_id == plugin_id)
            return tuple(values)

    def notification_targets(self, plugin_id: str) -> tuple[str, ...] | None:
        """Declared notification target routes of one plugin (UI-EVOL-03).

        Returns ``None`` when no manifest is attached (the caller may then
        fall back to the registered-view check only) and the declared tuple
        otherwise — possibly empty, in which case no target may be followed
        (CUI-1317: only declared targets are usable).
        """
        with self._lock:
            manifest = self._manifests.get(plugin_id)
        if manifest is None or manifest.ui is None:
            return None
        return tuple(
            target for declaration in manifest.ui.notifications for target in declaration.targets
        )

    def reconcile(self, plugin_id: str) -> None:
        """Enforce the declared ↔ registered view set at end Initialize."""
        with self._lock:
            manifest = self._manifests.get(plugin_id)
            if manifest is None or manifest.ui is None:
                return
            declared = {item.id for item in manifest.ui.navigation}
            registered = set(self._manifest_keys.get(plugin_id, {}).values())
            missing = sorted(declared - registered)
            if missing:
                raise UiBridgeError(
                    f"MANIFEST-001 reconciliation failed for plugin {plugin_id!r}: "
                    f"declared views not registered during Initialize: {missing!r}"
                )

    def _find_declaration(
        self, plugin_id: str, manifest: PluginManifest, view: NavigationView
    ) -> NavigationItem:
        if manifest.ui is None:
            raise UiBridgeError(
                f"Plugin {plugin_id!r} has no ui.navigation declaration for view {view.id!r}"
            )
        candidates = tuple(
            item
            for item in manifest.ui.navigation
            if item.id in {view.id, f"{plugin_id}.{view.id}"} and item.route == view.route
        )
        if len(candidates) != 1:
            raise UiBridgeError(
                f"View {view.id!r} is not declared exactly once in ui.navigation "
                f"for plugin {plugin_id!r} (MANIFEST-001)"
            )
        return candidates[0]

    @staticmethod
    def _check_renderer(
        plugin_id: str, view: NavigationView, declaration: NavigationItem
    ) -> tuple[str, str | None]:
        """Enforce manifest ↔ registration coherence of the rendering mode.

        Returns the confirmed ``(renderer, web_entry)``. Only metadata is
        compared (WEB-003, MANIFEST-001): never asset content, a ticket or a
        token.
        """
        if declaration.renderer != view.renderer:
            raise UiBridgeError(
                f"View {view.id!r} of plugin {plugin_id!r} registers renderer "
                f"{view.renderer!r} but its manifest declares {declaration.renderer!r} "
                "(MANIFEST-001/WEB-003)"
            )
        if view.renderer != "web":
            return view.renderer, None
        if view.web is None or declaration.web is None:
            raise UiBridgeError(
                f"View {view.id!r} of plugin {plugin_id!r} is web but misses its web "
                "declaration on one side (MANIFEST-001/WEB-003)"
            )
        if view.web.entry != declaration.web.entry:
            raise UiBridgeError(
                f"View {view.id!r} registers entry {view.web.entry!r} but its manifest "
                f"declares {declaration.web.entry!r} (MANIFEST-001/WEB-003)"
            )
        return view.renderer, view.web.entry

    def _resolve_icon(
        self, plugin_id: str, view: NavigationView, declaration: NavigationItem
    ) -> str:
        declared_icon = declaration.icon
        candidate = view.icon or declared_icon
        if candidate is None:
            logger.warning(
                "V-37: plugin %r view %r has no declared icon; falling back to puzzle",
                plugin_id,
                view.id,
            )
            return "puzzle"
        # Imported lazily: ``orbit.core.ui`` is imported by the manifest
        # validation, which must not re-enter the bridge while initialising.
        from orbit.core.manifest.validation import KNOWN_STANDARD_ICONS

        reason: str | None = None
        if declared_icon != candidate:
            reason = "the SDK icon differs from the manifest declaration"
        elif candidate not in KNOWN_STANDARD_ICONS:
            reason = "the icon is not in the Core's declared Lucide dictionary"
        elif candidate in self._plugin_icons.get(plugin_id, set()):
            reason = "the exact icon is already used by another view of this plugin"
        if reason is not None:
            logger.warning(
                "V-37: plugin %r view %r uses icon %r (%s); falling back to puzzle",
                plugin_id,
                view.id,
                candidate,
                reason,
            )
            return "puzzle"
        return candidate

    @staticmethod
    def _validate_shortcuts(shortcuts: Iterable[str]) -> tuple[str, ...]:
        normalized = tuple(shortcut.strip().lower() for shortcut in shortcuts)
        if len(set(normalized)) != len(normalized):
            raise UiBridgeError("A view cannot declare the same shortcut twice (V-36)")
        invalid = sorted(set(normalized) - CANONICAL_SHORTCUTS)
        if invalid:
            raise UiBridgeError(
                f"Shortcut(s) {invalid!r} are not in the closed KEYB-001 canonical list "
                "or are reserved by the Core (V-36)"
            )
        if normalized:
            raise UiBridgeError(
                f"Shortcut(s) {list(normalized)!r} are already reserved by the Core "
                "and cannot be reattributed by a plugin (KEYB-001/V-36)"
            )
        return normalized

    def _publish(self, view: RegisteredView, operation: str) -> None:
        self._event_bus.publish_threadsafe(
            "ui.navigation.changed", view.as_payload(operation), producer=self._producer
        )
