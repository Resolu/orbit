"""Unit tests of the MCP ↔ Orbit error mapping (prompt 08-01 §8, arch. 13 §7).

Every line of the documented table is asserted, including the masking of the
Orbit timeout and the guarantee that no stack trace or system path leaks.
"""

from __future__ import annotations

import pytest
from mcp.types import INTERNAL_ERROR, INVALID_PARAMS, METHOD_NOT_FOUND

from orbit.core.mcp.errors import ORBIT_TO_MCP, map_orbit_error
from orbit.sdk.errors import (
    CapabilityNotFound,
    CapabilityUnavailable,
    OperationTimeout,
    PermissionDenied,
    QuotaExceeded,
    SdkError,
    ValidationFailed,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("error", "code", "orbit_code", "message"),
    [
        (CapabilityNotFound("unknown"), METHOD_NOT_FOUND, "NOT_FOUND", "NOT_FOUND"),
        (ValidationFailed("bad"), INVALID_PARAMS, "VALIDATION_FAILED", "VALIDATION_FAILED"),
        (OperationTimeout("slow"), INTERNAL_ERROR, "TIMEOUT", "INTERNAL: TIMEOUT"),
        (
            CapabilityUnavailable("paused"),
            INTERNAL_ERROR,
            "CAPABILITY_UNAVAILABLE",
            "INTERNAL: CAPABILITY_UNAVAILABLE",
        ),
        (
            PermissionDenied("denied"),
            INTERNAL_ERROR,
            "PERMISSION_DENIED",
            "INTERNAL: PERMISSION_DENIED",
        ),
        (QuotaExceeded("quota"), INTERNAL_ERROR, "QUOTA_EXCEEDED", "INTERNAL: QUOTA_EXCEEDED"),
        (SdkError("internal"), INTERNAL_ERROR, "INTERNAL", "INTERNAL"),
        (ValueError("unexpected"), INTERNAL_ERROR, "INTERNAL", "INTERNAL"),
    ],
)
def test_each_documented_line(
    error: BaseException, code: int, orbit_code: str, message: str
) -> None:
    mapping = map_orbit_error(error)
    assert mapping.code == code
    assert mapping.orbit_code == orbit_code
    assert mapping.message.startswith(message)


def test_documented_table_is_complete() -> None:
    assert ORBIT_TO_MCP == {
        "NOT_FOUND": (METHOD_NOT_FOUND, "NOT_FOUND"),
        "VALIDATION_FAILED": (INVALID_PARAMS, "VALIDATION_FAILED"),
        "TIMEOUT": (INTERNAL_ERROR, "INTERNAL: TIMEOUT"),
        "CAPABILITY_UNAVAILABLE": (INTERNAL_ERROR, "INTERNAL: CAPABILITY_UNAVAILABLE"),
        "PERMISSION_DENIED": (INTERNAL_ERROR, "INTERNAL: PERMISSION_DENIED"),
        "QUOTA_EXCEEDED": (INTERNAL_ERROR, "INTERNAL: QUOTA_EXCEEDED"),
        "INTERNAL": (INTERNAL_ERROR, "INTERNAL"),
    }


@pytest.mark.parametrize(
    "error",
    [
        OperationTimeout("slow /home/user/plugins/secret.py"),
        CapabilityUnavailable("paused at /home/user/plugins/secret.py"),
        PermissionDenied("denied /home/user/plugins/secret.py"),
        ValueError("boom /home/user/plugins/secret.py"),
    ],
)
def test_messages_never_leak_paths_or_stack_traces(error: BaseException) -> None:
    message = map_orbit_error(error).message
    assert "/home" not in message
    assert "Traceback" not in message
    assert "secret.py" not in message
