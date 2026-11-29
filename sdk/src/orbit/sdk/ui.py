"""The ``ctx.ui`` navigation bridge (prompt 03-02).

Only navigation metadata crosses this boundary.  The Core never receives
view content or a renderer from this module; the UI Host consumes the
``ui.navigation.changed`` events emitted by the Core ``UiBridge``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from orbit.sdk.errors import CapabilityUnavailable, UiRegistrationError

if TYPE_CHECKING:
    from orbit.sdk._host import UiProvider
    from orbit.sdk._state import ContextState

__all__ = [
    "UI_VERSION",
    "NavigationView",
    "UiAccess",
    "UiRegistrationError",
]

UI_VERSION = "1.0.0"
_VIEW_ID_RE = re.compile(r"^[a-z][a-z0-9.-]*$")

# KEYB-001 is intentionally closed.  These values are the normalized forms
# of the shortcuts reserved by the Core in v1 (keyboard-and-search.md).
CANONICAL_SHORTCUTS: frozenset[str] = frozenset(
    {
        "cmd/ctrl+k",
        "cmd/ctrl+p",
        "?",
        "escape",
        "tab",
        "shift+tab",
        "up",
        "down",
        "left",
        "right",
        "enter",
        "space",
        "cmd/ctrl+s",
        "cmd/ctrl+f",
        "cmd/ctrl+c",
        "g d",
        "g p",
        "g l",
    }
)


@dataclass(frozen=True, slots=True)
class NavigationView:
    """Navigation-only data registered by a plugin (CUI-1502)."""

    id: str
    label: str
    icon: str | None
    route: str
    section: str = "default"
    permission: str | None = None
    title: str | None = None
    description: str | None = None
    shortcuts: tuple[str, ...] = ()
    ui_version: str = UI_VERSION

    def __post_init__(self) -> None:
        if not self.id or _VIEW_ID_RE.fullmatch(self.id) is None:
            raise ValueError("View id must be kebab/dot-case and start with a letter")
        if not self.label.strip():
            raise ValueError("View label must not be blank")
        if not self.route.startswith("/"):
            raise ValueError("View route must be an absolute internal path")
        if not self.section.strip():
            raise ValueError("View section must not be blank")
        for field_name in ("label", "title", "description"):
            value = getattr(self, field_name)
            if value is not None and "<" in value and ">" in value:
                raise ValueError(f"View {field_name} must be text, not HTML")


class UiAccess:
    """The SDK proxy for the Core ``UiBridge`` (SDK-001/002)."""

    __slots__ = ("_provider", "_record_registration", "_state")

    def __init__(
        self,
        state: ContextState,
        provider: UiProvider | None,
        record_registration: Callable[[str, Callable[[], None]], None] | None = None,
    ) -> None:
        self._state = state
        self._provider = provider
        self._record_registration = record_registration

    def register_view(
        self,
        *,
        id: str,
        label: str,
        icon: str | None = None,
        route: str,
        section: str | None = None,
        permission: str | None = None,
        title: str | None = None,
        description: str | None = None,
        shortcuts: tuple[str, ...] | list[str] = (),
    ) -> str:
        """Register one navigation entry during ``on_initialize`` only.

        Returns the Core-confirmed ``<plugin-id>.<view-id>`` identifier.  The
        Core-side provider performs the manifest, namespace, icon, shortcut
        and version checks; the SDK adds the verified plugin identity and
        records the reversible registration for LC-006.
        """
        self._state.require_alive()
        if not self._state.initializing:
            raise UiRegistrationError(
                "ctx.ui.register_view is only available during Initialize "
                "(on_initialize) "
                "(CUI-1501); late registration was rejected"
            )
        provider = self._provider
        if provider is None:
            raise CapabilityUnavailable("The UI service is not wired in this deployment")
        view = NavigationView(
            id=id,
            label=label,
            icon=icon,
            route=route,
            section=section or "default",
            permission=permission,
            title=title,
            description=description,
            shortcuts=tuple(shortcuts),
            ui_version=UI_VERSION,
        )
        plugin_id = self._state.identity.plugin_id
        view_id = provider.register_view(plugin_id, view)
        if self._record_registration is not None:
            try:
                self._record_registration(
                    f"ui.view.{view_id}", lambda: provider.unregister_view(plugin_id, view_id)
                )
            except Exception:
                # Keep the registry and the activation ledger atomic if the
                # Core refuses to record the undo callback.
                provider.unregister_view(plugin_id, view_id)
                raise
        return view_id

    def navigate(self, route_id: str, params: Mapping[str, Any] | None = None) -> None:
        """Reserved navigation command; rendering belongs to the UI Host."""
        self._state.require_alive()
        raise CapabilityUnavailable(
            f"Navigation rendering is owned by the UI Host; route {route_id!r} "
            "is not invokable from the Core bridge yet"
        )

    def on_navigate(self, callback: Callable[[Any], Any]) -> Callable[[], None]:
        """Reserved navigation callback; implemented with the UI Host later."""
        self._state.require_alive()
        raise CapabilityUnavailable("Navigation callbacks are owned by the UI Host")
