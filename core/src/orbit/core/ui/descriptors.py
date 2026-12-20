"""Core ``ViewDescriptorRegistry`` — publication and serving of the
declarative ``orbit.view/N`` view descriptors (prompts 03-06, 04-07, 15-08).

DEC-T10 / DEC-J02: a plugin **describes** its view as data; the UI Host
renders it with the design-system components inside a Shadow DOM.  This
module is the Core-side half of that contract:

- it validates every published descriptor against the embedded JSON
  Schema of its ``format`` (``orbit.view/1`` or ``orbit.view/2``; closed
  structure, ``additionalProperties: false`` at every level) plus the
  semantic checks the schema cannot express (unique node ids, referenced
  actions/nodes exist, view registered in the ``UiBridge``) and the
  anti-DoS bounds of the node tree (depth, node count, chart points);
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
from collections import Counter
from collections.abc import Callable, Iterator
from importlib import resources
from typing import Any, Final, cast

from jsonschema import Draft202012Validator

from orbit.core.errors import ErrorCode, NotFoundError, OrbitError, ValidationError
from orbit.core.events.bus import EventBus
from orbit.core.plugins.registry.states import PluginState
from orbit.core.services import Service
from orbit.core.ui.bridge import UiBridge
from orbit.sdk.ui import VIEW_DESCRIPTOR_FORMATS, VIEW_DESCRIPTOR_MAX_BYTES

__all__ = [
    "MAX_CHART_POINTS",
    "MAX_VIEW_DEPTH",
    "MAX_VIEW_NODES",
    "SUPPORTED_VIEW_FORMATS",
    "VIEW_DESCRIPTOR_FORMAT",
    "ViewDescriptorError",
    "ViewDescriptorRegistry",
]

logger = logging.getLogger("orbit.core.ui.descriptors")

#: Historical single-format constant, kept for existing imports (03-06,
#: 04-07). New code must use :data:`SUPPORTED_VIEW_FORMATS`.
VIEW_DESCRIPTOR_FORMAT: Final[str] = "orbit.view/1"

#: Every descriptor format this Core validates (15-08). ``orbit.view/2`` is
#: a closed superset of ``orbit.view/1``: v1 documents stay valid forever.
SUPPORTED_VIEW_FORMATS: Final[frozenset[str]] = VIEW_DESCRIPTOR_FORMATS

#: Embedded schema of each supported format, loaded at registry creation.
_SCHEMA_FILES: Final[dict[str, str]] = {
    "orbit.view/1": "orbit.view-1.json",
    "orbit.view/2": "orbit.view-2.json",
}

#: Anti-DoS bounds of one descriptor node tree (15-08 §5.3), enforced by
#: the Core in addition to the per-container ``maxItems`` of the schema.
MAX_VIEW_DEPTH: Final[int] = 12
MAX_VIEW_NODES: Final[int] = 500
MAX_CHART_POINTS: Final[int] = 2000

#: Semantic refusal reason of a descriptor operation on a ``renderer: web``
#: view (15-01 §3.7): a web view has no descriptor, in either direction.
VIEW_IS_WEB: Final[str] = "view-is-web"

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


def _load_schemas() -> dict[str, dict[str, Any]]:
    """Load every embedded descriptor schema (03-06 §2.3, 15-08 §5.1)."""
    schemas: dict[str, dict[str, Any]] = {}
    for format_value, filename in _SCHEMA_FILES.items():
        resource = resources.files("orbit.core.ui").joinpath(f"schemas/{filename}")
        with resource.open("r", encoding="utf-8") as stream:
            schemas[format_value] = cast("dict[str, Any]", json.load(stream))
    return schemas


def _iter_nodes(root: Any) -> Iterator[tuple[dict[str, Any], int]]:
    """Yield ``(node, depth)`` for the whole descriptor tree, iteratively.

    Children are followed through ``children`` (v1 containers) and
    ``items[].children`` (v2 ``Tabs``). The traversal is iterative on
    purpose: a depth check must never itself overflow the Python stack on a
    hostile document.
    """
    stack: list[tuple[Any, int]] = [(root, 1)]
    while stack:
        node, depth = stack.pop()
        if not isinstance(node, dict):
            continue
        yield node, depth
        children: list[Any] = list(node.get("children") or ())
        for item in node.get("items") or ():
            if isinstance(item, dict):
                children.extend(item.get("children") or ())
        for child in reversed(children):
            stack.append((child, depth + 1))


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
        self._validators: dict[str, Draft202012Validator] = {
            format_value: Draft202012Validator(schema)
            for format_value, schema in _load_schemas().items()
        }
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

        This is the **operator** path: the descriptor carries an explicit
        ``revision`` and a non-increasing one is a conflict. It coexists with
        :meth:`publish_from_plugin`, which allocates the revision itself; both
        share the same lock, so the operator must always send a revision
        greater than the last one published by either path.

        Returns:
            The stored descriptor (defensive copy).

        Raises:
            ViewDescriptorError: Schema violation, foreign ``view_id``,
                unregistered view, web view or unknown referenced node/action.
            OrbitError ``VALIDATION_FAILED``: payload is not an object.
        """
        if not isinstance(descriptor, dict):
            msg = "A view descriptor must be a JSON object."
            raise ValidationError(msg)
        view_id = self._validate_descriptor(plugin_id, descriptor)
        revision = descriptor["revision"]
        with self._lock:
            previous = self._descriptors.get(view_id)
            if previous is not None and revision <= previous["revision"]:
                msg = (
                    f"Descriptor revision {revision} for view {view_id!r} is not "
                    f"strictly greater than the published revision {previous['revision']}."
                )
                raise ViewDescriptorError(msg, http_status=409)
            stored = self._store(plugin_id, view_id, descriptor, revision)
            return stored

    def publish_from_plugin(
        self, plugin_id: str, view_id: str, descriptor: dict[str, Any]
    ) -> dict[str, Any]:
        """Publish one descriptor of a plugin, revision allocated by the Core.

        Prompt 15-07. The plugin supplies the **local** view id and a
        descriptor without ``revision``: the Core qualifies the id
        (``<plugin-id>.<view-id>``) from the verified identity (PERM-004),
        validates the document exactly like the operator path, then allocates
        ``previous + 1`` (or ``1``) **under the registry lock** and stores it.
        Two concurrent publications therefore get two distinct, strictly
        increasing revisions without any conflict visible to the plugin.

        A ``renderer: web`` view is refused (15-01 §3.7/WEB-002): its page is
        served by the asset service, it has no descriptor.

        Returns:
            ``{"view_id": "<plugin-id>.<view-id>", "revision": <int>}``.

        Raises:
            ViewDescriptorError: Invalid/foreign view id, unregistered or web
                view, plugin-provided ``revision``, schema violation or
                oversized descriptor.
        """
        if not isinstance(descriptor, dict):
            msg = "A view descriptor must be a JSON object."
            raise ValidationError(msg)
        if "revision" in descriptor:
            msg = (
                "The descriptor revision is allocated by the Core; a plugin "
                "must not provide it (15-07)."
            )
            raise ViewDescriptorError(msg, code=ErrorCode.VALIDATION_FAILED)
        qualified = f"{plugin_id}.{view_id}"
        candidate = dict(descriptor)
        candidate["view_id"] = qualified
        self._check_size(candidate)
        # The schema requires a revision; validate with a placeholder, then
        # replace it with the Core-allocated one under the lock (the plugin
        # can never supply it: it was refused above).
        candidate["revision"] = 1
        self._validate_descriptor(plugin_id, candidate)
        with self._lock:
            previous = self._descriptors.get(qualified)
            revision = previous["revision"] + 1 if previous is not None else 1
            candidate["revision"] = revision
            self._store(plugin_id, qualified, candidate, revision)
        return {"view_id": qualified, "revision": revision}

    def get(self, plugin_id: str, view_id: str) -> dict[str, Any]:
        """Serve the published descriptor (GET source of truth, idempotent).

        The read mutates nothing: no revision increment, no content rewrite
        (15-07 regression contract). A web view has no descriptor (15-01
        §3.7).

        Raises:
            ViewDescriptorError: ``view_id`` belongs to a ``renderer: web``
                view.
            NotFoundError: No descriptor is published for this view.
        """
        self._refuse_web_view(plugin_id, view_id)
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

    def _validate_descriptor(self, plugin_id: str, descriptor: dict[str, Any]) -> str:
        """Shared schema + semantic validation of one descriptor.

        Returns the fully qualified ``view_id``. Never allocates a revision.
        """
        view_id = descriptor.get("view_id")
        format_value = descriptor.get("format")
        if format_value not in self._validators:
            msg = (
                f"Unsupported view descriptor format {format_value!r}; "
                f"this Core serves {sorted(SUPPORTED_VIEW_FORMATS)}."
            )
            raise ViewDescriptorError(msg, code=ErrorCode.VALIDATION_FAILED)
        if not isinstance(view_id, str) or not view_id.startswith(f"{plugin_id}."):
            msg = (
                f"Descriptor view_id {view_id!r} does not belong to the "
                f"namespace of plugin {plugin_id!r} (CUI-313)."
            )
            raise ViewDescriptorError(msg, code=ErrorCode.VALIDATION_FAILED)
        registered = self._registered_view(plugin_id, view_id)
        if registered is not None and getattr(registered, "renderer", "declarative") == "web":
            self._raise_view_is_web(view_id)
        self._check_limits(descriptor)
        validator = self._validators[format_value]
        errors = sorted(validator.iter_errors(descriptor), key=lambda error: list(error.path))
        if errors:
            violations = [
                {
                    "path": list(error.path),
                    "message": error.message,
                }
                for error in errors[:10]
            ]
            msg = f"Descriptor {view_id!r} is not a valid {format_value} document."
            raise ViewDescriptorError(
                msg,
                code=ErrorCode.VALIDATION_FAILED,
                details={"violations": violations},
            )
        self._check_references(descriptor)
        return view_id

    def _registered_view(self, plugin_id: str, view_id: str) -> Any | None:
        """The UiBridge registration of ``view_id`` for ``plugin_id``, or ``None``.

        Raises:
            ViewDescriptorError: The view is not registered for this plugin
                (CUI-1501: the navigation registration comes first).
        """
        if self._ui_bridge is None:
            return None
        for view in self._ui_bridge.views(plugin_id):
            if view.view_id == view_id:
                return view
        msg = (
            f"View {view_id!r} is not registered in the UiBridge for plugin "
            f"{plugin_id!r}; publish the navigation registration first (CUI-1501)."
        )
        raise ViewDescriptorError(msg)

    def _refuse_web_view(self, plugin_id: str, view_id: str) -> None:
        """Refuse a descriptor operation on a web view (15-01 §3.7)."""
        if self._ui_bridge is None:
            return
        for view in self._ui_bridge.views(plugin_id):
            if view.view_id == view_id and getattr(view, "renderer", "declarative") == "web":
                self._raise_view_is_web(view_id)

    @staticmethod
    def _raise_view_is_web(view_id: str) -> None:
        msg = f"View {view_id!r} is a web view: it has no declarative descriptor (15-01 §3.7)."
        raise ViewDescriptorError(
            msg,
            code=ErrorCode.VALIDATION_FAILED,
            details={"reason": VIEW_IS_WEB},
        )

    @staticmethod
    def _check_size(descriptor: dict[str, Any]) -> None:
        """Bound the serialized descriptor before validation/storage (15-07)."""
        try:
            encoded = json.dumps(descriptor, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as error:
            msg = "A view descriptor must be JSON-ready."
            raise ViewDescriptorError(msg, code=ErrorCode.VALIDATION_FAILED) from error
        if len(encoded.encode("utf-8")) > VIEW_DESCRIPTOR_MAX_BYTES:
            msg = f"The view descriptor exceeds the {VIEW_DESCRIPTOR_MAX_BYTES}-byte bound."
            raise ViewDescriptorError(msg, code=ErrorCode.VALIDATION_FAILED)

    def _store(
        self,
        plugin_id: str,
        view_id: str,
        descriptor: dict[str, Any],
        revision: int,
    ) -> dict[str, Any]:
        """Store a validated descriptor and publish ``ui.view.changed``.

        The caller holds the registry lock: read-modify-write of the revision
        is never interleaved.
        """
        stored: dict[str, Any] = json.loads(json.dumps(descriptor))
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

    def _check_limits(self, descriptor: dict[str, Any]) -> None:
        """Anti-DoS bounds of the node tree, before the (recursive) schema.

        The traversal is iterative and stops at the first violation, so a
        hostile document never exhausts the stack or the validator.
        """
        for count, (_node, depth) in enumerate(_iter_nodes(descriptor.get("root")), start=1):
            if depth > MAX_VIEW_DEPTH:
                msg = (
                    f"The view descriptor tree exceeds the depth bound of {MAX_VIEW_DEPTH} (15-08)."
                )
                raise ViewDescriptorError(msg, code=ErrorCode.VALIDATION_FAILED)
            if count > MAX_VIEW_NODES:
                msg = f"The view descriptor tree exceeds the {MAX_VIEW_NODES}-node bound (15-08)."
                raise ViewDescriptorError(msg, code=ErrorCode.VALIDATION_FAILED)

    def _check_references(self, descriptor: dict[str, Any]) -> None:
        """Semantic checks beyond the schema: ids unique, references resolve.

        Extended by 15-08 to the recursive ``children``/``tabs[].children``
        traversal, form submit actions, tab ids, form field keys, column
        coherence and the chart point budget.
        """
        nodes = [node for node, _depth in _iter_nodes(descriptor.get("root"))]
        node_id_list = [node["id"] for node in nodes if isinstance(node.get("id"), str)]
        duplicated = sorted(
            node_id for node_id, count in Counter(node_id_list).items() if count > 1
        )
        if duplicated:
            msg = f"Descriptor node ids must be unique; duplicated {duplicated}."
            raise ViewDescriptorError(msg)
        node_ids = set(node_id_list)

        actions = descriptor.get("actions") or {}
        for action_ref in _collect_action_refs(descriptor.get("root")):
            if action_ref not in actions:
                msg = f"Descriptor node references unknown action {action_ref!r}."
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

        chart_points = 0
        for node in nodes:
            node_type = node.get("type")
            if node_type == "Tabs":
                tab_ids = [
                    item.get("id") for item in node.get("items") or () if isinstance(item, dict)
                ]
                if len(tab_ids) != len(set(tab_ids)):
                    msg = f"Tabs node {node.get('id')!r} has duplicated tab ids."
                    raise ViewDescriptorError(msg)
                active = node.get("active")
                if active is not None and active not in tab_ids:
                    msg = f"Tabs node {node.get('id')!r} activates unknown tab {active!r}."
                    raise ViewDescriptorError(msg)
            elif node_type == "Form Layout":
                keys = [
                    field.get("key")
                    for field in node.get("fields") or ()
                    if isinstance(field, dict) and isinstance(field.get("key"), str)
                ]
                if len(keys) != len(set(keys)):
                    msg = f"Form Layout node {node.get('id')!r} has duplicated field keys."
                    raise ViewDescriptorError(msg)
            elif node_type == "Columns":
                columns = node.get("columns")
                children = node.get("children") or ()
                if isinstance(columns, int) and len(children) < columns:
                    msg = (
                        f"Columns node {node.get('id')!r} declares {columns} "
                        f"columns but only {len(children)} child node(s)."
                    )
                    raise ViewDescriptorError(msg)
            elif node_type == "Chart":
                for series in node.get("series") or ():
                    points = series.get("points") if isinstance(series, dict) else None
                    if isinstance(points, list):
                        chart_points += len(points)
        if chart_points > MAX_CHART_POINTS:
            msg = (
                f"The view descriptor declares {chart_points} chart points, "
                f"above the {MAX_CHART_POINTS} bound (15-08)."
            )
            raise ViewDescriptorError(msg)


def _collect_action_refs(node: Any, refs: list[str] | None = None) -> list[str]:
    """Collect every ``action`` reference of the descriptor tree.

    Covers node ``action`` fields, list item actions, ``Tabs`` item
    children and the ``submit.action`` of an editable form (15-08).
    """
    if refs is None:
        refs = []
    if not isinstance(node, dict):
        return refs
    action = node.get("action")
    if isinstance(action, str):
        refs.append(action)
    submit = node.get("submit")
    if isinstance(submit, dict) and isinstance(submit.get("action"), str):
        refs.append(submit["action"])
    for child in node.get("children") or ():
        _collect_action_refs(child, refs)
    for item in node.get("items") or ():
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("action"), str):
            refs.append(item["action"])
        for child in item.get("children") or ():
            _collect_action_refs(child, refs)
    return refs
