"""Unit tests for the log formatters (prompt 01-05, arch. 03 §6).

Scenarios: the file record is valid JSON with UTC timestamp, level, logger,
message and correlation fields; the console output stays human-readable
(never JSON); SEC-004 masking (sensitive keys, registered secret values under
arbitrary keys, secrets injected into the message); containment when a
payload cannot be serialised (minimal fallback record, application unaffected).
"""

from __future__ import annotations

import json
import logging

import pytest

from orbit.core.logging.context import CorrelationFilter, bind_context
from orbit.core.logging.formatters import ConsoleLogFormatter, StructuredJsonFormatter, iso_utc
from orbit.core.logging.redaction import REDACTED, Redactor


@pytest.fixture
def redactor() -> Redactor:
    return Redactor()


def _make_record(message: str, *, level: int = logging.INFO, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord(
        name="orbit.core.test",
        level=level,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=(),
        exc_info=None,
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return record


class TestIsoUtc:
    def test_iso_8601_utc_suffix(self) -> None:
        assert iso_utc(0.0) == "1970-01-01T00:00:00.000Z"
        stamped = json.loads(StructuredJsonFormatter().format(_make_record("m")))["ts"]
        assert stamped.endswith("Z")
        assert "T" in stamped


class TestJsonFileFormat:
    def test_record_is_valid_json_with_required_fields(self) -> None:
        formatter = StructuredJsonFormatter()
        record = _make_record("hello world", extra_value=42)
        CorrelationFilter().filter(record)
        payload = json.loads(formatter.format(record))
        assert payload["level"] == "INFO"
        assert payload["logger"] == "orbit.core.test"
        assert payload["message"] == "hello world"
        assert payload["extra_value"] == 42
        assert set(payload) >= {
            "ts",
            "level",
            "logger",
            "message",
            "request_id",
            "invocation_id",
            "plugin_id",
            "event_id",
        }

    def test_correlation_fields_from_the_context(self) -> None:
        formatter = StructuredJsonFormatter()
        with bind_context(request_id="req_1", plugin_id="p1"):
            record = _make_record("correlated")
            CorrelationFilter().filter(record)
            payload = json.loads(formatter.format(record))
        assert payload["request_id"] == "req_1"
        assert payload["plugin_id"] == "p1"
        assert payload["invocation_id"] is None
        assert payload["event_id"] is None

    def test_unserialisable_payload_falls_back_to_minimal_record(self) -> None:
        formatter = StructuredJsonFormatter()

        class NotSerializable:
            pass

        record = _make_record("payload of doom", bad_object=NotSerializable())
        line = formatter.format(record)  # must not raise
        payload = json.loads(line)
        assert payload["message"] == "payload of doom"
        assert "format_error" in payload
        assert "bad_object" not in payload

    def test_fallback_message_is_still_redacted(self) -> None:
        redactor = Redactor()
        redactor.register_secret("s3cr3t-value")
        formatter = StructuredJsonFormatter(redactor=redactor)

        class NotSerializable:
            pass

        record = _make_record("token is s3cr3t-value", bad=NotSerializable())
        payload = json.loads(formatter.format(record))
        assert "s3cr3t-value" not in json.dumps(payload)


class TestConsoleFormat:
    def test_console_is_readable_not_json(self) -> None:
        formatter = ConsoleLogFormatter()
        record = _make_record("HTTP server listening", level=logging.WARNING)
        CorrelationFilter().filter(record)
        line = formatter.format(record)
        assert not line.lstrip().startswith("{")
        assert "WARNING" in line
        assert "orbit.core.test" in line
        assert "HTTP server listening" in line

    def test_console_shows_bound_correlation_fields(self) -> None:
        formatter = ConsoleLogFormatter()
        with bind_context(request_id="req_9"):
            record = _make_record("with correlation")
            CorrelationFilter().filter(record)
            line = formatter.format(record)
        assert "request_id=req_9" in line

    def test_console_masks_secrets_too(self) -> None:
        redactor = Redactor()
        redactor.register_secret("s3cr3t-value")
        formatter = ConsoleLogFormatter(redactor=redactor)
        record = _make_record("connecting with s3cr3t-value")
        line = formatter.format(record)
        assert "s3cr3t-value" not in line
        assert REDACTED in line


class TestMaskingSec004:
    def test_sensitive_key_is_masked(self) -> None:
        redactor = Redactor()
        payload = redactor.mask_value("token", "abcdef")
        assert payload == REDACTED

    def test_default_sensitive_keys(self) -> None:
        redactor = Redactor()
        for key in ("password", "token", "secret", "authorization"):
            assert redactor.mask_value(key, "value") == REDACTED
        assert redactor.mask_value("note", "value") == "value"

    def test_arbitrary_key_registered_as_sensitive(self) -> None:
        redactor = Redactor()
        redactor.add_sensitive_key("MyCustomCredential")
        assert redactor.mask_value("mycustomcredential", "v") == REDACTED
        assert redactor.mask_value("MyCustomCredential", "v") == REDACTED

    def test_registered_secret_masked_under_arbitrary_key(self) -> None:
        redactor = Redactor()
        redactor.register_secret("sk-live-abc123")
        assert redactor.mask_value("note", "key is sk-live-abc123") == "key is [REDACTED]"

    def test_masking_applies_to_message_text(self) -> None:
        redactor = Redactor()
        redactor.register_secret("sk-live-abc123")
        formatter = StructuredJsonFormatter(redactor=redactor)
        payload = json.loads(formatter.format(_make_record("auth sk-live-abc123 failed")))
        assert "sk-live-abc123" not in payload["message"]

    def test_nested_structures_are_masked(self) -> None:
        redactor = Redactor()
        data = redactor.mask_value(
            "request", {"headers": {"Authorization": "Bearer xyz"}, "items": [1, 2]}
        )
        assert data["headers"]["Authorization"] == REDACTED
        assert data["items"] == [1, 2]

    def test_empty_secret_registration_is_ignored(self) -> None:
        redactor = Redactor()
        redactor.register_secret("")
        assert redactor.mask_text("anything") == "anything"

    def test_add_sensitive_key_rejects_empty(self) -> None:
        with pytest.raises(ValueError):
            Redactor().add_sensitive_key("  ")

    def test_numeric_values_under_sensitive_names_are_kept(self) -> None:
        redactor = Redactor()
        assert redactor.mask_value("token", 5) == 5
        assert redactor.mask_value("token", True) is True
