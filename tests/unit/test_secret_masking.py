"""Masking of secret values at the source (prompt 11-01, SEC-004).

A registered secret value never appears in a log message, a structured log
field, a rendered exception, an SDK error payload or an HTTP error
representation.
"""

from __future__ import annotations

import json
import logging

import pytest

from orbit.core.errors import ErrorCode, OrbitError
from orbit.core.logging.formatters import ConsoleLogFormatter, StructuredJsonFormatter
from orbit.core.logging.redaction import REDACTED, register_secret
from orbit.core.runtime.ipc_bridge import _error
from orbit.sdk.errors import SdkError

pytestmark = pytest.mark.unit


def _record(message: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("orbit.test", logging.ERROR, __file__, 1, message, (), None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_message_and_structured_fields_are_masked() -> None:
    secret = "mask-log-sentinel-11-01"
    register_secret(secret)
    formatter = StructuredJsonFormatter()
    record = _record(
        f"token={secret}",
        authorization=f"Bearer {secret}",
        payload={"nested": {"api_key": secret}, "list": [secret]},
    )
    rendered = json.loads(formatter.format(record))
    assert secret not in json.dumps(rendered)
    assert rendered["message"] == f"token={REDACTED}"
    assert rendered["authorization"] == REDACTED
    assert rendered["payload"]["nested"]["api_key"] == REDACTED
    assert rendered["payload"]["list"] == [REDACTED]


def test_exception_text_is_masked_in_file_and_console() -> None:
    secret = "mask-exception-sentinel-11-01"
    register_secret(secret)
    record = logging.LogRecord(
        "orbit.test",
        logging.ERROR,
        __file__,
        1,
        "handler failed",
        (),
        None,
    )
    try:
        raise RuntimeError(f"provider exploded with {secret}")
    except RuntimeError:
        record.exc_info = __import__("sys").exc_info()

    file_line = json.loads(StructuredJsonFormatter().format(record))
    assert secret not in file_line["exception"]
    assert REDACTED in file_line["exception"]
    assert secret not in ConsoleLogFormatter().format(record)


def test_orbit_error_message_and_details_are_masked() -> None:
    secret = "mask-error-sentinel-11-01"
    register_secret(secret)
    error = OrbitError(
        f"cannot use {secret}",
        code=ErrorCode.VALIDATION_FAILED,
        details={"token": secret, "nested": {"value": secret}},
    )
    structured = error.to_structured()["error"]
    assert secret not in json.dumps(structured)
    assert structured["message"] == f"cannot use {REDACTED}"
    assert structured["details"]["nested"]["value"] == REDACTED


def test_ipc_error_payload_is_masked() -> None:
    secret = "mask-ipc-sentinel-11-01"
    register_secret(secret)
    rpc = _error(SdkError(f"failed with {secret}"))
    assert secret not in rpc.message
    assert REDACTED in rpc.message


def test_unregistered_value_is_not_guessed() -> None:
    """The redactor is exact-substring only: no heuristic false confidence."""
    formatter = StructuredJsonFormatter()
    rendered = json.loads(formatter.format(_record("ordinary message")))
    assert rendered["message"] == "ordinary message"
