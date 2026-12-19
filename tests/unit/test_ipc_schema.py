"""Unit tests of the versioned ``orbit.ipc/1`` schema registry."""

from __future__ import annotations

import pytest

from orbit.ipc import FAMILIES, PROTOCOL_ID
from orbit.ipc.schema import (
    METHOD_SPECS,
    IpcSchemaError,
    validate_envelope,
    validate_error,
    validate_params,
)

pytestmark = pytest.mark.unit


def _params(**extra: object) -> dict[str, object]:
    return {"protocol": PROTOCOL_ID, "token": "t", "session": "s", **extra}


def test_every_spec_belongs_to_one_of_the_six_families() -> None:
    assert len(FAMILIES) == 6
    assert {spec.family for spec in METHOD_SPECS.values()} == set(FAMILIES)
    assert "registry/unregister" in METHOD_SPECS  # LC-006 capability withdrawal
    assert "registry/registerAction" in METHOD_SPECS  # 15-06 view actions


def test_register_action_envelope_is_valid() -> None:
    validate_envelope(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "registry/registerAction",
            "params": _params(
                registration_id="action:run",
                kind="action",
                descriptor={"name": "run"},
            ),
        }
    )


@pytest.mark.parametrize(
    "method",
    ["lifecycle/initialize", "invoke/call", "sdk/storage.get", "health/report", "log/emit"],
)
def test_valid_envelopes_pass(method: str) -> None:
    params = _params(
        plugin_id="p",
        plugin_version="1.0.0",
        instance_id="i",
        manifest="m",
        data_dir="/tmp",
    )
    if method == "invoke/call":
        params = _params(capability="c", arguments={}, timeout_ms=100)
    elif method == "sdk/storage.get":
        params = _params(collection="c", key="k", timeout_ms=100)
    elif method == "health/report":
        params = _params(status="healthy")
    elif method == "log/emit":
        params = _params(level="info", message="hello")
    validate_envelope({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def test_unknown_version_method_and_extra_field_are_rejected() -> None:
    bad_version = {"protocol": "orbit.ipc/2", "token": "t", "session": "s"}
    with pytest.raises(IpcSchemaError, match="Unsupported protocol"):
        validate_envelope(
            {"jsonrpc": "2.0", "id": 1, "method": "health/heartbeat", "params": bad_version}
        )
    with pytest.raises(IpcSchemaError, match=r"Unknown orbit\.ipc method"):
        validate_envelope(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "unknown/family",
                "params": _params(sequence=1),
            }
        )
    with pytest.raises(IpcSchemaError, match="unknown field"):
        validate_envelope(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "health/heartbeat",
                "params": _params(sequence=1, unexpected=True),
            }
        )


def test_timeout_bounds_and_error_shapes_are_checked() -> None:
    with pytest.raises(IpcSchemaError, match="timeout_ms"):
        validate_params("invoke/call", _params(capability="c", arguments={}, timeout_ms=0))
    with pytest.raises(IpcSchemaError, match="missing required field"):
        validate_error({"code": -32600, "message": "bad"})
    validate_error({"code": -32600, "message": "bad", "canonical": "InvalidRequest"})
