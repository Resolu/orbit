"""Core ``ViewDescriptorRegistry`` — publication and serving of the
declarative ``orbit.view/1`` view descriptors (prompts 03-06 and 04-07).

DEC-T10 / DEC-J02: a plugin **describes** its view as data; the UI Host
renders it with the design-system components inside a Shadow DOM.  This
module is the Core-side half of that contract:

- it validates every published descriptor against the embedded
  ``orbit.view/1`` JSON Schema (closed structure, ``additionalProperties:
  false`` at every level) plus the semantic checks the schema cannot
  express (unique node ids, referenced actions/nodes exist, view
  registered in the ``UiBridge``);
- it enforces the strictly increasing ``revision`` per ``view_id`` during
  one plugin lifecycle (03-06 §2.1) — a non-increasing revision is a
  conflict, never a silent overwrite;
- it serves the descriptor as the GET source of truth (technology 07 §4:
  no hidden state, idempotent);
- it subscribes to the plugin lifecycle: when a plugin leaves its serving
  states its descriptors are invalidated and a ``ui.view.changed``
  removal event is published (03-06 §7, CUI-504).

The registry never renders anything (CUI-1508) and never receives code
from a plugin: a descriptor is data and stays data (SEC-006).
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from importlib import resources
from typing import Any, Final, cast

from jsonschema import Draft202012Validator

from orbit.core.errors import ErrorCode, NotFoundError, OrbitError, ValidationError
from orbit.core.events.bus import EventBus
from orbit.core.plugins.registry.states import PluginState
from orbit.core.services import Service
from orbit.core.ui.bridge import UiBridge

__all__ = [
    "VIEW_DESCRIPTOR_FORMAT",
    "ViewDescriptorError",
    "ViewDescriptorRegistry",
]

logger = logging.getLogger("orbit.core.ui.descriptors")

VIEW_DESCRIPTOR_FORMAT: Final[str] = "orbit.view/1"

#: Plugin states for which a published descriptor stays served (03-06 §7:
#: consultation and pause keep the descriptor; stop/disactivation invalidates).
_SERVING_STATES: Final[frozenset[str]] = frozenset(
    {
        PluginState.ACTIVE.value,
        PluginState.DEGRADED.value,
        PluginState.PAUSED.value,
        PluginState.STARTING.value,
        PluginState.PAUSING.value,
        PluginState.RESUMING.value,
        PluginState.STOPPING.value,
        PluginState.LOADING.value,
    }
)

_LIFECYCLE_EVENT_SUFFIX: Final[str] = ".state.changed"


class ViewDescriptorError(OrbitError):
    """A descriptor failed Core-side validation or publication rules.

    Carries the HTTP status the route must answer with (409 for a
    non-increasing ``revision`` conflict, 422 for a schema violation)
    while keeping a canonical :class:`ErrorCode` — the common error
    format of arch. 10 §9 is unchanged.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str | ErrorCode = ErrorCode.VALIDATION_FAILED,
        plugin_id: str | None = None,
        details: dict[str, Any] | None = None,
        http_status: int = 422,
    ) -> None:
        super().__init__(message, code=code, plugin_id=plugin_id, details=details)
        self.http_status = http_status


def _load_schema() -> dict[str, Any]:
    """Load the embedded ``orbit.view/1`` JSON Schema (03-06 §2.3)."""
    resource = resources.files("orbit.core.ui").joinpath("schemas/orbit.view-1.json")
    with resource.open("r", encoding="utf-8") as stream:
        return cast("dict[str, Any]", json.load(stream))


def _walk_node_ids(node: Any, ids: list[str]) -> None:
    """Collect ``id`` fields of every node of the descriptor tree."""
    if not isinstance(node, dict):
        return
    node_id = node.get("id")
    if isinstance(node_id, str):
        ids.append(node_id)
    for child in node.get("children", ()):
        _walk_node_ids(child, ids)


def _descriptor_node_ids(descriptor: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    _walk_node_ids(descriptor.get("root"), ids)
    return ids


class ViewDescriptorRegistry(Service):
    """In-memory registry of the published ``orbit.view/1`` descriptors.

    The registry is the Core source of truth served by
    ``GET /api/plugins/{id}/ui/views/{view_id}/descriptor`` (03-06 §5.2).
    It holds one validated descriptor per registered view, keyed by
    ``plugin_id``/``view_id``. As a Core component (name
    ``view-descriptors``) it subscribes to the plugin lifecycle at start
    and unsubscribes at stop.
    """

    def __init__(self, event_bus: EventBus, ui_bridge: UiBridge | None = None) -> None:
        super().__init__(name="view-descriptors", dependencies=("event_bus",))
        self._event_bus = event_bus
        self._ui_bridge = ui_bridge
        self._producer = event_bus.create_producer("view-descriptors")
        self._validator = Draft202012Validator(_load_schema())
        self._descriptors: dict[str, dict[str, Any]] = {}
        self._unsubscribe_lifecycle: Callable[[], None] | None = None
        # Synchronous lifecycle hooks run in ``asyncio.to_thread``; the same
        # reasoning as the UiBridge applies (bridge.py).
        self._lock = threading.RLock()
        #: ``Callable[[plugin_id, locale], dict[str, str] | None]`` wired by
        #: the bootstrap; serves the plugin i18n catalogues of 03-06 §4.3.
        self.catalog_loader: Callable[[str, str], dict[str, str] | None] | None = None

    # ------------------------------------------------------------ publish ---

    def publish(self, plugin_id: str, descriptor: dict[str, Any]) -> dict[str, Any]:
        """Validate and publish one descriptor (PUT contract of 03-06 §5.2).

        Returns:
            The stored descriptor (defensive copy).

        Raises:
            ViewDescriptorError: Schema violation, foreign ``view_id``,
                unregistered view or unknown referenced node/action.
            OrbitError ``VALIDATION_FAILED``: payload is not an object.
        """
        if not isinstance(descriptor, dict):
            msg = "A view descriptor must be a JSON object."
            raise ValidationError(msg)
        view_id = descriptor.get("view_id")
        format_value = descriptor.get("format")
        if format_value != VIEW_DESCRIPTOR_FORMAT:
            msg = (
                f"Unsupported view descriptor format {format_value!r}; "
                f"this Core serves {VIEW_DESCRIPTOR_FORMAT!r} only."
            )
            raise ViewDescriptorError(msg, code=ErrorCode.VALIDATION_FAILED)
        if not isinstance(view_id, str) or not view_id.startswith(f"{plugin_id}."):
            msg = (
                f"Descriptor view_id {view_id!r} does not belong to the "
                f"namespace of plugin {plugin_id!r} (CUI-313)."
            )
            raise ViewDescriptorError(msg, code=ErrorCode.VALIDATION_FAILED)
        self._check_registered_view(plugin_id, view_id)
        errors = sorted(self._validator.iter_errors(descriptor), key=lambda error: list(error.path))
        if errors:
            violations = [
                {
                    "path": list(error.path),
                    "message": error.message,
                }
                for error in errors[:10]
            ]
            msg = f"Descriptor {view_id!r} is not a valid {VIEW_DESCRIPTOR_FORMAT} document."
            raise ViewDescriptorError(
                msg,
                code=ErrorCode.VALIDATION_FAILED,
                details={"violations": violations},
            )
        self._check_references(descriptor)
        revision = descriptor["revision"]
        with self._lock:
            previous = self._descriptors.get(view_id)
            if previous is not None and revision <= previous["revision"]:
                msg = (
                    f"Descriptor revision {revision} for view {view_id!r} is not "
                    f"strictly greater than the published revision {previous['revision']}."
                )
                raise ViewDescriptorError(msg, http_status=409)
            stored = json.loads(json.dumps(descriptor))
            self._descriptors[view_id] = stored
            self._event_bus.publish_threadsafe(
                "ui.view.changed",
                {
                    "operation": "published",
                    "plugin_id": plugin_id,
                    "view_id": view_id,
                    "revision": revision,
                },
                producer=self._producer,
            )
            logger.info(
                "Descriptor published: plugin=%r view=%r revision=%s",
                plugin_id,
                view_id,
                revision,
            )
            copied: dict[str, Any] = json.loads(json.dumps(stored))
            return copied

    def get(self, plugin_id: str, view_id: str) -> dict[str, Any]:
        """Serve the published descriptor (GET source of truth, idempotent).

        Raises:
            NotFoundError: No descriptor is published for this view.
        """
        with self._lock:
            stored = self._descriptors.get(view_id)
        if stored is None:
            msg = f"No view descriptor is published for {view_id!r}."
            raise NotFoundError(msg, plugin_id=plugin_id)
        served: dict[str, Any] = json.loads(json.dumps(stored))
        return served

    def drop_plugin(self, plugin_id: str) -> None:
        """Invalidate every descriptor of one plugin (03-06 §7 retrait)."""
        with self._lock:
            owned = [
                view_id
                for view_id, descriptor in self._descriptors.items()
                if descriptor.get("view_id", "").startswith(f"{plugin_id}.")
            ]
            for view_id in owned:
                del self._descriptors[view_id]
        for view_id in owned:
            self._event_bus.publish_threadsafe(
                "ui.view.changed",
                {
                    "operation": "removed",
                    "plugin_id": plugin_id,
                    "view_id": view_id,
                    "revision": None,
                },
                producer=self._producer,
            )
            logger.info("Descriptor invalidated: plugin=%r view=%r", plugin_id, view_id)

    # ---------------------------------------------------------- lifecycle ---

    async def start(self) -> None:
        """Subscribe to the plugin lifecycle events (LC-004)."""
        self._unsubscribe_lifecycle = self._event_bus.subscribe(
            "plugin.*.state.changed",
            self._on_state_changed,
            consumer="orbit.core.ui.descriptors",
        )

    async def stop(self) -> None:
        """Unsubscribe from the lifecycle and forget the served descriptors."""
        unsubscribe = self._unsubscribe_lifecycle
        self._unsubscribe_lifecycle = None
        if unsubscribe is not None:
            unsubscribe()
        with self._lock:
            self._descriptors.clear()

    def _on_state_changed(self, event: Any) -> None:
        new_state = event.data.get("new_state")
        if not isinstance(new_state, str) or new_state in _SERVING_STATES:
            return
        plugin_id = event.data.get("plugin_id")
        if isinstance(plugin_id, str):
            self.drop_plugin(plugin_id)

    # ----------------------------------------------------------- internal ---

    def _check_registered_view(self, plugin_id: str, view_id: str) -> None:
        if self._ui_bridge is None:
            return
        registered = {view.view_id for view in self._ui_bridge.views(plugin_id)}
        if view_id not in registered:
            msg = (
                f"View {view_id!r} is not registered in the UiBridge for plugin "
                f"{plugin_id!r}; publish the navigation registration first (CUI-1501)."
            )
            raise ViewDescriptorError(msg)

    def _check_references(self, descriptor: dict[str, Any]) -> None:
        """Semantic checks beyond the schema: referenced ids must exist."""
        node_ids = set(_descriptor_node_ids(descriptor))
        actions = descriptor.get("actions") or {}
        for node_id in _collect_action_refs(descriptor.get("root")):
            if node_id not in actions:
                msg = f"Descriptor node references unknown action {node_id!r}."
                raise ViewDescriptorError(msg)
        for action in actions.values():
            outcome = action.get("on") or {}
            for direction in ("success", "failure"):
                for target in (outcome.get(direction) or {}).get("refresh", ()):
                    if target not in node_ids:
                        msg = f"Action outcome refreshes unknown node {target!r}."
                        raise ViewDescriptorError(msg)
        for subscription in (descriptor.get("subscriptions") or {}).values():
            for target in subscription.get("nodes", ()):
                if target not in node_ids:
                    msg = f"Subscription targets unknown node {target!r}."
                    raise ViewDescriptorError(msg)


def _collect_action_refs(node: Any, refs: list[str] | None = None) -> list[str]:
    """Collect the ``action`` references of every node that declares one."""
    if refs is None:
        refs = []
    if not isinstance(node, dict):
        return refs
    action = node.get("action")
    if isinstance(action, str):
        refs.append(action)
    for child in node.get("children", ()):
        _collect_action_refs(child, refs)
    for item in node.get("items", ()):
        if isinstance(item, dict) and isinstance(item.get("action"), str):
            refs.append(item["action"])
    return refs
