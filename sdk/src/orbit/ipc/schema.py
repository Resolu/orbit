"""Typed schema registry of ``orbit.ipc/1`` (the runtime contract).

The published JSON Schema documents live under ``schemas/ipc/orbit.ipc/1/``.
This module is their typed, dependency-free equivalent used on the wire: every
request, notification and response is checked against it before being written
or dispatched, and an unknown method, an extra field or an unsupported
protocol version is rejected with an explicit error (prompt 03-04 §8).

Adding an optional field is a MINOR revision of ``orbit.ipc/1``; removing or
retyping a field requires a new protocol id.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from orbit.ipc._constants import MAX_TIMEOUT_MS, PROTOCOL_ID

__all__ = [
    "COMMON_PARAMS",
    "METHOD_SPECS",
    "FieldSpec",
    "IpcSchemaError",
    "MethodSpec",
    "validate_envelope",
    "validate_error",
    "validate_params",
    "validate_result",
]


class IpcSchemaError(ValueError):
    """A message does not conform to the ``orbit.ipc/1`` schema."""


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """One typed field of a method's ``params`` or ``result`` object."""

    kind: str
    required: bool = True
    choices: tuple[str, ...] = ()
    minimum: int | None = None
    maximum: int | None = None


@dataclass(frozen=True, slots=True)
class MethodSpec:
    """Formal shape of one ``family/operation`` method."""

    family: str
    params: Mapping[str, FieldSpec]
    result: Mapping[str, FieldSpec] = field(default_factory=dict)


_COMMON: dict[str, FieldSpec] = {
    "protocol": FieldSpec("string", choices=(PROTOCOL_ID,)),
    "token": FieldSpec("string"),
    "session": FieldSpec("string"),
}
_TIMEOUT: FieldSpec = FieldSpec("integer", required=False, minimum=1, maximum=MAX_TIMEOUT_MS)
COMMON_PARAMS: Mapping[str, FieldSpec] = _COMMON


def _p(*fields: tuple[str, FieldSpec], timeout: bool = False) -> dict[str, FieldSpec]:
    params = dict(_COMMON)
    params.update(dict(fields))
    if timeout:
        params["timeout_ms"] = _TIMEOUT
    return params


def _s(*fields: tuple[str, FieldSpec]) -> dict[str, FieldSpec]:
    return dict(fields)


_STRING = FieldSpec("string")
_INTEGER = FieldSpec("integer")
_BOOLEAN = FieldSpec("boolean")
_OBJECT = FieldSpec("object")
_ARRAY = FieldSpec("array")
_ANY = FieldSpec("any")

#: Every published method of ``orbit.ipc/1``, grouped by the six families.
METHOD_SPECS: dict[str, MethodSpec] = {
    # --- lifecycle -------------------------------------------------------
    "lifecycle/initialize": MethodSpec(
        "lifecycle",
        _p(
            ("plugin_id", _STRING),
            ("plugin_version", _STRING),
            ("instance_id", _STRING),
            ("manifest", _STRING),
            ("data_dir", _STRING),
            ("sdk_min", FieldSpec("string", required=False)),
        ),
        _s(("plugin_id", _STRING), ("instance_id", _STRING), ("sdk_version", _STRING)),
    ),
    "lifecycle/start": MethodSpec(
        "lifecycle", _p(timeout=True), _s(("started", FieldSpec("boolean")))
    ),
    "lifecycle/pause": MethodSpec(
        "lifecycle", _p(timeout=True), _s(("paused", FieldSpec("boolean")))
    ),
    "lifecycle/resume": MethodSpec(
        "lifecycle", _p(timeout=True), _s(("resumed", FieldSpec("boolean")))
    ),
    "lifecycle/stop": MethodSpec(
        "lifecycle",
        _p(
            ("grace_ms", FieldSpec("integer", required=False, minimum=0, maximum=600_000)),
            timeout=True,
        ),
        _s(("graceful", FieldSpec("boolean"))),
    ),
    "lifecycle/destroy": MethodSpec("lifecycle", _p(), _s(("destroyed", FieldSpec("boolean")))),
    # --- registry (registrations are relayed to the Core, and withdrawn
    #     before on_stop so LC-006 holds in subprocess mode) -------------
    "registry/registerRoute": MethodSpec(
        "registry",
        _p(
            ("registration_id", _STRING),
            ("kind", FieldSpec("string", choices=("route",))),
            ("descriptor", _OBJECT),
            ("handler", FieldSpec("string", required=False)),
        ),
        _s(("id", _STRING)),
    ),
    "registry/registerTool": MethodSpec(
        "registry",
        _p(
            ("registration_id", _STRING),
            ("kind", FieldSpec("string", choices=("tool",))),
            ("descriptor", _OBJECT),
            ("handler", FieldSpec("string", required=False)),
        ),
        _s(("id", _STRING)),
    ),
    "registry/registerMcp": MethodSpec(
        "registry",
        _p(
            ("registration_id", _STRING),
            ("kind", FieldSpec("string", choices=("mcp",))),
            ("descriptor", _OBJECT),
            ("handler", FieldSpec("string", required=False)),
        ),
        _s(("id", _STRING)),
    ),
    "registry/registerView": MethodSpec(
        "registry",
        _p(
            ("registration_id", _STRING),
            ("kind", FieldSpec("string", choices=("view",))),
            ("descriptor", _OBJECT),
        ),
        _s(("id", _STRING)),
    ),
    "registry/registerAction": MethodSpec(
        "registry",
        _p(
            ("registration_id", _STRING),
            ("kind", FieldSpec("string", choices=("action",))),
            ("descriptor", _OBJECT),
        ),
        _s(("id", _STRING)),
    ),
    "registry/unregister": MethodSpec(
        "registry",
        _p(("registration_id", _STRING), ("kind", _STRING)),
        _s(("removed", FieldSpec("boolean"))),
    ),
    # --- invoke ----------------------------------------------------------
    "invoke/call": MethodSpec(
        "invoke",
        _p(("capability", _STRING), ("arguments", _OBJECT), timeout=True),
        _s(("result", FieldSpec("any"))),
    ),
    # --- sdk (proxied operations: no direct plugin access to storage) ---
    "sdk/storage.get": MethodSpec(
        "sdk",
        _p(("collection", _STRING), ("key", _STRING), timeout=True),
        _s(("document", FieldSpec("any"))),
    ),
    "sdk/storage.set": MethodSpec(
        "sdk",
        _p(
            ("collection", _STRING),
            ("key", _STRING),
            ("document", _OBJECT),
            timeout=True,
        ),
        _s(("ok", FieldSpec("boolean"))),
    ),
    "sdk/storage.delete": MethodSpec(
        "sdk",
        _p(("collection", _STRING), ("key", _STRING), timeout=True),
        _s(("deleted", FieldSpec("boolean"))),
    ),
    "sdk/storage.query": MethodSpec(
        "sdk",
        _p(
            ("collection", _STRING),
            ("filter", FieldSpec("any")),
            ("limit", _INTEGER),
            ("cursor", FieldSpec("any")),
            timeout=True,
        ),
        _s(("items", _ARRAY), ("next_cursor", FieldSpec("any"))),
    ),
    "sdk/storage.tx_begin": MethodSpec("sdk", _p(timeout=True), _s(("tx_id", _STRING))),
    "sdk/storage.tx_commit": MethodSpec(
        "sdk", _p(("tx_id", _STRING), timeout=True), _s(("ok", FieldSpec("boolean")))
    ),
    "sdk/storage.tx_rollback": MethodSpec(
        "sdk", _p(("tx_id", _STRING), timeout=True), _s(("ok", FieldSpec("boolean")))
    ),
    "sdk/storage.blob_put": MethodSpec(
        "sdk",
        _p(("name", _STRING), ("data_b64", _STRING), timeout=True),
        _s(("ref", _STRING)),
    ),
    "sdk/storage.blob_get": MethodSpec(
        "sdk", _p(("ref", _STRING), timeout=True), _s(("data_b64", _STRING))
    ),
    "sdk/storage.blob_path": MethodSpec(
        "sdk", _p(("ref", _STRING), timeout=True), _s(("path", _STRING))
    ),
    "sdk/storage.tmp_write": MethodSpec(
        "sdk",
        _p(("name", _STRING), ("data_b64", _STRING), timeout=True),
        _s(("path", _STRING)),
    ),
    "sdk/storage.tmp_read": MethodSpec(
        "sdk", _p(("name", _STRING), timeout=True), _s(("data_b64", _STRING))
    ),
    "sdk/storage.tmp_path": MethodSpec(
        "sdk", _p(("name", _STRING), timeout=True), _s(("path", _STRING))
    ),
    "sdk/storage.tmp_clear": MethodSpec("sdk", _p(timeout=True), _s(("ok", FieldSpec("boolean")))),
    "sdk/storage.stop": MethodSpec("sdk", _p(timeout=True), _s(("ok", FieldSpec("boolean")))),
    # --- ui (publication of a declarative view descriptor, 15-07) ----------
    # Kept in the existing ``sdk`` family: ``orbit.ipc/1`` has six closed
    # families and adding a seventh would be a MAJOR protocol change.
    "sdk/ui.publishView": MethodSpec(
        "sdk",
        _p(("view_id", _STRING), ("descriptor", _OBJECT), timeout=True),
        _s(("view_id", _STRING), ("revision", _INTEGER)),
    ),
    "sdk/config.values": MethodSpec("sdk", _p(timeout=True), _s(("values", _OBJECT))),
    "sdk/config.get": MethodSpec(
        "sdk",
        _p(("key", _STRING), ("default", FieldSpec("any", required=False)), timeout=True),
        _s(("value", FieldSpec("any"))),
    ),
    "sdk/config.changed": MethodSpec("sdk", _p(("path", _STRING), ("old", _ANY), ("new", _ANY))),
    "sdk/config.revision": MethodSpec("sdk", _p(timeout=True), _s(("revision", _STRING))),
    "sdk/config.save": MethodSpec(
        "sdk",
        _p(
            ("patch", _OBJECT),
            ("if_revision", FieldSpec("string", required=False)),
            timeout=True,
        ),
        _s(("revision", _STRING), ("config", _OBJECT)),
    ),
    "sdk/events.publish": MethodSpec(
        "sdk",
        _p(("event_type", _STRING), ("payload", _OBJECT), timeout=True),
        _s(("event", _OBJECT)),
    ),
    "sdk/events.subscribe": MethodSpec(
        "sdk",
        _p(("subscription_id", _STRING), ("pattern", _STRING), timeout=True),
        _s(("ok", FieldSpec("boolean"))),
    ),
    "sdk/events.unsubscribe": MethodSpec(
        "sdk",
        _p(("subscription_id", _STRING), timeout=True),
        _s(("ok", FieldSpec("boolean"))),
    ),
    "sdk/events.deliver": MethodSpec("sdk", _p(("event", _OBJECT))),
    "sdk/resource.read_bytes": MethodSpec(
        "sdk",
        _p(("relative", _STRING), timeout=True),
        _s(("data_b64", _STRING)),
    ),
    "sdk/resource.read_text": MethodSpec(
        "sdk",
        _p(("relative", _STRING), ("encoding", _STRING), timeout=True),
        _s(("text", _STRING)),
    ),
    "sdk/resource.exists": MethodSpec(
        "sdk", _p(("relative", _STRING), timeout=True), _s(("exists", FieldSpec("boolean")))
    ),
    "sdk/resource.stamp": MethodSpec(
        "sdk", _p(("relative", _STRING), timeout=True), _s(("stamp", FieldSpec("any")))
    ),
    "sdk/lifecycle.state": MethodSpec("sdk", _p(("change", _OBJECT))),
    # --- health / log ----------------------------------------------------
    "health/heartbeat": MethodSpec(
        "health",
        _p(("sequence", _INTEGER), ("timestamp", FieldSpec("string", required=False))),
        _s(("ok", FieldSpec("boolean"))),
    ),
    "health/report": MethodSpec(
        "health",
        _p(
            ("status", FieldSpec("string", choices=("healthy", "degraded", "unhealthy"))),
            ("incident", FieldSpec("boolean", required=False)),
            ("message", FieldSpec("string", required=False)),
            ("details", FieldSpec("object", required=False)),
        ),
        _s(("ok", FieldSpec("boolean"))),
    ),
    "log/emit": MethodSpec(
        "log",
        _p(
            ("level", FieldSpec("string", choices=("debug", "info", "warning", "error"))),
            ("message", _STRING),
            ("fields", FieldSpec("object", required=False)),
        ),
        _s(("ok", FieldSpec("boolean"))),
    ),
}


def _check_value(name: str, value: Any, spec: FieldSpec) -> None:
    kind = spec.kind
    valid = (
        (kind == "string" and isinstance(value, str))
        or (kind == "integer" and isinstance(value, int) and not isinstance(value, bool))
        or (kind == "boolean" and isinstance(value, bool))
        or (kind == "object" and isinstance(value, Mapping))
        or (kind == "array" and isinstance(value, list))
        or kind == "any"
    )
    if not valid:
        msg = f"Field {name!r} must be of type {kind}, got {type(value).__name__}"
        raise IpcSchemaError(msg)
    if spec.choices and value not in spec.choices:
        msg = f"Field {name!r} must be one of {spec.choices}, got {value!r}"
        raise IpcSchemaError(msg)
    if spec.minimum is not None and isinstance(value, int) and value < spec.minimum:
        msg = f"Field {name!r} must be >= {spec.minimum}, got {value}"
        raise IpcSchemaError(msg)
    if spec.maximum is not None and isinstance(value, int) and value > spec.maximum:
        msg = f"Field {name!r} must be <= {spec.maximum}, got {value}"
        raise IpcSchemaError(msg)


def _check_fields(
    location: str,
    values: Mapping[str, Any],
    specs: Mapping[str, FieldSpec],
    *,
    require_unknown_absent: bool = True,
) -> None:
    if not isinstance(values, Mapping):
        msg = f"{location} must be a JSON object"
        raise IpcSchemaError(msg)
    if require_unknown_absent:
        unknown = sorted(set(values) - set(specs))
        if unknown:
            msg = f"{location} contains unknown field(s): {', '.join(unknown)}"
            raise IpcSchemaError(msg)
    for name, spec in specs.items():
        if name not in values:
            if spec.required:
                msg = f"{location} is missing required field {name!r}"
                raise IpcSchemaError(msg)
            continue
        _check_value(f"{location}.{name}", values[name], spec)


def validate_envelope(message: Mapping[str, Any]) -> None:
    """Validate a request or notification envelope (before any dispatch).

    Raises:
        IpcSchemaError: Malformed JSON-RPC, unknown protocol version or a
            method outside the six published families.
    """
    if not isinstance(message, Mapping):
        msg = "An orbit.ipc message must be a JSON object"
        raise IpcSchemaError(msg)
    allowed = {"jsonrpc", "id", "method", "params"}
    unknown = sorted(set(message) - allowed)
    if unknown:
        msg = f"Message contains unknown field(s): {', '.join(unknown)}"
        raise IpcSchemaError(msg)
    if message.get("jsonrpc") != "2.0":
        msg = "jsonrpc must be the string '2.0' (JSON-RPC 2.0, DEC-P07)"
        raise IpcSchemaError(msg)
    method = message.get("method")
    if not isinstance(method, str) or method not in METHOD_SPECS:
        msg = f"Unknown orbit.ipc method {method!r}"
        raise IpcSchemaError(msg)
    if method.split("/", 1)[0] not in {spec.family for spec in METHOD_SPECS.values()}:
        msg = f"Method {method!r} is outside the six orbit.ipc families"
        raise IpcSchemaError(msg)
    identifier = message.get("id")
    if "id" in message and (not isinstance(identifier, int | str) or isinstance(identifier, bool)):
        msg = "A JSON-RPC id must be a string or an integer"
        raise IpcSchemaError(msg)
    params = message.get("params")
    if not isinstance(params, Mapping):
        msg = "Message params must be a JSON object"
        raise IpcSchemaError(msg)
    if params.get("protocol") != PROTOCOL_ID:
        msg = (
            f"Unsupported protocol version {params.get('protocol')!r}: "
            f"this host speaks {PROTOCOL_ID}"
        )
        raise IpcSchemaError(msg)
    validate_params(method, params)


def validate_params(method: str, params: Mapping[str, Any]) -> None:
    """Validate one method's ``params`` against :data:`METHOD_SPECS`."""
    spec = METHOD_SPECS.get(method)
    if spec is None:
        msg = f"Unknown orbit.ipc method {method!r}"
        raise IpcSchemaError(msg)
    _check_fields(f"{method}.params", params, spec.params)


def validate_result(method: str, result: Any) -> None:
    """Validate one method's ``result`` object (empty when unspecified)."""
    spec = METHOD_SPECS.get(method)
    if spec is None:
        msg = f"Unknown orbit.ipc method {method!r}"
        raise IpcSchemaError(msg)
    if spec.result:
        _check_fields(f"{method}.result", result, spec.result)


def validate_error(error: Any) -> None:
    """Validate a JSON-RPC error object (canonical name is mandatory)."""
    allowed = {"code", "message", "canonical", "data"}
    if not isinstance(error, Mapping):
        msg = "A JSON-RPC error must be a JSON object"
        raise IpcSchemaError(msg)
    unknown = sorted(set(error) - allowed)
    if unknown:
        msg = f"Error object contains unknown field(s): {', '.join(unknown)}"
        raise IpcSchemaError(msg)
    for key in ("code", "message", "canonical"):
        if key not in error:
            msg = f"Error object is missing required field {key!r}"
            raise IpcSchemaError(msg)
