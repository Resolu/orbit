"""The ``ctx.ui`` navigation bridge (prompt 03-02).

Only navigation metadata crosses this boundary.  The Core never receives
view content or a renderer from this module; the UI Host consumes the
``ui.navigation.changed`` events emitted by the Core ``UiBridge``.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any

from orbit.sdk.errors import (
    CapabilityUnavailable,
    PermissionDenied,
    PluginUnloadedError,
    UiRegistrationError,
    ValidationFailed,
)

if TYPE_CHECKING:
    from orbit.sdk._host import UiProvider
    from orbit.sdk._state import ContextState

__all__ = [
    "ACTION_NAME_RE",
    "ACTION_STYLES",
    "BRIDGE_CAPABILITIES",
    "BRIDGE_MAJOR",
    "BRIDGE_VERSION",
    "UI_VERSION",
    "VIEW_DESCRIPTOR_FORMATS",
    "VIEW_DESCRIPTOR_MAX_BYTES",
    "NavigationView",
    "NotificationAccess",
    "UiAccess",
    "UiRegistrationError",
    "WebView",
]

logger = logging.getLogger("orbit.sdk.ui")

#: Levels accepted by the notification contract (ui 13 §1).
NOTIFICATION_LEVELS: frozenset[str] = frozenset({"info", "success", "warning", "error"})

#: Priorities accepted by the notification contract (UI-DEC-P06).
NOTIFICATION_PRIORITIES: frozenset[str] = frozenset({"low", "normal", "critical"})

#: Action styles accepted by an interactive request (ui 13 §1, 09-02).
ACTION_STYLES: frozenset[str] = frozenset({"primary", "danger", "neutral"})

UI_VERSION = "1.1.0"

#: Descriptor formats this SDK can publish (15-07, extended by 15-08).
#: The Core still validates the document against the schema of its format.
VIEW_DESCRIPTOR_FORMATS: frozenset[str] = frozenset({"orbit.view/1", "orbit.view/2"})

#: Upper bound of one serialized descriptor crossing the SDK boundary
#: (15-07 §5.1): the Core re-checks it, the SDK refuses it first.
VIEW_DESCRIPTOR_MAX_BYTES = 1024 * 1024

#: Major version of the ``orbit.ui.bridge`` protocol (15-01 §6.10). The
#: manifest declares the major it requires (``web.bridge_version``); a view
#: requiring another major is refused, never degraded silently.
BRIDGE_MAJOR = 1
BRIDGE_VERSION = str(BRIDGE_MAJOR)

#: Closed set of bridge capabilities a web view may declare (15-01 §6.5).
#: This is the **single source** of the set: the Core manifest validation,
#: the UiBridge and the future bridge runtime all consume it from here
#: (ARCH-002: the Core imports the SDK, never the opposite). ``theme`` is
#: accepted because the validated contract example declares it, but the
#: theme is a base service always available read-only (BRIDGE-009): declaring
#: it grants nothing extra. Every other entry maps to one service of §6.5.
BRIDGE_CAPABILITIES: frozenset[str] = frozenset(
    {
        "theme",
        "navigate",
        "notify",
        "dialogs",
        "events",
        "actions",
        "api",
        "config.read",
        "config.write",
        "clipboard",
    }
)

_ASSET_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_BRIDGE_VERSION_RE = re.compile(r"^[0-9]+$")
_VIEW_ID_RE = re.compile(r"^[a-z][a-z0-9.-]*$")

#: Identifier pattern of a view action name: the same closed pattern the
#: ``orbit.view/1`` descriptor uses for action keys (03-06 §2.3). The Core
#: revalidates it; the SDK refuses it first with a canonical error.
ACTION_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")

#: Maximum lengths of the web declaration fields (15-01 §3.2).
WEB_ASSETS_MAX_LENGTH = 128
WEB_ENTRY_MAX_LENGTH = 512
WEB_TITLE_MAX_LENGTH = 120


def _validate_relative_path(value: str, field_name: str, *, max_length: int) -> None:
    """Reject anything but a relative ``/``-separated path of safe segments.

    Shared by the SDK and the Core manifest validation: no absolute path, no
    ``.``/``..`` segment, no backslash, no NUL and no empty segment (15-01
    §3.2, §5.5).
    """
    if not isinstance(value, str) or not value or len(value) > max_length:
        raise ValueError(
            f"{field_name} must be a non-empty string of at most {max_length} characters"
        )
    if "\x00" in value or "\\" in value:
        raise ValueError(f"{field_name} must not contain NUL or a backslash")
    if value.startswith("/"):
        raise ValueError(f"{field_name} must be relative, not absolute")
    for segment in value.split("/"):
        if not segment or _ASSET_SEGMENT_RE.fullmatch(segment) is None:
            raise ValueError(
                f"{field_name} segment {segment!r} is invalid: expected [A-Za-z0-9._-]+"
            )
        if segment in {".", ".."}:
            raise ValueError(f"{field_name} must not contain '.' or '..' segments")


def validate_bridge_capabilities(capabilities: Iterable[str]) -> tuple[str, ...]:
    """Validate a ``web.bridge`` declaration and return it as a tuple.

    Every capability must belong to the closed set :data:`BRIDGE_CAPABILITIES`
    and appear at most once; ``config.write`` requires ``config.read``
    (15-01 §3.2 rule 3, §6.5).

    Raises:
        ValueError: With a readable cause for the first offending entry.
    """
    values = tuple(capabilities)
    for capability in values:
        if capability not in BRIDGE_CAPABILITIES:
            raise ValueError(
                f"Unknown bridge capability {capability!r}; expected one of "
                f"{sorted(BRIDGE_CAPABILITIES)}"
            )
    duplicates = sorted({value for value in values if values.count(value) > 1})
    if duplicates:
        raise ValueError(f"Duplicate bridge capability declaration: {duplicates}")
    if "config.write" in values and "config.read" not in values:
        raise ValueError("Bridge capability 'config.write' requires 'config.read'")
    return values


def validate_bridge_version(value: str) -> str:
    """Validate the major version of the bridge required by a web view."""
    if not isinstance(value, str) or _BRIDGE_VERSION_RE.fullmatch(value) is None:
        raise ValueError("bridge_version must be a numeric major version string such as '1'")
    if int(value) != BRIDGE_MAJOR:
        raise ValueError(
            f"bridge_version {value!r} is incompatible: this Orbit provides "
            f"orbit.ui.bridge/{BRIDGE_MAJOR} (PLUGIN-API-003)"
        )
    return value


@dataclass(frozen=True, slots=True)
class WebView:
    """Web-mode parameters of one navigation view (15-01 §3.2, 15-02).

    ``entry`` is relative to ``assets``; the asset root is relative to the
    plugin directory.  This is metadata only: no asset content, no ticket and
    no token ever crosses this object.
    """

    entry: str
    assets: str = "web"
    bridge: tuple[str, ...] = ()
    bridge_version: str = BRIDGE_VERSION
    title: str | None = None

    def __post_init__(self) -> None:
        _validate_relative_path(self.assets, "web.assets", max_length=WEB_ASSETS_MAX_LENGTH)
        _validate_relative_path(self.entry, "web.entry", max_length=WEB_ENTRY_MAX_LENGTH)
        if PurePosixPath(self.entry).suffix != ".html":
            raise ValueError("web.entry must be a .html file")
        object.__setattr__(self, "bridge", validate_bridge_capabilities(self.bridge))
        validate_bridge_version(self.bridge_version)
        if self.title is not None:
            if not isinstance(self.title, str) or not self.title.strip():
                raise ValueError("web.title must not be blank")
            if len(self.title) > WEB_TITLE_MAX_LENGTH:
                raise ValueError(f"web.title must be at most {WEB_TITLE_MAX_LENGTH} characters")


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
    renderer: str = "declarative"
    web: WebView | None = None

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
        if self.renderer not in {"declarative", "web"}:
            raise ValueError(
                f"Unknown renderer {self.renderer!r}: declarative or web expected (WEB-004)"
            )
        if self.renderer == "web" and self.web is None:
            raise ValueError("A web view must declare its web parameters (WEB-005)")
        if self.renderer != "web" and self.web is not None:
            raise ValueError("A declarative view must not declare web parameters (WEB-005)")


class NotificationAccess:
    """The ``ctx.ui.notify`` surface (prompt 09-01, UI-EVOL-01/02, ui 13).

    Aligned on the design-system contract (``notify.toast`` / ``notify.push``)
    and extended with ``priority`` / ``expires_at`` / ``context``. The
    ``source`` is **never** accepted from the emitter: the Core injects the
    verified ``plugin:<id>`` identity (CUI-1301, SDK-001). Every call checks
    the context is alive first (SDK-002: ``PluginUnloadedError`` after Stop).
    """

    __slots__ = ("_provider", "_state")

    def __init__(self, state: ContextState, provider: UiProvider | None) -> None:
        self._state = state
        self._provider = provider

    def _require_provider(self) -> UiProvider:
        if self._provider is None:
            raise CapabilityUnavailable("The notification service is not wired in this deployment")
        return self._provider

    def _emit(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._state.require_alive()
        provider = self._require_provider()
        return provider.notify(self._state.identity.plugin_id, payload)

    @staticmethod
    def _check_source(source: str | None) -> None:
        if source is not None:
            logger.warning(
                "CUI-1301: notification source spoofing rejected "
                "(plugin tried to declare source=%r)",
                source,
            )
            msg = (
                "The notification source is injected by the Core from the verified "
                "plugin identity (CUI-1301); an emitter cannot declare it"
            )
            raise PermissionDenied(msg)

    @staticmethod
    def _check_level(level: str) -> None:
        if level not in NOTIFICATION_LEVELS:
            msg = f"Unknown notification level {level!r}: info, success, warning or error expected"
            raise ValidationFailed(msg)

    @staticmethod
    def _check_priority(priority: str) -> None:
        if priority not in NOTIFICATION_PRIORITIES:
            msg = f"Unknown notification priority {priority!r}: low, normal or critical expected"
            raise ValidationFailed(msg)

    def toast(
        self,
        *,
        level: str = "info",
        message: str,
        duration: float | None = None,
        priority: str = "normal",
        expires_at: str | None = None,
        context: Mapping[str, Any] | None = None,
        source: str | None = None,
    ) -> dict[str, Any]:
        """Show one instant toast (still persisted in the centre, CUI-1304).

        ``duration`` is a presentation hint carried in the context (the UI
        queue and quotas stay UI-side, TOAST-001). A ``low`` priority never
        produces a toast (CUI-1306/1307) even when requested here.
        """
        self._check_source(source)
        self._check_level(level)
        self._check_priority(priority)
        if not message or not message.strip():
            raise ValidationFailed("A toast message must not be blank")
        merged_context = dict(context or {})
        if duration is not None:
            if duration <= 0:
                raise ValidationFailed("A toast duration must be > 0 seconds")
            merged_context["toast_duration_ms"] = int(duration * 1000)
        return self._emit(
            {
                "title": message,
                "body": "",
                "category": "informative",
                "level": level,
                "priority": priority,
                "expires_at": expires_at,
                "context": merged_context,
            }
        )

    def push(
        self,
        *,
        title: str,
        body: str = "",
        level: str = "info",
        priority: str = "normal",
        category: str = "informative",
        actions: list[Mapping[str, Any]] | None = None,
        request_state: str | None = None,
        expires_at: str | None = None,
        context: Mapping[str, Any] | None = None,
        source: str | None = None,
    ) -> dict[str, Any]:
        """Push one notification into the centre (and the toast channel
        according to its priority).

        Interactive requests are the UI-EVOL-02 contract owned by prompt
        09-02: this surface accepts their model fields, the lifecycle stays
        Core-side.
        """
        self._check_source(source)
        self._check_level(level)
        self._check_priority(priority)
        if category not in ("informative", "interactive"):
            raise ValidationFailed(
                f"Unknown notification category {category!r}: informative or interactive expected"
            )
        if not title or not title.strip():
            raise ValidationFailed("A notification title must not be blank")
        return self._emit(
            {
                "title": title,
                "body": body,
                "category": category,
                "level": level,
                "priority": priority,
                "actions": [dict(action) for action in actions or ()],
                "request_state": request_state,
                "expires_at": expires_at,
                "context": dict(context or {}),
            }
        )

    def request(
        self,
        *,
        title: str,
        actions: list[Mapping[str, Any]],
        body: str = "",
        priority: str = "normal",
        expires_at: str | None = None,
        context: Mapping[str, Any] | None = None,
        level: str = "info",
        source: str | None = None,
    ) -> str:
        """Create one human action request and return its ``request_id``.

        Prompt 09-02 (UI-EVOL-02, ui 13 §4/§5): the request is persisted by the
        Core ``NotificationCenter`` and answered later; the call is
        **non-blocking** (CAP-003 by analogy) and the plugin keeps running in
        degraded mode until the response event
        ``event.<plugin_id>.notification.request.resolved`` arrives. The Core
        never executes the chosen action (CUI-1308): the response is relayed to
        the emitter, which stays responsible for the outcome.

        Each action is a mapping ``{"id", "label", "style"}`` with a unique
        ``id`` and a ``style`` among ``primary``/``danger``/``neutral``. The
        ``context`` may carry an internal navigation target
        ``{"target": {"plugin_id", "view_id", "params"}}`` validated by the
        Core (CUI-1317/1318) — never a free URL.
        """
        self._check_source(source)
        self._check_priority(priority)
        self._check_level(level)
        if not title or not title.strip():
            raise ValidationFailed("A request title must not be blank")
        if not actions:
            raise ValidationFailed("A request requires at least one action")
        normalized: list[dict[str, str]] = []
        seen: set[str] = set()
        for action in actions:
            action_id = str(action.get("id", ""))
            label = str(action.get("label", ""))
            style = str(action.get("style", "neutral"))
            if not action_id.strip():
                raise ValidationFailed("An action id must not be blank")
            if action_id in seen:
                raise ValidationFailed(f"Duplicate action id {action_id!r}")
            seen.add(action_id)
            if not label.strip():
                raise ValidationFailed("An action label must not be blank")
            if style not in ACTION_STYLES:
                raise ValidationFailed(
                    f"Unknown action style {style!r}: primary, danger or neutral expected"
                )
            normalized.append({"id": action_id, "label": label, "style": style})
        self._state.require_alive()
        provider = self._require_provider()
        response = provider.notify_request(
            self._state.identity.plugin_id,
            {
                "title": title,
                "body": body,
                "level": level,
                "priority": priority,
                "actions": normalized,
                "expires_at": expires_at,
                "context": dict(context or {}),
            },
        )
        return str(response["request_id"])

    def cancel(self, request_id: str) -> dict[str, Any]:
        """Cancel one pending request of this plugin (emitter only, CUI-1310)."""
        if not request_id.strip():
            raise ValidationFailed("A request id must not be blank")
        self._state.require_alive()
        provider = self._require_provider()
        return provider.cancel_request(self._state.identity.plugin_id, request_id)


class UiAccess:
    """The SDK proxy for the Core ``UiBridge`` (SDK-001/002)."""

    __slots__ = ("_notify", "_provider", "_record_registration", "_state")

    def __init__(
        self,
        state: ContextState,
        provider: UiProvider | None,
        record_registration: Callable[[str, Callable[[], None]], None] | None = None,
    ) -> None:
        self._state = state
        self._provider = provider
        self._record_registration = record_registration
        self._notify = NotificationAccess(state, provider)

    @property
    def notify(self) -> NotificationAccess:
        """The notification emission surface (prompt 09-01, UI-EVOL-01)."""
        return self._notify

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
        renderer: str = "declarative",
        web: WebView | None = None,
    ) -> str:
        """Register one navigation entry during ``on_initialize`` only.

        Returns the Core-confirmed ``<plugin-id>.<view-id>`` identifier.  The
        Core-side provider performs the manifest, namespace, icon, shortcut
        and version checks; the SDK adds the verified plugin identity and
        records the reversible registration for LC-006.

        ``renderer``/``web`` select the rendering mode of the view (15-02):
        ``declarative`` (default) publishes an ``orbit.view/N`` descriptor,
        ``web`` mounts the plugin-owned assets in a sandboxed iframe and
        requires a :class:`WebView`.  The SDK never renders anything
        (WEB-006): it only validates and forwards the metadata.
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
        try:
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
                renderer=renderer,
                web=web,
            )
        except ValueError as error:
            raise ValidationFailed(str(error)) from error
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

    def register_action(
        self,
        name: str,
        handler: Callable[[Mapping[str, Any]], Any],
    ) -> str:
        """Register one view-action handler during ``on_initialize`` only.

        ``name`` is the handler identifier referenced by an ``invoke`` action
        of the descriptor (``actions.<id>.handler``) and follows the same
        closed identifier pattern as the descriptor keys. ``handler`` is a
        callable receiving the resolved ``args`` mapping and returning a
        JSON-ready value; it may be synchronous or asynchronous (the Core runs
        a synchronous handler outside its event loop).

        Returns:
            The Core-confirmed action identifier ``<plugin-id>.<name>``.

        Raises:
            UiRegistrationError: Called outside Initialize or on a duplicate.
            ValidationFailed: Invalid name or non-callable handler.
            CapabilityUnavailable: The view-action service is not wired.
            PluginUnloadedError: The context is invalidated (SDK-002).
        """
        self._state.require_alive()
        if not self._state.initializing:
            raise UiRegistrationError(
                "ctx.ui.register_action is only available during Initialize "
                "(on_initialize) (CUI-1501); late registration was rejected"
            )
        if ACTION_NAME_RE.fullmatch(name or "") is None:
            raise ValidationFailed(
                f"Invalid action name {name!r}: expected [A-Za-z_][A-Za-z0-9_-]{{0,63}}"
            )
        if not callable(handler):
            raise ValidationFailed("A view action handler must be callable")
        provider = self._provider
        if provider is None:
            raise CapabilityUnavailable("The UI service is not wired in this deployment")
        plugin_id = self._state.identity.plugin_id
        try:
            action_id = provider.register_action(plugin_id, name, handler)
        except (UiRegistrationError, ValidationFailed, CapabilityUnavailable):
            raise
        except Exception as error:  # Core failure crossing the SDK boundary
            raise UiRegistrationError(str(error)) from error
        if self._record_registration is not None:
            try:
                self._record_registration(
                    f"ui.action.{name}",
                    lambda: provider.unregister_action(plugin_id, name),
                )
            except Exception:
                # Keep the registry and the activation ledger atomic if the
                # Core refuses to record the undo callback.
                provider.unregister_action(plugin_id, name)
                raise
        return action_id

    def publish_view(self, view_id: str, descriptor: Mapping[str, Any]) -> dict[str, Any]:
        """Publish (or refresh) the declarative descriptor of one view.

        Prompt 15-07. Available during Initialize **and** for the whole
        Active lifetime of the context (the Core reaps the descriptor at
        Stop, LC-006). Call it from ``on_start`` so the view is served again
        after a Core restart: nothing is persisted on disk, the running
        plugin is the source of truth.

        ``view_id`` is the **local** view id (``main``): the Core qualifies
        it as ``<plugin-id>.<view-id>`` from the verified identity
        (PERM-004). ``descriptor`` must be an ``orbit.view/1`` JSON object
        **without** ``revision``: the revision is a Core field, allocated
        atomically by the Core. A ``renderer: web`` view publishes no
        descriptor (its page is served by 15-03).

        Returns:
            ``{"view_id": "<plugin-id>.<view-id>", "revision": <int>}``.

        Raises:
            ValidationFailed: Invalid view id, descriptor not JSON, missing
                ``revision`` (a Core field), unsupported format, oversized
                descriptor or a Core-side validation refusal.
            CapabilityUnavailable: The view publication surface is not wired.
            PluginUnloadedError: The context is stopped or invalidated
                (SDK-002).
        """
        self._state.require_alive()
        if self._state.stopped:
            raise PluginUnloadedError(
                "The plugin context is stopped (LC-006): no view can be published "
                "until the next activation (SDK-002)"
            )
        if _VIEW_ID_RE.fullmatch(view_id or "") is None:
            raise ValidationFailed(
                f"Invalid view id {view_id!r}: expected the local view id "
                "[a-z][a-z0-9.-]* (the Core qualifies it)"
            )
        plugin_id = self._state.identity.plugin_id
        if view_id.startswith(f"{plugin_id}."):
            raise ValidationFailed(
                f"View id {view_id!r} is already qualified: pass the local view id "
                "without the plugin namespace"
            )
        if not isinstance(descriptor, Mapping):
            raise ValidationFailed("A view descriptor must be a JSON object")
        payload = dict(descriptor)
        if "revision" in payload:
            raise ValidationFailed(
                "The descriptor revision is allocated by the Core and cannot be "
                "provided by a plugin (15-07)"
            )
        format_value = payload.get("format")
        if format_value not in VIEW_DESCRIPTOR_FORMATS:
            raise ValidationFailed(
                f"Unsupported view descriptor format {format_value!r}; this SDK "
                f"publishes {sorted(VIEW_DESCRIPTOR_FORMATS)}"
            )
        try:
            encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as error:
            raise ValidationFailed(
                "A view descriptor must be JSON-ready (no NaN/Infinity, no non-serializable object)"
            ) from error
        if len(encoded.encode("utf-8")) > VIEW_DESCRIPTOR_MAX_BYTES:
            raise ValidationFailed(
                f"The view descriptor exceeds the {VIEW_DESCRIPTOR_MAX_BYTES}-byte bound"
            )
        provider = self._provider
        if provider is None:
            raise CapabilityUnavailable("The UI service is not wired in this deployment")
        return provider.publish_view(plugin_id, view_id, payload)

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
